"""Vigía · Policía Local CV
Lee los boletines oficiales (BOE, DOGV y BOP de Valencia, Alicante y Castellón),
se queda con lo que es de Policía Local y genera docs/datos.json + docs/index.html
(la carpeta docs/ es la que publica GitHub Pages).

Uso:  python buscar.py            (últimos 90 días)
      python buscar.py --dias 120
Solo usa la biblioteca estándar de Python 3.
"""
import argparse, concurrent.futures as cf, datetime as dt, html, http.cookiejar, json, os, re, sys, unicodedata
import urllib.parse, urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(AQUI, 'docs')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36'
HOY = dt.date.today()


# ---------------------------------------------------------------- utilidades
def abrir(opener=None):
    if opener is None:
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    opener.addheaders = [('User-Agent', UA), ('Accept-Language', 'es-ES,es;q=0.9')]
    return opener


def leer(op, url, datos=None, cabeceras=None, timeout=60):
    req = urllib.request.Request(url, datos, cabeceras or {})
    with op.open(req, timeout=timeout) as r:
        b = r.read()
        cs = r.headers.get_content_charset()
    for enc in [cs, 'utf-8', 'cp1252']:
        if not enc:
            continue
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


def dias(n):
    return [HOY - dt.timedelta(days=i) for i in range(n)]


def aviso(msg):
    print(msg, flush=True)


# ------------------------------------------------------------- clasificación
ES_POLICIA = re.compile(r'polic(i|e)a local|policia municipal|agent(e|s|es)? de (la )?policia|cos de policia local|cuerpo de (la )?policia local')
TIPOS = [  # (clave, etiqueta, patrón) — orden = prioridad
    ('bolsa', 'Bolsa', r'\bbolsa|\bborsa'),
    ('interino', 'Interinos', r'interin'),
    ('comision', 'Comisión de servicios', r'comision de servicio|comissio de servei'),
    ('movilidad', 'Movilidad', r'movilidad|mobilitat'),
    ('oposicion', 'Oposición / plazas', r'oposicio|bases|convocatoria|plazas?\b|places?\b|\boep\b|oferta de empleo|oferta d.ocupacio|proceso selectivo|proces selectiu|provision|provisio'),
]
FASES = [  # orden = prioridad
    ('listas', 'Listas de admitidos', r'admitid|admes|excluid|exclos|llista|lista'),
    ('nombramiento', 'Nombramientos', r'nombramiento|nomenament|toma de posesion|presa de possessio|en practicas'),
    ('bases', 'Bases y convocatoria', r'\bbases\b|\bconvocatoria de\b|aprobacion de la convocatoria|oferta de empleo|\boep\b'),
    ('examen', 'Exámenes y pruebas', r'examen|ejercicio|exercici|prueba|\bproves\b|\bprova\b|calificacion|qualificacio|aptitud fisica|psicotecnic|reconocimiento medico'),
    ('tribunal', 'Tribunal', r'tribunal|organ tecnic|organo tecnico|comision de valoracion'),
]


def clasifica(texto):
    n = norm(texto)
    tipos = [k for k, _, p in TIPOS if re.search(p, n)]
    fase = next((k for k, _, p in FASES if re.search(p, n)), 'otros')
    return tipos or ['otros'], fase


def es_de_policia(texto):
    return bool(ES_POLICIA.search(norm(texto)))


def municipio_de(t):
    t = limpio(t)
    t = re.sub(r"(?i)^(excm[oa]\.?\s+|il\.?lm[oa]\.?\s+|ilm[oa]\.?\s+)", '', t)
    m = re.search(r"(?i)(?:ayuntamiento|ajuntament)\s+(?:de\s+(?:la\s+|l'|les\s+|los\s+|el\s+)?|d'|del\s+)?(.+)", t)
    if m:
        t = m.group(1)
    t = re.sub(r"\s*\((?:alicante|alacant|valencia|valència|castellón|castelló|castellon)[^)]*\)\s*$", '', t, flags=re.I)
    t = t.strip(" .,")
    if t.isupper():
        t = t.title().replace("D'", "d'").replace("L'", "l'").replace(' De ', ' de ').replace(' Del ', ' del ')
    return t


