"""Vigía · webs de los ayuntamientos (lo que publican solo en su sede o en su web).

Tres lectores, según la plataforma de cada municipio (lista en ayuntamientos.json):
  - gestiona:   tablón de la sede de Gestiona/espublico  https://<slug>.sedelectronica.es/board   (+ su buscador)
  - sedipualba: tablón de la sede de la Diputació de València  https://<slug>.sede.dival.es/tablondeanuncios/
  - pagina:     una página propia de procesos selectivos (WordPress u otra) con enlaces a documentos;
                se vigila por cambios: cada documento nuevo es un anuncio nuevo.
Nada de IA: lectura del HTML y palabras clave. Cada documento tiene un identificador estable,
así que una pasada nunca duplica lo que ya estaba.
"""
import concurrent.futures as cf, datetime as dt, html, json, os, re, urllib.parse

AQUI = os.path.dirname(os.path.abspath(__file__))
FUENTE = 'Web del Ayuntamiento'
TERMINOS_GESTIONA = ['agent', 'polic', 'oficial', 'intendent', 'inspector', 'comisari', 'bolsa', 'borsa']
EMPLEO = re.compile(r'ocupacio publica|empleo publico|seleccio|selecci[oó]n|personal|recursos humanos|rrhh|processos selectius|procesos selectivos|oposici|bolsa|borsa|convocat|admitid|admes|examen|exercici|ejercicio|nombramiento|nomenament|plazas?|places')


def _limpio(t):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', t or ''))).strip()


def es_de_policia_web(texto, b):
    """En una web municipal basta con «policía» (o un rango propio) si el texto es de empleo;
    «agente» a secas vale si no es otro tipo de agente."""
    n = b.norm(texto)
    if re.search(r'aparcament|aparcamiento|reglament|condecoraci|infortuni|vehicul|licitaci|contrato de|contratacion de (servicios|suministro|obras)|contracte|suministr|subvenci|uniform|cabalgata', n[:200]):
        return False
    if b.es_de_policia(texto):
        return True
    if not EMPLEO.search(n):
        return False
    if re.search(r'\bpolicia\b|\bp\.?l\.?\b|seguretat ciutadana|seguridad ciudadana', n) and not re.search(r'policia nacional|guardia civil', n):
        return True
    return bool(re.search(r'\bagent(e|s|es)?\b', n) and not b.NO_POLICIA.search(n))


def carga_config():
    with open(os.path.join(AQUI, 'ayuntamientos.json'), encoding='utf-8') as f:
        return json.load(f)


# ------------------------------------------------------------------ Gestiona
def _gestiona_filas(r, slug):
    filas = []
    for tr in re.findall(r'<tr>\s*<td class="class_name".*?</tr>', r, re.S):
        doc = re.search(r'href="(https://[^"]+/preview-document/([0-9a-f-]+))"[^>]*title="([^"]*)"[^>]*>([^<]*)</a>', tr)
        celda = lambda c: _limpio((re.search(r'class="' + c + r'"[^>]*>(.*?)</td>', tr, re.S) or [None, ''])[1])
        fecha = re.search(r'(\d{1,2})/(\d{1,2})/(\d{4})', celda('class_dateFrom'))
        if not (doc and fecha):
            continue
        filas.append(dict(id=f'WEB:gestiona:{slug}:{doc.group(2)}', url=doc.group(1),
                          fecha=f'{fecha.group(3)}-{int(fecha.group(2)):02d}-{int(fecha.group(1)):02d}',
                          titulo=_limpio(html.unescape(doc.group(4))), descripcion=celda('class_description') or _limpio(html.unescape(doc.group(3))),
                          categoria=celda('class_boardCategory') + ' ' + celda('class_folderName')))
    return filas


def lee_gestiona(m, b):
    base = f"https://{m['slug']}.sedelectronica.es"
    op = b.abrir()
    s = b.leer(op, base + '/board', timeout=40)
    filas = {f['id']: f for f in _gestiona_filas(s, m['slug'])}
    if not filas and 'emptyRow' not in s:
        raise RuntimeError('el tablón ha cambiado de formato')
    btn = re.search(r"wicketSubmitFormById\('(\w+)', '(\?x=[^']+)', 'search'", s)
    if btn:
        form, url = btn.group(1), html.unescape(btn.group(2))
        for t in TERMINOS_GESTIONA:
            try:
                r = b.leer(op, base + '/board' + url, urllib.parse.urlencode({form + '_hf_0': '', 'description': t, 'search': '1'}).encode(),
                           {'Content-Type': 'application/x-www-form-urlencoded', 'Wicket-Ajax': 'true'}, timeout=40)
                for f in _gestiona_filas(r, m['slug']):
                    filas[f['id']] = f
            except Exception:
                pass
    out = []
    for f in filas.values():
        texto = f"{f['titulo']} {f['descripcion']} {f['categoria']}"
        if es_de_policia_web(texto, b):
            titulo = f['descripcion'] if len(f['descripcion']) > len(f['titulo']) else f['titulo']
            out.append(dict(f, titulo=titulo))
    return out


