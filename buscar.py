"""Vigía · Policía Local CV

Lee CADA boletín oficial completo (BOE, DOGV y BOP de Valencia, Alicante y Castellón), guarda en
datos/archivo.json todo lo que puede ser de Policía Local y genera docs/datos.json + docs/index.html
(la carpeta docs/ es la que publica GitHub Pages). Sin IA: lectura de los boletines y palabras clave.

Uso:  python buscar.py              (repasa los últimos 10 días y lo junta con el archivo)
      python buscar.py --dias 400   (primera vez: llena el archivo con más de un año)
      python buscar.py --solo-pagina   (rehace la página con el archivo, sin conectarse)
"""
import argparse, concurrent.futures as cf, datetime as dt, html, http.cookiejar, io, json, os, re, unicodedata
import urllib.parse, urllib.request

try:
    import pypdf  # para leer el título completo de los anuncios de Castellón (el portal lo recorta)
except ImportError:
    pypdf = None

AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(AQUI, 'docs')
ARCHIVO = os.path.join(AQUI, 'datos', 'archivo.json')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36'
HOY = dt.date.today()
AHORA = lambda: dt.datetime.now(dt.timezone.utc).isoformat(timespec='minutes')  # con zona: el móvil lo pasa a su hora
VENTANA = 400  # días que enseña la app (historial de los procesos)


# ---------------------------------------------------------------- utilidades
def abrir():
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    op.addheaders = [('User-Agent', UA), ('Accept-Language', 'es-ES,es;q=0.9')]
    return op


def bajar(op, url, datos=None, cabeceras=None, timeout=60):
    with op.open(urllib.request.Request(url, datos, cabeceras or {}), timeout=timeout) as r:
        return r.read(), r.headers.get_content_charset()


def leer(op, url, datos=None, cabeceras=None, timeout=60, intentos=3):
    for i in range(intentos):
        try:
            b, cs = bajar(op, url, datos, cabeceras, timeout)
            break
        except Exception:
            if i == intentos - 1:
                raise
    for enc in [cs, 'utf-8', 'cp1252']:
        if enc:
            try:
                return b.decode(enc)
            except (UnicodeDecodeError, LookupError):
                pass
    return b.decode('utf-8', 'replace')


def norm(t):
    t = unicodedata.normalize('NFKD', t or '').encode('ascii', 'ignore').decode().lower()
    return re.sub(r'\s+', ' ', t)


def limpio(t):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', t or ''))).strip()


def entre(desde, hasta):
    d = desde
    while d <= hasta:
        yield d
        d += dt.timedelta(days=1)