PROV_PAT = [('Alicante', r'alicante|alacant'), ('Valencia', r'valencia'), ('Castellón', r'castellon|castello')]


# ------------------------------------------------------------------- fuentes
def fuente_boe(n_dias):
    """BOE: API de datos abiertos (sumario diario). Sección II.B, Administración Local, ayuntamientos de la CV."""
    op = abrir()
    out = []

    def un_dia(d):
        url = f'https://www.boe.es/datosabiertos/api/boe/sumario/{d:%Y%m%d}'
        try:
            j = json.loads(leer(op, url, cabeceras={'Accept': 'application/json'}, timeout=40))
        except Exception:
            return []
        res = []
        lista = lambda v: v if isinstance(v, list) else ([v] if isinstance(v, dict) else [])
        for diario in lista((j.get('data') or {}).get('sumario', {}).get('diario')):
            for sec in lista(diario.get('seccion')):
                if sec.get('codigo') not in ('2B',):
                    continue
                for dep in lista(sec.get('departamento')):
                    if 'LOCAL' not in (dep.get('nombre') or '').upper():
                        continue
                    for ep in lista(dep.get('epigrafe')) + [dep]:
                        for it in lista(ep.get('item')):
                            tit = it.get('titulo', '')
                            n = norm(tit)
                            prov = next((p for p, pat in PROV_PAT if re.search(r'\((?:' + pat + r')', n)), None)
                            if not prov:
                                continue
                            pdf = (it.get('url_pdf') or {})
                            pdf = pdf.get('texto') if isinstance(pdf, dict) else pdf
                            m = re.search(r'(?:Ayuntamiento|Ajuntament)\s+(?:de\s+|d\')?(.+?)\s*\(', tit)
                            res.append(dict(fuente='BOE', fecha=d.isoformat(), provincia=prov,
                                            municipio=municipio_de(m.group(1)) if m else '',
                                            titulo=tit, url=pdf or it.get('url_html'), id='BOE:' + it.get('identificador', tit)))
        return res

    with cf.ThreadPoolExecutor(8) as ex:
        for r in ex.map(un_dia, dias(n_dias)):
            out += r

    # Los títulos del BOE dicen «varias plazas»: se lee el texto de cada anuncio y se añade la frase de Policía Local.
    def detalle(x):
        try:
            xml = leer(op, 'https://www.boe.es/diario_boe/xml.php?id=' + x['id'][4:], timeout=40)
            m = re.search(r'<texto>(.*?)</texto>', xml, re.S)
            texto = limpio(m.group(1)) if m else ''
        except Exception:
            return x
        for frase in re.split(r'(?<=[.;])\s+', texto):
            if es_de_policia(frase):
                x['titulo'] += ' — ' + (frase if len(frase) < 260 else frase[:257] + '…')
                break
        return x

    with cf.ThreadPoolExecutor(8) as ex:
        out = list(ex.map(detalle, out))
    return out


def fuente_dogv(n_dias):
    """DOGV: API JSON del portal (un sumario por fecha)."""
    op = abrir()
    desde = HOY - dt.timedelta(days=n_dias)
    fechas = []
    d = dt.date(desde.year, desde.month, 1)
    while d <= HOY:
        fin = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
        try:
            cal = json.loads(leer(op, f'https://dogv.gva.es/dogv-portal/dogv/calendar?startDate={d.year}-{d.month}-1&endDate={fin.year}-{fin.month}-{fin.day}'))
            fechas += [c['fecha'] for c in cal if c['fecha'] >= desde.isoformat()]
        except Exception as e:
            aviso(f'  DOGV calendario {d:%m/%Y}: {e}')
        d = fin + dt.timedelta(days=1)

    def un_dia(f):
        try:
            j = json.loads(leer(op, f'https://dogv.gva.es/dogv-portal/dogv?date={f}&lang=es_es', timeout=40))
        except Exception:
            return []
        res = []
        for x in j.get('disposiciones', []):
            res.append(dict(fuente='DOGV', fecha=f, provincia='', municipio=municipio_de(x.get('organismo', '')) if 'yuntamiento' in x.get('organismo', '') or 'juntament' in x.get('organismo', '') else '',
                            organismo=x.get('organismo', ''), titulo=x.get('titulo', ''),
                            url='https://dogv.gva.es/datos' + x['urlPdf'] if x.get('urlPdf') else 'https://dogv.gva.es/',
                            id='DOGV:' + str(x.get('codigoInsercion') or x.get('id'))))
        return res

    out = []
    with cf.ThreadPoolExecutor(6) as ex:
        for r in ex.map(un_dia, sorted(set(fechas))):
            out += r
    return out