# ---------------------------------------------------------------- Sedipualba
DUDOSO = re.compile(r'oficial|agent|inspector|prueba|proves|prova|exercici|ejercicio|examen|tipo test|admitid|admes|llista|lista|bolsa|borsa|tribunal|nombramiento|nomenament|aspirant|convocat|bases|selectiv')


def lee_sedipualba(m, b):
    """Sedipualba (de la Diputación de Albacete; en Valencia también como «sede.dival.es»): la dirección sale de la redirección.
    Los títulos son escuetos («ANUNCIO PRUEBA TIPO TEST OFICIALES»): si es de empleo y no dice «policía», se lee el PDF (una vez)."""
    op = b.abrir()
    if m.get('base'):
        base = m['base']
    else:
        with op.open(b.urllib.request.Request(f"https://{m['slug']}.sedipualba.es/", headers={'User-Agent': b.UA}), timeout=40) as r:
            base = re.match(r'https://[^/]+', r.geturl()).group(0) + '/tablondeanuncios/'
    s = b.leer(op, base + 'default.aspx', timeout=40)
    cache = m['_cache']
    out = []
    if 'lblFecha' not in s and 'anuncio.aspx' not in s:
        raise RuntimeError('el tablón ha cambiado de formato')
    for tr in re.findall(r'<tr[^>]*>.*?</tr>', s, re.S):
        a = re.search(r'href="(https://[^"]+/anuncio\.aspx\?id=(\d+))"', tr)
        fecha = re.search(r'lblFecha">\s*(\d{1,2})/(\d{1,2})/(\d{4})', tr)
        celdas = re.findall(r'<td[^>]*>(.*?)</td>', tr, re.S)
        if not (a and fecha and celdas):
            continue
        titulo, ident = _limpio(celdas[-1]), f"WEB:sedipualba:{m['slug']}:{a.group(2)}"
        texto = titulo
        if not es_de_policia_web(titulo, b) and DUDOSO.search(b.norm(titulo)) and b.pypdf:
            if ident not in cache:
                try:
                    det = b.leer(op, a.group(1), timeout=40)
                    doc = re.search(r'href="([^"]+documento\.aspx\?id=\d+)[^"]*"', det)
                    cache[ident] = b._texto_pdf(op, html.unescape(doc.group(1))) [:2000] if doc else ''
                except Exception:
                    cache[ident] = ''
            texto = titulo + ' ' + cache.get(ident, '')
        if es_de_policia_web(texto, b) or b.es_de_policia(texto):
            out.append(dict(id=ident, url=a.group(1), titulo=titulo,
                            fecha=f'{fecha.group(3)}-{int(fecha.group(2)):02d}-{int(fecha.group(1)):02d}'))
    return out


# ------------------------------------------------------------ página propia
def lee_pagina(m, b):
    """Si la página enlaza a una ficha por proceso («seguir»: true), se entra en las fichas de Policía Local (hasta 25)."""
    out = _lee_una_pagina(m['url'], b, m, '')
    if m.get('seguir'):
        op = b.abrir()
        s = b.leer(op, m['url'], timeout=40)
        host = urllib.parse.urlparse(m['url']).netloc
        fichas = []
        for a in re.finditer(r'<a\b[^>]*href="([^"#]+)"[^>]*>(.*?)</a>', s, re.S | re.I):
            url, texto = urllib.parse.urljoin(m['url'], html.unescape(a.group(1))), _limpio(a.group(2))
            if urllib.parse.urlparse(url).netloc == host and url != m['url'] and not re.search(r'\.(pdf|docx?|odt)(\?|$)', url, re.I) \
                    and re.search(r'(?i)polic|agent|\bp\.?l\.?\b|intendent|inspector', texto + ' ' + url) and url not in dict(fichas):
                fichas.append((url, texto[:120]))
        for url, texto in fichas[:25]:
            try:
                out += _lee_una_pagina(url, b, m, texto)
            except Exception:
                pass
    vistos, unicos = set(), []
    for x in out:
        if x['id'] not in vistos:
            vistos.add(x['id']); unicos.append(x)
    return unicos