def meses(desde, hasta):
    m = dt.date(desde.year, desde.month, 1)
    while m <= hasta:
        sig = (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        yield max(m, desde), min(sig - dt.timedelta(days=1), hasta)
        m = sig


def aviso(msg):
    print(msg, flush=True)


def _vs(s):
    m = re.search(r'name="javax\.faces\.ViewState"[^>]*value="([^"]+)"', s) or \
        re.search(r'javax\.faces\.ViewState[^>]*><!\[CDATA\[([^\]]+)\]\]>', s)
    return m.group(1) if m else None


AJAX = {'Faces-Request': 'partial/ajax', 'X-Requested-With': 'XMLHttpRequest',
        'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8'}


# ------------------------------------------------------------- clasificación
# Candidato (amplio): se guarda en el archivo por si mañana se afina el filtro.
CANDIDATO = re.compile(r'polic|\bagent|seguretat ciutadana|seguridad ciudadana|escala basica|intendent|comisari|comissari|subinspector')
# Policía Local (estricto): lo que enseña la app.
POLICIA = re.compile(
    r'polic[ie]a (local|municipal)|policies locals|polic[ie]a\b.{0,12}\blocal\b'
    r'|agent(e|s|es)? (de |d.)?(la |les |los )?polic'
    r'|(cos|cuerpo|cuerpos|cossos) de (la |les )?polic'
    r'|(oficial|inspector|intendent|comisari|comissari|subinspector)\w* (de |d.)?(la |les )?polic')
AGENTE = re.compile(r'\bagent(e|s|es)?\b')
CONTEXTO_POLICIA = re.compile(r'plazas? de agente|places? d.agent|torn de mobilitat|turno de movilidad|escala basica|servicios especiales|serveis especials|subgrupo c1|subgrup c1|grupo c,? subgrupo c1|seguridad ciudadana|seguretat ciutadana|armad')
NO_POLICIA = re.compile(r'desarrollo local|desenvolupament local|igualdad|igualtat|empleo y desarrollo|\baedl\b|medio ?ambient|mediambient|forestal'
                        r'|notificador|informador|agentes? de movilidad|agents? de mobilitat|movilidad urbana|agent\w* d.ocupacio|tributari|tributos|recaudaci|ambiental|salud|sanitari|juventud|joventut|cultural|turismo|turisme'
                        r'|comercial|innovacion|tributaria|agente de policia judicial|policia nacional|guardia civil|polic\w+ portuari'
                        r'|polic\w+ de la generalitat|policia autonomica|mossos|agentes? de (la )?propiedad|agente urbanizador|agentes? sociales')


def es_de_policia(texto):
    n = norm(texto)
    if re.search(r'policia nacional|guardia civil|policia autonomica|policia de la generalitat|unidad adscrita', n) and 'policia local' not in n:
        return False
    if POLICIA.search(n) or re.search(r'auxiliar(es)? de (la )?policia|\bagentes? (de )?p\.?l\.?(\b|$)', n):
        return True
    # Rangos que solo existen en la Policía Local (en un ayuntamiento): intendente, comisario, subinspector
    if re.search(r'\b(intendent|comisari|comissari|subinspector)', n) and re.search(r'ayuntamiento|ajuntament|ayto|plaza|plaça|places|convocat', n) \
            and not re.search(r'comisari\w* (de|del) (fiestas|festes|aguas|policia nacional)|comisaria de (policia nacional|la policia nacional)', n):
        return True
    return bool(AGENTE.search(n) and CONTEXTO_POLICIA.search(n) and not NO_POLICIA.search(n))


TIPOS = [  # (clave, etiqueta, patrón)
    ('bolsa', 'Bolsa', r'\bbolsa|\bborsa'),
    ('interino', 'Interinos', r'interin'),
    ('comision', 'Comisión de servicios', r'comision(es)? de servicio|comissi(o|ons) de servei'),
    ('movilidad', 'Movilidad', r'movilidad|mobilitat'),
    ('oposicion', 'Oposición / plazas', r'oposicio|bases|convocatoria|plazas?\b|places?\b|\boep\b|oferta de empleo|oferta d.ocupacio|proceso selectivo|proces selectiu|provision|provisio|ampliacio'),
]
FASES = [  # (clave, etiqueta, patrón) — orden = prioridad
    ('nombramiento', 'Nombramientos', r'nombramiento|nomenament|toma de posesion|presa de possessio|en practicas|en practiques|cese|\bcessament'),
    ('resultado', 'Resultados', r'aprobad[oa]s|aprovat|relacion de aprobados|calificacion final|qualificacio final|puntuacion final|puntuacio final|propuesta de nombramiento|proposta de nomenament|orden de prelacion|ordre de prelacio|bolsa constituida|borsa constituida|composicion de la bolsa|composicio de la borsa|constitucion de la bolsa|constitucio de la borsa'),
    ('notas', 'Notas de pruebas', r'calificacion|qualificacio|\bnotas\b|\bnotes\b|resultado|resultat|plantilla de respuestas|plantilla respuestas|puntuacion'),
    ('listas', 'Listas de admitidos', r'admitid|admes|excluid|exclos|llista|lista'),
    ('examen', 'Exámenes y pruebas', r'examen|ejercicio|exercici|prueba|\bproves\b|\bprova\b|aptitud fisica|psicotecnic|reconocimiento medico|convocatoria (de las|a las) personas aspirantes|crida'),
    ('tribunal', 'Tribunal', r'tribunal|organ tecnic|organo tecnico|comision de valoracion|comissio de valoracio'),
    ('correccion', 'Correcciones', r'correccion|correccio|rectificaci|modificaci'),
    ('bases', 'Bases y convocatoria', r'termini de presentacio|plazo de presentacion|obertura del termini|apertura del plazo|\bbases\b|convocatoria|convocatoria|oferta de empleo|oferta d.ocupacio|\boep\b|ampliacio|acumulacio|creacio de borsa|creacion de (una )?bolsa'),
]
CATEGORIAS = [('comisario', 'Comisario/a', r'comisari|comissari'), ('intendente', 'Intendente', r'intendent'),
              ('inspector', 'Inspector/a', r'\binspector'), ('subinspector', 'Subinspector/a', r'subinspector'),
              ('oficial', 'Oficial', r'\boficial(a|es)?\b'), ('agente', 'Agente', r'')]


def clasifica(texto):
    n = norm(texto)
    tipos = [k for k, _, p in TIPOS if re.search(p, n)]
    fase = next((k for k, _, p in FASES if re.search(p, n)), 'otros')
    nc = re.sub(r'(boletin|butlleti|diari|diario) oficial', ' ', n)
    cats = [k for k, _, p in CATEGORIAS[:-1] if re.search(p, nc)]
    if not cats or re.search(r'\bagent', nc):
        cats.append('agente')
    return tipos or ['otros'], fase, cats


def municipio_de(t):
    t = limpio(t)
    t = re.sub(r"(?i)^(excm[oa]\.?\s+|il\.?lm[oa]\.?\s+|ilm[oa]\.?\s+)", '', t)
    m = re.search(r"(?i)(?:ayuntamiento|ajuntament|ayto\.?)\s+(?:de\s+(?:la\s+|l'|les\s+|los\s+|el\s+)?|d'|del\s+)?(.+)", t)
    if m:
        t = m.group(1)
    t = re.sub(r"\s*\((?:alicante|alacant|valencia|valència|castellón|castelló|castellon)[^)]*\)\s*$", '', t, flags=re.I)
    t = re.split(r'\s+/\s+', t)[0] if ' / ' in t and len(t) > 30 else t
    t = t.strip(" .,")
    if t.isupper():
        t = t.title().replace("D'", "d'").replace("L'", "l'").replace(' De ', ' de ').replace(' Del ', ' del ').replace(' La ', ' la ')
    return t


PROV_PAT = [('Alicante', r'alicante|alacant'), ('Valencia', r'valencia'), ('Castellón', r'castellon|castello')]
CAPITALES = [('Alicante', r'ayuntamiento de (alacant/alicante|alicante/alacant|alicante|alacant)\b'),
             ('Valencia', r'ayuntamiento de (valencia|la ciudad de valencia)\b(?! de)'),
             ('Castellón', r'ayuntamiento de castell(o|on) de la plana')]


# ------------------------------------------------------------------- fuentes
# Cada fuente devuelve (anuncios, recuento por día, días que no se pudieron leer).
# «anuncios» son TODOS los del boletín; el filtro se hace después, aquí.

def fuente_boe(desde, hasta, cache):
    """BOE: API de datos abiertos (sumario de cada día). De los anuncios de ayuntamientos de la CV se lee el texto."""
    op = abrir()
    lista = lambda v: v if isinstance(v, list) else ([v] if isinstance(v, dict) else [])

    def un_dia(d):
        try:
            j = json.loads(leer(op, f'https://www.boe.es/datosabiertos/api/boe/sumario/{d:%Y%m%d}',
                                cabeceras={'Accept': 'application/json'}, timeout=40))
        except urllib.error.HTTPError as e:
            return (d, [], 0) if e.code == 404 else (d, None, 0)   # 404 = ese día no hay BOE
        except Exception:
            return d, None, 0
        res, total = [], 0
        for diario in lista((j.get('data') or {}).get('sumario', {}).get('diario')):
            for sec in lista(diario.get('seccion')):
                for dep in lista(sec.get('departamento')):
                    for ep in lista(dep.get('epigrafe')) + [dep]:
                        for it in lista(ep.get('item')):
                            total += 1
                            if sec.get('codigo') != '2B' or 'LOCAL' not in (dep.get('nombre') or '').upper():
                                continue
                            tit = it.get('titulo', '')
                            prov = next((p for p, pat in PROV_PAT if re.search(r'\((?:' + pat + r')', norm(tit))), None) \
                                or next((p for p, pat in CAPITALES if re.search(pat, norm(tit))), None)
                            if not prov:
                                continue
                            pdf = it.get('url_pdf') or {}
                            pdf = pdf.get('texto') if isinstance(pdf, dict) else pdf
                            m = re.search(r'(?:Ayuntamiento|Ajuntament)\s+(?:de\s+|d\')?(.+?)\s*\(', tit)
                            res.append(dict(fuente='BOE', fecha=d.isoformat(), provincia=prov, municipio=municipio_de(m.group(1)) if m else '',
                                            titulo=tit, url=pdf or it.get('url_html'), id='BOE:' + it.get('identificador', tit)))
        return d, res, total

    out, recuento, fallos = [], {}, []
    with cf.ThreadPoolExecutor(8) as ex:
        for d, res, total in ex.map(un_dia, entre(desde, hasta)):
            if res is None:
                fallos.append(d.isoformat())
            else:
                recuento[d.isoformat()] = total
                out += res

    # Los títulos del BOE dicen «varias plazas»: se lee el texto de cada anuncio de la CV (una vez; luego va en caché).
    def detalle(x):
        if x['id'] not in cache:
            try:
                xml = leer(op, 'https://www.boe.es/diario_boe/xml.php?id=' + x['id'][4:], timeout=40)
                partes = re.findall(r'<texto>(.*?)</texto>', xml, re.S)   # el último es el texto; los otros, notas de correcciones
                cache[x['id']] = limpio(partes[-1])[:3000] if partes else ''
            except Exception:
                return x
        x['texto'] = cache[x['id']]
        return x

    with cf.ThreadPoolExecutor(8) as ex:
        out = list(ex.map(detalle, out))
    return out, recuento, fallos


def fuente_dogv(desde, hasta, cache):
    """DOGV: API JSON del portal: calendario de números publicados y sumario completo de cada fecha."""
    op = abrir()
    fechas, fallos = [], []
    for a, b in meses(desde, hasta):
        try:
            cal = json.loads(leer(op, f'https://dogv.gva.es/dogv-portal/dogv/calendar?startDate={a.year}-{a.month}-{a.day}&endDate={b.year}-{b.month}-{b.day}'))
            fechas += sorted({c['fecha'] for c in cal if a.isoformat() <= c['fecha'] <= b.isoformat()})
        except Exception as e:
            fallos.append(f'calendario {a:%Y-%m}')

    def un_dia(f):
        try:
            j = json.loads(leer(op, f'https://dogv.gva.es/dogv-portal/dogv?date={f}&lang=es_es', timeout=40))
        except Exception:
            return f, None
        res = []
        for x in j.get('disposiciones', []):
            org = x.get('organismo', '') or ''
            res.append(dict(fuente='DOGV', fecha=f, provincia='', organismo=org, titulo=x.get('titulo', ''),
                            municipio=municipio_de(org) if re.search(r'yuntamiento|juntament', org) else '',
                            url='https://dogv.gva.es/datos' + x['urlPdf'] if x.get('urlPdf') else 'https://dogv.gva.es/',
                            id='DOGV:' + str(x.get('codigoInsercion') or x.get('id'))))
        return f, res

    out, recuento = [], {}
    with cf.ThreadPoolExecutor(6) as ex:
        for f, res in ex.map(un_dia, fechas):
            if res is None:
                fallos.append(f)
            else:
                recuento[f] = len(res)
                out += res
    return out, recuento, fallos


def fuente_bop_alicante(desde, hasta, cache):
    """BOP Alicante: servicio de consulta por fecha de la sede electrónica (todos los edictos del día)."""
    op = abrir()
    base = 'https://sede.diputacionalicante.es/wp-content/themes/Desarrollo-Diputacion/webservices/wseConsultaAjax.php'

    def un_dia(d):
        p = f'<raiz><entrada><registro><fechaPub>{d:%d/%m/%Y}</fechaPub><tipoorganismo></tipoorganismo></registro></entrada></raiz>'
        try:
            j = json.loads(leer(op, base + '?' + urllib.parse.urlencode({'nemo': 'BOP_CON', 'param': p, 'usuario': '-'}), timeout=40))
        except Exception:
            return d, None
        res = []
        bol = j.get('boletin') if isinstance(j.get('boletin'), dict) else {}
        for b in bol.get('bop', []) or j.get('bop', []) or []:
            for r in b.get('registro', []):
                g = lambda k: (r.get(k) or [''])[0]
                res.append(dict(fuente='BOP Alicante', fecha=d.isoformat(), provincia='Alicante',
                                municipio=g('denominacion') if 'AYUNTAMIENTO' in g('abreviatura').upper() else '',
                                organismo=g('ampliacion'), titulo=g('extracto').capitalize(), url=g('ubicacion'),
                                id='BOPA:' + g('anyo') + '/' + g('edicto')))
        return d, res

    out, recuento, fallos = [], {}, []
    with cf.ThreadPoolExecutor(6) as ex:
        for d, res in ex.map(un_dia, entre(desde, hasta)):
            if res is None:
                fallos.append(d.isoformat())
            else:
                recuento[d.isoformat()] = len(res)
                out += res
    return out, recuento, fallos


VAL_U = 'https://bop.dival.es/bop/xhtml/portal.xhtml'


def _valencia_parse(pg):
    res = []
    for bloque in re.split(r'<div id="list:\d+:j_idt\d+" class="ui-panel[^"]*seccion ', pg)[1:]:
        ent = re.search(r'entidad[^"]*"[^>]*><div[^>]*>([^<]+)<', bloque)
        tit = re.search(r'aria-label="Anunci[^"]*"[^>]*>([^<]+)</a>', bloque)
        reg = re.search(r'regist\w*: </span>([\d/]+)', bloque)
        fec = re.search(r'(\d\d)/(\d\d)/(\d{4})</span>', bloque)
        if not (tit and reg and fec):
            continue
        res.append(dict(
            fuente='BOP Valencia', fecha=f'{fec.group(3)}-{fec.group(2)}-{fec.group(1)}', provincia='Valencia',
            municipio=municipio_de(ent.group(1)) if ent and re.search('juntament|yuntamiento', ent.group(1)) else '',
            organismo=limpio(ent.group(1)) if ent else '', titulo=limpio(tit.group(1)),
            url=f'https://bop.dival.es/bop/downloads?anuncioNumReg={reg.group(1)}&lang=es', id='BOPV:' + reg.group(1)))
    return res


def _val_mes(op, vs, fecha):
    """Pone el calendario en el mes de «fecha» (el portal valida la fecha contra el mes que tiene a la vista).
    Devuelve (viewstate, días sin boletín de ese mes)."""
    v = {'javax.faces.partial.ajax': 'true', 'javax.faces.source': 'calen', 'javax.faces.partial.execute': 'calen',
         'javax.faces.partial.render': 'calen', 'javax.faces.behavior.event': 'viewChange', 'javax.faces.partial.event': 'viewChange',
         'calen_month': str(fecha.month - 1), 'calen_year': str(fecha.year), 'j_idt128': 'j_idt128',
         'calen_input': fecha.strftime('%d/%m/%Y'), 'javax.faces.ViewState': vs}
    r = leer(op, VAL_U, urllib.parse.urlencode(v).encode(), AJAX)
    m = re.search(r'disabledDates:\[([^\]]*)\]', r)
    if not m:
        raise RuntimeError('sin calendario')
    sin = re.findall(r'(\d\d)\\?/(\d\d)\\?/(\d{4})', m.group(1))
    return _vs(r) or vs, {dt.date(int(y), int(mo), int(d)) for d, mo, y in sin}


def _val_dia(fecha):
    """Todos los anuncios del boletín de un día, página a página, comprobando que no falta ninguno."""
    err = None
    for _ in range(4):
        try:
            op = abrir()
            vs, _ = _val_mes(op, _vs(leer(op, 'https://bop.dival.es/bop/')), fecha)
            d = {'javax.faces.partial.ajax': 'true', 'javax.faces.source': 'calen', 'javax.faces.partial.execute': 'calen',
                 'javax.faces.partial.render': 'busqueda boletines3 edictos', 'javax.faces.behavior.event': 'dateSelect',
                 'javax.faces.partial.event': 'dateSelect', 'j_idt128': 'j_idt128', 'calen_input': fecha.strftime('%d/%m/%Y'),
                 'javax.faces.ViewState': vs}
            r = leer(op, VAL_U, urllib.parse.urlencode(d).encode(), AJAX)
            if 'error-summary' in r:
                raise RuntimeError('fecha rechazada')
            items = _valencia_parse(r)
            m = re.search(r'del \d+ al \d+ de (\d+)', r)
            total = int(m.group(1)) if m else len(items)
            f_list = re.search(r'list:0:j_idt\d+&quot;,f:&quot;([^&]+)&quot;', r)
            vs = _vs(r) or vs
            for first in range(25, total, 25):
                p = {'javax.faces.partial.ajax': 'true', 'javax.faces.source': 'list', 'javax.faces.partial.execute': 'list',
                     'javax.faces.partial.render': 'list', 'javax.faces.behavior.event': 'page', 'javax.faces.partial.event': 'page',
                     'list_pagination': 'true', 'list_first': str(first), 'list_rows': '25', 'list_skipChildren': 'true',
                     'list_encodeFeature': 'true', f_list.group(1): f_list.group(1), 'javax.faces.ViewState': vs}
                items += _valencia_parse(leer(op, VAL_U, urllib.parse.urlencode(p).encode(), AJAX))
            if any(x['fecha'] != fecha.isoformat() for x in items):
                raise RuntimeError('devolvió otro boletín')
            if len({x['id'] for x in items}) < total:
                raise RuntimeError(f'faltan anuncios ({len(items)} de {total})')
            return items
        except Exception as e:
            err = e
    aviso(f'  BOP Valencia {fecha:%d/%m/%Y}: {err}')
    return None


def fuente_bop_valencia(desde, hasta, cache):
    """BOP Valencia: el boletín completo de cada día (calendario del portal)."""
    op = abrir()
    vs = _vs(leer(op, 'https://bop.dival.es/bop/'))
    dias_bop = []
    for a, b in meses(desde, hasta):
        vs, sin = _val_mes(op, vs, a)
        dias_bop += [d for d in entre(a, b) if d not in sin]
    out, recuento, fallos = [], {}, []
    with cf.ThreadPoolExecutor(6) as ex:
        for d, r in zip(dias_bop, ex.map(_val_dia, dias_bop)):
            if r is None:
                fallos.append(d.isoformat())
            else:
                recuento[d.isoformat()] = len(r)
                out += r
    return out, recuento, fallos


CAS_U = 'https://bop.dipcas.es/PortalBOP/boletinesAntiguos/'


def _cas_buscar(texto, a, b):
    """Búsqueda de anuncios del BOP de Castellón por texto (vacío = todos) y fechas. Devuelve filas."""
    op = abrir()
    s = leer(op, CAS_U)
    vs = _vs(re.search(r'<form id="buscadorReducidaForm".*?</form>', s, re.S).group(0))
    btn = re.search(r'id="(buscadorReducidaForm:j_idt\d+)"[^>]*>(?:(?!</button>).)*?Anuncios', s, re.S)
    btn = btn.group(1) if btn else 'buscadorReducidaForm:j_idt74'
    d = {'javax.faces.partial.ajax': 'true', 'javax.faces.source': btn, 'javax.faces.partial.execute': '@all',
         'javax.faces.partial.render': 'buscadorForm formListBoletinAntiguos formListAnunciosBolAnt', btn: btn,
         'buscadorReducidaForm': 'buscadorReducidaForm', 'javax.faces.ViewState': vs}
    r = leer(op, CAS_U, urllib.parse.urlencode(d).encode(), AJAX)
    vs = _vs(r) or vs
    bb = re.search(r'id="(buscadorForm:j_idt\d+)"[^>]*onclick="[^"]*formListAnunciosBolAnt', r)
    bb = bb.group(1) if bb else 'buscadorForm:j_idt135'
    d = {'javax.faces.partial.ajax': 'true', 'javax.faces.source': bb, 'javax.faces.partial.execute': '@all',
         'javax.faces.partial.render': 'formListAnunciosBolAnt', bb: bb, 'buscadorForm': 'buscadorForm',
         'buscadorForm:textoCoincida': texto, 'buscadorForm:fechaInicial_input': a.strftime('%d/%m/%Y'),
         'buscadorForm:fechaFinal_input': b.strftime('%d/%m/%Y'), 'javax.faces.ViewState': vs}
    r = leer(op, CAS_U, urllib.parse.urlencode(d).encode(), AJAX, timeout=120)
    filas = []
    for tr in re.findall(r'<tr data-ri=.*?</tr>', r, re.S):
        c = [html.unescape(z).strip() for z in re.findall(r'<span class="text">([^<]*)', tr)]
        pdf = re.search(r'href="(https://bop\.dipcas\.es/PortalBOP/api/descargarAnuncio/[^"]+)"', tr)
        if len(c) >= 6 and pdf:
            dd, mm, yy = c[1].split('/')
            filas.append(dict(num=c[0], fecha=f'{yy}-{mm}-{dd}', ref=c[2], materia=c[3], sumario=c[4], anunciante=c[5], pdf=pdf.group(1)))
    return filas


def _texto_pdf(op, url):
    b, _ = bajar(op, url, timeout=90)
    lector = pypdf.PdfReader(io.BytesIO(b))
    return re.sub(r'\s+', ' ', ' '.join((p.extract_text() or '') for p in lector.pages[:2])).strip()


def fuente_bop_castellon(desde, hasta, cache):
    """BOP Castellón: lista de TODOS los anuncios de cada mes (recuento) + búsqueda de texto completo «policia» y «agent».
    El portal recorta el título, así que de los candidatos se lee el PDF (una vez; luego va en caché)."""
    out, recuento, fallos = [], {}, []
    candidatos = {}
    for a, b in meses(desde, hasta):
        try:
            todas = _cas_buscar('', a, b)
            for f in todas:
                recuento[f['fecha']] = recuento.get(f['fecha'], 0) + 1
            for t in ('policia', 'agent'):
                for f in _cas_buscar(t, a, b):
                    candidatos[f['pdf']] = f
        except Exception as e:
            fallos.append(f'mes {a:%Y-%m}: {str(e)[:80]}')
    op = abrir()

    def un_anuncio(f):
        clave = 'BOPC:' + f['pdf'].rsplit('/', 1)[-1]
        if clave not in cache and pypdf and re.search(r'(?i)personal|oposici|ocupaci|empleo', f['materia'] + f['sumario']):
            try:
                cache[clave] = _texto_pdf(op, f['pdf'])[:3000]
            except Exception:
                pass
        texto = cache.get(clave, '')
        titulo = texto[:320].rsplit(' ', 1)[0] + '…' if len(texto) > 320 else texto
        ent = f['anunciante']
        return dict(fuente='BOP Castellón', fecha=f['fecha'], provincia='Castellón', organismo=ent,
                    municipio=municipio_de(ent) if re.search(r'(?i)ajuntament|ayuntamiento', ent) else '',
                    titulo=titulo or f"{f['materia']}: {f['sumario']}", texto=texto, url=f['pdf'], id=clave)

    with cf.ThreadPoolExecutor(4) as ex:
        out = list(ex.map(un_anuncio, candidatos.values()))
    return out, recuento, fallos


def fuente_webs(desde, hasta, cache):
    """Webs y sedes de los ayuntamientos (Gestiona, Sedipualba y páginas propias): ver webs.py y ayuntamientos.json."""
    import sys, webs
    return webs.fuente_webs(desde, hasta, cache, sys.modules[__name__])


WEBS = 'Webs municipales'
FUENTE_WEB = 'Web del Ayuntamiento'
FUENTES = [('BOE', fuente_boe), ('DOGV', fuente_dogv), ('BOP Valencia', fuente_bop_valencia),
           ('BOP Alicante', fuente_bop_alicante), ('BOP Castellón', fuente_bop_castellon), (WEBS, fuente_webs)]


# ------------------------------------------------------------------- archivo
def carga_archivo():
    try:
        return json.load(open(ARCHIVO, encoding='utf-8'))
    except Exception:
        return {'anuncios': {}, 'recuento': {}, 'fallos': {}, 'textos': {}, 'actualizado': {}, 'salud': {}}


def guarda_archivo(arch):
    os.makedirs(os.path.dirname(ARCHIVO), exist_ok=True)
    limite = (HOY - dt.timedelta(days=VENTANA + 60)).isoformat()
    arch['anuncios'] = {k: v for k, v in arch['anuncios'].items() if v['fecha'] >= limite}
    arch['textos'] = {k: v for k, v in arch['textos'].items() if k in arch['anuncios'] or k.startswith(('BOPC:', 'WEB:', '_'))}
    with open(ARCHIVO, 'w', encoding='utf-8') as f:
        json.dump(arch, f, ensure_ascii=False, separators=(',', ':'), sort_keys=True)


# ----------------------------------------------------------------- procesos
FESTIVOS = {'01-01', '01-06', '03-19', '05-01', '06-24', '08-15', '10-09', '10-12', '11-01', '12-06', '12-08', '12-25'}
NUM = {'cinco': 5, 'diez': 10, 'quince': 15, 'veinte': 20, 'treinta': 30, 'cinc': 5, 'deu': 10, 'quinze': 15, 'vint': 20, 'trenta': 30}


def suma_habiles(desde, n):
    d = desde
    while n > 0:
        d += dt.timedelta(days=1)
        if d.weekday() < 5 and d.strftime('%m-%d') not in FESTIVOS:
            n -= 1
    return d


def plazo_de(x):
    """Si el anuncio dice «N días hábiles/naturales», devuelve la fecha aproximada en que acaba el plazo."""
    n = norm(x['titulo'] + ' ' + x.get('texto', ''))
    m = re.search(r'\b(\d{1,2}|cinco|diez|quince|veinte|treinta|cinc|deu|quinze|vint|trenta)\s+dies?\s*(habils|naturals)|'
                  r'\b(\d{1,2}|cinco|diez|quince|veinte|treinta)\s+dias\s*(habiles|naturales)', n)
    if not m or not re.search(r'solicitud|instanci|presentaci|sol.licitud|aspirante', n):
        return None
    num, clase = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
    k = int(num) if num.isdigit() else NUM.get(num, 0)
    if not 3 <= k <= 40:
        return None
    f = dt.date.fromisoformat(x['fecha'])
    fin = suma_habiles(f, k) if clase.startswith('habil') else f + dt.timedelta(days=k)
    return fin.isoformat()


def canon(nombre):
    """«Alacant/Alicante», «Alicante/Alacant» y «Alicante» son el mismo municipio."""
    n = re.sub(r"\((la|el|les|els|los|l)\)|^(la|el|les|els|los|l')\s*", '', norm(nombre)).strip()
    partes = sorted(p.strip() for p in re.split(r'[/-]', n) if p.strip())
    return partes[0] if partes else n


def agrupa(sel):
    """Un proceso = municipio + categoría + clase (bolsa / comisión / plazas). Si pasan más de 10 meses sin nada, es otro proceso."""
    grupos = {}
    for x in sorted(sel, key=lambda x: x['fecha']):
        clase = 'bolsa' if ('bolsa' in x['tipos'] or 'interino' in x['tipos']) else 'comision' if 'comision' in x['tipos'] else 'plazas'
        for cat in x['cats']:
            base = (canon(x['municipio'] or x.get('organismo', '')), cat, clase)
            lista = grupos.setdefault(base, [[]])
            prev = lista[-1][-1] if lista[-1] else None
            if prev and ((dt.date.fromisoformat(x['fecha']) - dt.date.fromisoformat(prev['fecha'])).days > 300
                         or (prev['fase'] in ('nombramiento', 'resultado') and x['fase'] == 'bases')):
                lista.append([])
            lista[-1].append(x)
    import collections
    cuenta = collections.Counter((canon(x['municipio'] or x.get('organismo', '')), x['municipio'] or x.get('organismo', '')) for x in sel)
    nombre_de = {}
    for (k, nom), _ in cuenta.most_common():
        nombre_de.setdefault(k, nom)
    procesos = []
    nombres = {'bolsa': 'Bolsa', 'comision': 'Comisión de servicios', 'plazas': 'Plazas'}
    cats = {k: e for k, e, _ in CATEGORIAS}
    for (muni, cat, clase), listas in grupos.items():
        for items in listas:
            items = sorted(items, key=lambda x: (x['fecha'], x['fuente']), reverse=True)
            ult = items[0]
            plazo = None
            for x in items:
                p = plazo_de(x)
                if p and (not plazo or p > plazo):
                    plazo = p
            dias_sin = (HOY - dt.date.fromisoformat(ult['fecha'])).days
            if ult['fase'] == 'nombramiento' or (ult['fase'] == 'resultado' and clase == 'bolsa'):
                estado, texto = 'terminado', 'Terminado' if ult['fase'] == 'nombramiento' else 'Bolsa constituida'
            elif plazo and plazo >= HOY.isoformat():
                estado, texto = 'abierto', 'Plazo abierto hasta el ' + dt.date.fromisoformat(plazo).strftime('%d/%m/%Y') + ' (aprox.)'
            elif dias_sin > 180:
                estado, texto = 'parado', 'Sin novedades desde el ' + dt.date.fromisoformat(ult['fecha']).strftime('%d/%m/%Y')
            elif plazo:
                estado, texto = 'en_curso', 'Plazo cerrado el ' + dt.date.fromisoformat(plazo).strftime('%d/%m/%Y') + ' · en marcha'
            elif ult['fase'] == 'bases' and dias_sin <= 30:
                estado, texto = 'nuevo', 'Convocatoria reciente: mira el plazo en el anuncio'
            else:
                estado, texto = 'en_curso', 'En marcha'
            procesos.append(dict(
                id=f"{muni}|{cat}|{clase}|{items[-1]['fecha']}", municipio=nombre_de.get(muni, ult['municipio'] or ult.get('organismo', '')),
                provincia=next((x['provincia'] for x in items if x['provincia']), ''),
                plaza=f"{nombres[clase]} · {cats[cat]}", cat=cat, clase=clase,
                tipos=sorted({t for x in items for t in x['tipos'] if t != 'otros'}),
                estado=estado, estado_texto=texto, plazo=plazo, ultima=ult['fecha'], inicio=items[-1]['fecha'],
                anuncios=[dict({k: x[k] for k in ('id', 'fecha', 'fuente', 'titulo', 'url', 'fase')}, **({'aprox': True} if x.get('aprox') else {}))
                          for x in items]))
    procesos.sort(key=lambda p: p['ultima'], reverse=True)
    return procesos


# --------------------------------------------------------------- principal
def auditoria(arch, desde):
    """Días laborables sin datos por fuente (posibles huecos), para revisar a mano."""
    inf = {}
    for fuente, rec in arch['recuento'].items():
        if fuente == WEBS:
            inf[fuente] = {'webs_que_responden': len(rec), 'anuncios_de_policia_vistos': sum(rec.values()), 'no_leidos': arch['fallos'].get(fuente, [])}
            continue
        publica = {5} if fuente == 'BOP Castellón' else set()   # Castellón sale martes, jueves y sábado
        dias_lab = [d.isoformat() for d in entre(desde, HOY) if d.strftime('%m-%d') not in FESTIVOS and
                    ((d.weekday() in (1, 3, 5)) if fuente == 'BOP Castellón' else d.weekday() < 5)]
        con = {f for f, n in rec.items() if n > 0}
        huecos = [f for f in dias_lab if f not in con]
        inf[fuente] = {'dias_con_anuncios': len([f for f in con if f >= desde.isoformat()]),
                       'anuncios': sum(n for f, n in rec.items() if f >= desde.isoformat()),
                       'laborables_sin_anuncios': huecos, 'no_leidos': sorted(arch['fallos'].get(fuente, []))}
    return inf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dias', type=int, default=10, help='días hacia atrás que se vuelven a leer')
    ap.add_argument('--solo-pagina', action='store_true')
    ap.add_argument('--fuentes', default='', help='solo estas fuentes, separadas por comas')
    a = ap.parse_args()
    arch = carga_archivo()
    desde = HOY - dt.timedelta(days=a.dias)
    estado = {}
    if not a.solo_pagina:
        aviso(f'Leyendo los boletines del {desde:%d/%m/%Y} al {HOY:%d/%m/%Y}…')
        with cf.ThreadPoolExecutor(5) as ex:
            elegidas = [f for f in FUENTES if not a.fuentes or f[0] in a.fuentes.split(',')]
            fut = {ex.submit(fn, desde, HOY, arch['textos']): nombre for nombre, fn in elegidas}
            for f in cf.as_completed(fut):
                nombre = fut[f]
                try:
                    anuncios, recuento, fallos = f.result()
                except Exception as e:
                    aviso(f'  {nombre}: ERROR {e}')
                    estado[nombre] = {'ok': False}
                    salud = arch.setdefault('salud', {}).setdefault(nombre, {})
                    salud['error_desde'] = salud.get('error_desde') or AHORA()
                    salud['error'] = 'no responde'
                    continue
                cand = [x for x in anuncios if x['fuente'] in ('BOE', FUENTE_WEB) or CANDIDATO.search(norm(x['titulo'] + ' ' + x.get('organismo', '') + ' ' + x.get('texto', '')[:1500]))]
                for x in cand:
                    arch['anuncios'][x['id']] = x
                arch['recuento'].setdefault(nombre, {}).update(recuento)
                viejos = [d for d in arch['fallos'].get(nombre, []) if d[:1].isdigit() and d not in recuento]
                arch['fallos'][nombre] = sorted(set(viejos + fallos))
                arch['actualizado'][nombre] = AHORA()
                estado[nombre] = {'ok': not fallos, 'leidos': len(anuncios), 'dias': len(recuento), 'fallos': len(fallos)}
                salud = arch.setdefault('salud', {}).setdefault(nombre, {})
                pendientes = [d for d in arch['fallos'][nombre] if d >= (HOY - dt.timedelta(days=a.dias)).isoformat() or not d[:1].isdigit()]
                if nombre == WEBS:   # una web que falla una vez (504, lentitud) no avisa; dos pasadas seguidas, sí
                    caidas = {re.sub(r'^web ([^:]+):.*$', r'\1', d) for d in fallos}
                    cuenta = {k: v + 1 for k, v in salud.get('webs_caidas', {}).items() if k in caidas}
                    cuenta.update({k: 1 for k in caidas if k not in cuenta})
                    salud['webs_caidas'] = cuenta
                    malas = sorted(k for k, v in cuenta.items() if v >= 2)
                    if malas:
                        salud['error_desde'] = salud.get('error_desde') or AHORA()
                        salud['error'] = 'no responde: ' + ', '.join(malas)
                    else:
                        salud.update(ultimo_ok=AHORA(), error_desde=None, error=None)
                elif pendientes:
                    salud['error_desde'] = salud.get('error_desde') or AHORA()
                    salud['error'] = f'{len(pendientes)} boletín(es) sin poder leer'
                else:
                    salud.update(ultimo_ok=AHORA(), error_desde=None, error=None)
                aviso(f'  {nombre}: {len(anuncios)} anuncios en {len(recuento)} {"webs" if nombre == WEBS else "días"} · {len(cand)} candidatos'
                      + (f' · NO LEÍDOS: {", ".join(fallos[:8])}' if fallos else ''))
        guarda_archivo(arch)

    # municipio -> provincia, aprendido de los BOP
    munis = {'alicante': 'Alicante', 'alacant': 'Alicante', 'valencia': 'Valencia', 'castellon de la plana': 'Castellón', 'castello de la plana': 'Castellón'}

    def claves(nombre):
        n = re.sub(r'\((la|el|les|els|los|l)\)', '', norm(nombre))
        return [k.strip() for k in re.split(r'[/-]', n) if len(k.strip()) > 2]
    for x in arch['anuncios'].values():
        if x.get('provincia') and x.get('municipio') and x['fuente'].startswith('BOP'):
            for k in claves(x['municipio']):
                munis.setdefault(k, x['provincia'])

    def provincia_de(nombre):
        for k in claves(nombre):
            if k in munis:
                return munis[k]
        for k in claves(nombre):
            for m, p in munis.items():
                if len(k) > 4 and len(m) > 4 and (k in m or m in k):
                    return p
        return ''

    ventana = (HOY - dt.timedelta(days=VENTANA)).isoformat()
    # Correcciones del BOE que no nombran la policía pero corrigen una resolución que sí: se heredan.
    pol_boe = {}
    for x in arch['anuncios'].values():
        if x['fuente'] == 'BOE' and es_de_policia(x['titulo'] + ' ' + x.get('texto', '')[:1200]):
            m = re.match(r'Resolución de (\d+ de \w+ de \d{4}), del (.+?),', x['titulo'])
            if m:
                pol_boe[(norm(m.group(1)), norm(m.group(2)))] = x
    hereda = set()
    for x in arch['anuncios'].values():
        m = re.search(r'del (.+?), de correcci[oó]n de errores de la de (\d+ de \w+ de \d{4})', x['titulo']) if x['fuente'] == 'BOE' else None
        if m and (norm(m.group(2)), norm(m.group(1))) in pol_boe:
            hereda.add(x['id'])
    sel = []
    for x in arch['anuncios'].values():
        if x['fecha'] < ventana:
            continue
        texto = x['titulo'] + ' ' + x.get('texto', '')[:1200 if x['fuente'] == 'BOE' else 3000]
        if x['fuente'] != FUENTE_WEB and not es_de_policia(texto) and x['id'] not in hereda:
            continue
        x = dict(x)
        x['tipos'], x['fase'], x['cats'] = clasifica(x['titulo'] + ' ' + x.get('texto', '')[:600])
        n = norm(x['titulo'])
        if x['tipos'] == ['otros'] and x['fase'] in ('otros', 'correccion') and x['fuente'] != FUENTE_WEB:
            continue  # de Policía Local pero no es empleo (reglamentos, uniformes, vehículos…)
        if re.search(r'relacion de puestos|relacio de llocs|subvenc|convenio|conveni\b|uniform|vehicul|adquisici|suministr|licitaci|contrato|contracte|ordenanza|reglament', n) \
                and not re.search(r'bolsa|borsa|plaza|plaça|places|convocatoria|aspirant', n):
            continue
        if not x.get('provincia'):
            x['provincia'] = provincia_de(x.get('municipio', ''))
        if x['fuente'] == 'BOE' and not x.get('municipio'):
            m = re.search(r'(?:Ayuntamiento|Ajuntament)\s+(?:de\s+|d\')?(.+?)(?:\s*\(|,)', x['titulo'])
            x['municipio'] = municipio_de(m.group(1)) if m else ''
        if x['fuente'] == 'BOE':   # el título del BOE es genérico: se añade la frase que dice qué plazas son
            frase = next((f for f in re.split(r'(?<=[.;:])\s+', x.get('texto', '')) if es_de_policia(f) or re.search(r'(?i)plazas? de|puesto', f) and len(f) > 30), '')
            if frase:
                x['titulo'] = re.sub(r',? referente a la convocatoria.*$', '', x['titulo']) + ' — ' + frase
        x['titulo'] = x['titulo'] if len(x['titulo']) <= 300 else x['titulo'][:297].rsplit(' ', 1)[0] + '…'
        sel.append(x)

    procesos = agrupa(sel)
    fuentes = {}
    for nombre, _ in FUENTES:
        rec = arch['recuento'].get(nombre, {})
        ultimo = max(rec) if rec and nombre != WEBS else None
        salud = arch.get('salud', {}).get(nombre, {})
        fuentes[nombre] = {'ok': not salud.get('error_desde') and bool(rec), 'ultimo': ultimo,
                           'ultimo_ok': salud.get('ultimo_ok') or arch['actualizado'].get(nombre),
                           'error_desde': salud.get('error_desde'), 'error': salud.get('error'),
                           'anuncios_30d': sum(n for f, n in rec.items() if f >= (HOY - dt.timedelta(days=30)).isoformat())}
    datos = {'generado': AHORA(), 'dias': VENTANA, 'fuentes': fuentes,
             'tipos': [[k, e] for k, e, _ in TIPOS], 'fases': [[k, e] for k, e, _ in FASES] + [['otros', 'Otros']],
             'n_anuncios': len(sel), 'procesos': procesos}
    os.makedirs(SALIDA, exist_ok=True)
    if not procesos and os.path.exists(os.path.join(SALIDA, 'datos.json')):
        aviso('No ha salido nada (¿boletines caídos?): se dejan los procesos anteriores y se actualiza el estado.')
        datos['procesos'] = json.load(open(os.path.join(SALIDA, 'datos.json'), encoding='utf-8')).get('procesos', [])
    with open(os.path.join(SALIDA, 'datos.json'), 'w', encoding='utf-8') as f:
        json.dump(datos, f, ensure_ascii=False, separators=(',', ':'))
    plantilla = open(os.path.join(AQUI, 'plantilla.html'), encoding='utf-8').read()
    with open(os.path.join(SALIDA, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(plantilla.replace('/*DATOS*/null', json.dumps(datos, ensure_ascii=False).replace('</', '<\\/')))
    with open(os.path.join(AQUI, 'datos', 'auditoria.json'), 'w', encoding='utf-8') as f:
        json.dump(auditoria(arch, HOY - dt.timedelta(days=min(VENTANA, 365))), f, ensure_ascii=False, indent=1)
    aviso(f'Hecho: {len(sel)} anuncios de Policía Local en {len(procesos)} procesos. Página: docs/index.html')


if __name__ == '__main__':
    main()