def fuente_bop_alicante(n_dias):
    """BOP Alicante: servicio web de la sede (consulta por fecha)."""
    op = abrir()
    base = 'https://sede.diputacionalicante.es/wp-content/themes/Desarrollo-Diputacion/webservices/wseConsultaAjax.php'

    def un_dia(d):
        if d.weekday() >= 5:
            return []
        p = f'<raiz><entrada><registro><fechaPub>{d:%d/%m/%Y}</fechaPub><tipoorganismo></tipoorganismo></registro></entrada></raiz>'
        try:
            j = json.loads(leer(op, base + '?' + urllib.parse.urlencode({'nemo': 'BOP_CON', 'param': p, 'usuario': '-'}), timeout=40))
        except Exception:
            return []
        res = []
        for b in (j.get('boletin') or {}).get('bop', []) or j.get('bop', []) or []:
            for r in b.get('registro', []):
                g = lambda k: (r.get(k) or [''])[0]
                res.append(dict(fuente='BOP Alicante', fecha=d.isoformat(), provincia='Alicante',
                                municipio=g('denominacion') if 'AYUNTAMIENTO' in g('abreviatura').upper() else '',
                                organismo=g('ampliacion'), titulo=g('extracto').capitalize(), url=g('ubicacion'),
                                id='BOPA:' + g('anyo') + '/' + g('edicto')))
        return res

    out = []
    with cf.ThreadPoolExecutor(6) as ex:
        for r in ex.map(un_dia, dias(n_dias)):
            out += r
    return out


def _vs(s):
    m = re.search(r'name="javax\.faces\.ViewState"[^>]*value="([^"]+)"', s) or re.search(r'javax\.faces\.ViewState[^>]*><!\[CDATA\[([^\]]+)\]\]>', s)
    return m.group(1) if m else None


AJAX = {'Faces-Request': 'partial/ajax', 'X-Requested-With': 'XMLHttpRequest',
        'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8'}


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
            municipio=municipio_de(ent.group(1)) if ent and 'juntament' in ent.group(1) else '',
            organismo=limpio(ent.group(1)) if ent else '', titulo=limpio(tit.group(1)),
            url=f'https://bop.dival.es/bop/downloads?anuncioNumReg={reg.group(1)}&lang=es', id='BOPV:' + reg.group(1)))
    return res