def _lee_una_pagina(url_pagina, b, m, ctx_enlace):
    """Página de procesos: se recorren títulos (h2-h5) y enlaces a documentos; el título del bloque da el contexto.
    La fecha sale de la ruta del archivo (…/2026/11/…) o, si no la tiene, se pone la del día en que aparece."""
    op = b.abrir()
    s = b.leer(op, url_pagina, timeout=40)
    titulo_pagina = _limpio((re.search(r'<h1[^>]*>(.*?)</h1>', s, re.S) or re.search(r'<title>(.*?)</title>', s, re.S) or [None, ''])[1])
    s = re.sub(r'<(script|style|svg|nav|footer|header)\b.*?</\1>', ' ', s, flags=re.S | re.I)
    out, bloque, seccion, n_docs = [], '', '', 0
    patron = r'<a\b[^>]*role="button"[^>]*>(.*?)</a>|<h[2-5][^>]*>(.*?)</h[2-5]>|<a\b[^>]*href="([^"#]+)"[^>]*>(.*?)</a>'
    for t in re.finditer(patron, s, re.S | re.I):
        if t.group(1) is not None:          # pestañas/acordeones: «PROCESOS ACTIVOS», «COMISIONES DE SERVICIOS»…
            seccion, bloque = _limpio(t.group(1)).capitalize(), ''
            continue
        if t.group(2) is not None:
            bloque = _limpio(t.group(2))
            continue
        url, texto = urllib.parse.urljoin(url_pagina, html.unescape(t.group(3))), _limpio(t.group(4))
        if re.search(r'boe\.es|dogv\.gva\.es|dip-alicante\.es/bop|bop\.dival\.es|bop\.dipcas\.es', url, re.I):
            continue   # enlaces a boletines: eso ya entra por los boletines
        if not (re.search(r'\.(pdf|docx?|odt)(\?|$)|/download|descarga|preview-document|anuncio\.aspx', url, re.I)
                or (m.get('docs') and re.search(m['docs'], url, re.I))) or not texto:
            continue
        n_docs += 1
        contexto = ' — '.join(x for x in ((ctx_enlace or titulo_pagina) if url_pagina != m['url'] else '', bloque) if x)
        completo = ' — '.join(x for x in (seccion if re.search(r'(?i)comisi|bolsa|borsa', seccion) else '', contexto, texto) if x)
        if not es_de_policia_web(completo + ' ' + os.path.basename(urllib.parse.urlparse(url).path).replace('-', ' '), b):
            continue
        f = re.search(r'/(20\d\d)/(\d\d)/', url)
        out.append(dict(id='WEB:pagina:' + url, url=url, titulo=completo[:300],
                        fecha=f'{f.group(1)}-{f.group(2)}-01' if f else None, fecha_aprox=bool(f)))
    if not n_docs and not m.get('seguir'):
        raise RuntimeError('la página ya no enlaza documentos (¿ha cambiado?)')
    return out


LECTORES = {'gestiona': lee_gestiona, 'sedipualba': lee_sedipualba, 'pagina': lee_pagina}


def fuente_webs(desde, hasta, cache, b):
    """Devuelve (anuncios, recuento, fallos) como las demás fuentes. «fallos» = webs que no han respondido."""
    hoy = dt.date.today().isoformat()
    vistos = cache.setdefault('_webs_vistos', {})   # id -> fecha en que se vio por primera vez
    out, fallos, recuento = [], [], {}

    def uno(m):
        m = dict(m, _cache=cache)
        try:
            return m, LECTORES[m['plataforma']](m, b), None
        except Exception as e:
            return m, None, f"{m['municipio']}: {str(e)[:60]}"

    with cf.ThreadPoolExecutor(10) as ex:
        for m, items, err in ex.map(uno, carga_config()):
            if err:
                fallos.append('web ' + err)
                continue
            recuento[m['municipio']] = len(items)
            for x in items:
                vistos.setdefault(x['id'], hoy)
                fecha = x.get('fecha') or vistos[x['id']]
                if x.get('fecha_aprox'):   # en la ruta solo va el mes: mejor el día en que apareció, si es de ese mes
                    fecha = vistos[x['id']] if vistos[x['id']][:7] == fecha[:7] else fecha
                out.append(dict(fuente=FUENTE, fecha=fecha, aprox=bool(x.get('fecha_aprox')) and fecha.endswith('-01'),
                                provincia=m.get('provincia', ''), municipio=m['municipio'],
                                organismo='Ayuntamiento de ' + m['municipio'], titulo=x['titulo'], url=x['url'], id=x['id'],
                                plataforma=m['plataforma']))
    return out, recuento, fallos