def _valencia_busca(clave, ini, fin):
    """Una búsqueda por palabra clave y fechas y todas sus páginas (25 por página).
    El portal rechaza algunas fechas («Value is not valid»): se corre el día hasta que la acepta."""
    U = 'https://bop.dival.es/bop/xhtml/portal.xhtml'
    for _ in range(12):
        op = abrir()
        s = leer(op, 'https://bop.dival.es/bop/')
        f_busq = re.search(r'buscarBtn&quot;,f:&quot;([^&]+)&quot;', s).group(1)
        d = {'javax.faces.partial.ajax': 'true', 'javax.faces.source': 'buscarBtn', 'javax.faces.partial.execute': '@all',
             'javax.faces.partial.render': 'messages boletines3 edictos', 'buscarBtn': 'buscarBtn', f_busq: f_busq,
             'filtroCalendarioIni_input': ini.strftime('%d/%m/%Y'), 'filtroCalendarioFin_input': fin.strftime('%d/%m/%Y'),
             'buscador': clave, 'javax.faces.ViewState': _vs(s)}
        r = leer(op, U, urllib.parse.urlencode(d).encode(), AJAX)
        err = re.search(r'error-summary">([^<]*)', r)
        if not err:
            break
        if 'Des de' in err.group(1):
            ini += dt.timedelta(days=1)
        else:
            fin -= dt.timedelta(days=1)
    else:
        raise RuntimeError('el buscador no acepta las fechas')
    items = _valencia_parse(r)
    m = re.search(r'del \d+ al \d+ de (\d+)', r)
    total = int(m.group(1)) if m else len(items)
    f_list = re.search(r'list:0:j_idt\d+&quot;,f:&quot;([^&]+)&quot;', r)
    vs = _vs(r) or _vs(s)
    for first in range(25, total, 25):
        p = {'javax.faces.partial.ajax': 'true', 'javax.faces.source': 'list', 'javax.faces.partial.execute': 'list',
             'javax.faces.partial.render': 'list', 'javax.faces.behavior.event': 'page', 'javax.faces.partial.event': 'page',
             'list_pagination': 'true', 'list_first': str(first), 'list_rows': '25', 'list_skipChildren': 'true',
             'list_encodeFeature': 'true', f_list.group(1): f_list.group(1), 'javax.faces.ViewState': vs}
        items += _valencia_parse(leer(op, U, urllib.parse.urlencode(p).encode(), AJAX))
    return items, ini


def fuente_bop_valencia(n_dias):
    """BOP Valencia: buscador del portal (palabra clave + fechas)."""
    vistos = {}
    for clave in ('policia local', 'agente de policia'):
        items, _ = _valencia_busca(clave, HOY - dt.timedelta(days=n_dias), HOY)
        for x in items:
            vistos[x['id']] = x
    return list(vistos.values())


MESES = {m: i + 1 for i, m in enumerate('enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre'.split())}


def fuente_bop_castellon(n_dias):
    """BOP Castellón: boletines anteriores del buscador (uno a uno)."""
    url = 'https://bop.dipcas.es/PortalBOP/buscador/'
    op = abrir()
    s = leer(op, url)
    vs = _vs(re.search(r'<form id="busquedaBoletinesForm".*?</form>', s, re.S).group(0))
    enlaces = []
    for m in re.finditer(r'<a id="(busquedaBoletinesForm:j_idt\d+:\d+:j_idt\d+)"(.*?)</a>', s, re.S):
        t = re.findall(r'<span class="text">([^<]*)</span>', m.group(2))
        if len(t) >= 4:
            enlaces.append((m.group(1), re.sub(r'\D', '', t[0]), re.sub(r'\D', '', t[1]), t[2].strip(), t[3].strip()))
    out = []
    desde = HOY - dt.timedelta(days=n_dias)
    for sid, num, dia, mes, anyo in enlaces:
        try:
            f = dt.date(int(anyo), MESES[mes.lower()], int(dia))
        except Exception:
            continue
        if f < desde:
            continue
        d = {'javax.faces.partial.ajax': 'true', 'javax.faces.source': sid, 'javax.faces.partial.execute': sid,
             'javax.faces.partial.render': 'busquedaBoletinesForm', sid: sid, 'busquedaBoletinesForm': 'busquedaBoletinesForm',
             'javax.faces.ViewState': vs}
        try:
            r = leer(op, url, urllib.parse.urlencode(d).encode(), AJAX)
        except Exception as e:
            aviso(f'  BOP Castellón nº {num}: {e}')
            continue
        vs = _vs(r) or vs
        ent = ''
        for m in re.finditer(r'class="titulo3">([^<]*)<|href="(https://bop\.dipcas\.es/PortalBOP/api/descargarAnuncio/[^"]+)"|class="titulo4">([^<]*)<', r):
            if m.group(1) is not None:
                ent = limpio(m.group(1))
            elif m.group(2):
                pdf = m.group(2)
            elif m.group(3) is not None:
                out.append(dict(fuente='BOP Castellón', fecha=f.isoformat(), provincia='Castellón',
                                municipio=municipio_de(ent) if re.search(r'(?i)ajuntament|ayuntamiento', ent) else '',
                                organismo=ent, titulo=limpio(m.group(3)), url=pdf, id='BOPC:' + pdf.rsplit('/', 1)[-1]))
    return out


FUENTES = [('BOE', fuente_boe), ('DOGV', fuente_dogv), ('BOP Valencia', fuente_bop_valencia),
           ('BOP Alicante', fuente_bop_alicante), ('BOP Castellón', fuente_bop_castellon)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dias', type=int, default=90)
    a = ap.parse_args()
    aviso(f'Buscando en los boletines de los últimos {a.dias} días…')
    todo, estado = [], {}
    with cf.ThreadPoolExecutor(len(FUENTES)) as ex:
        fut = {ex.submit(fn, a.dias): nombre for nombre, fn in FUENTES}
        for f in cf.as_completed(fut):
            nombre = fut[f]
            try:
                r = f.result()
                estado[nombre] = {'ok': True, 'leidos': len(r)}
                aviso(f'  {nombre}: {len(r)} anuncios leídos')
                todo += r
            except Exception as e:
                estado[nombre] = {'ok': False, 'error': str(e)[:200]}
                aviso(f'  {nombre}: ERROR {e}')

    # municipio -> provincia, aprendido de todo lo que publican los tres BOP
    munis = {'alicante': 'Alicante', 'alacant': 'Alicante', 'valencia': 'Valencia', 'castellon de la plana': 'Castellón',
             'castello de la plana': 'Castellón'}
    def claves(nombre):
        n = re.sub(r'\((la|el|les|els|los|l)\)', '', norm(nombre))
        return [k.strip() for k in re.split(r'[/-]', n) if len(k.strip()) > 2]
    for x in todo:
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
    sel, vistos = [], set()
    for x in todo:
        texto = x['titulo'] + ' ' + x.get('organismo', '')
        if not es_de_policia(texto) or x['id'] in vistos:
            continue
        vistos.add(x['id'])
        x['tipos'], x['fase'] = clasifica(x['titulo'])
        if (x['tipos'] == ['otros'] and x['fase'] == 'otros') or re.search(r'subvenc|convenio|conveni\b', norm(x['titulo'])) and 'bolsa' not in norm(x['titulo']) and 'borsa' not in norm(x['titulo']):
            continue  # de Policía Local pero no es empleo (convenios, subvenciones, reglamentos…)
        if not x.get('provincia'):
            x['provincia'] = provincia_de(x.get('municipio', ''))
        sel.append(x)
    sel.sort(key=lambda x: (x['fecha'], x['fuente']), reverse=True)
    datos = {'generado': dt.datetime.now().isoformat(timespec='minutes'), 'dias': a.dias, 'fuentes': estado,
             'tipos': [[k, e] for k, e, _ in TIPOS] + [['otros', 'Otros']],
             'fases': [[k, e] for k, e, _ in FASES] + [['otros', 'Otros']], 'convocatorias': sel}
    os.makedirs(SALIDA, exist_ok=True)
    if len(sel) == 0 and os.path.exists(os.path.join(SALIDA, 'datos.json')):
        aviso('No ha salido nada (¿boletines caídos?): se deja la página anterior.')
        return
    json.dump(datos, open(os.path.join(SALIDA, 'datos.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    plantilla = open(os.path.join(AQUI, 'plantilla.html'), encoding='utf-8').read()
    open(os.path.join(SALIDA, 'index.html'), 'w', encoding='utf-8').write(
        plantilla.replace('/*DATOS*/null', json.dumps(datos, ensure_ascii=False).replace('</', '<\\/')))
    aviso(f'Hecho: {len(sel)} publicaciones de Policía Local. Abre docs/index.html')


if __name__ == '__main__':
    main()
