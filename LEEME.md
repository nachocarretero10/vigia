# Vigía · Policía Local CV

App web para el móvil. Cada día revisa los boletines oficiales y enseña solo lo de Policía Local en la Comunitat Valenciana:
bolsas, oposiciones, interinos, movilidad, comisiones de servicios, listas de admitidos, exámenes y nombramientos.
No usa IA: lee los boletines y filtra por palabras clave.

- **Publicarla para que funcione sola (gratis, GitHub):** ver `COMO_PUBLICAR.md`.
- **Probarla en el portátil:** doble clic en `ACTUALIZAR_Y_ABRIR.cmd`, o `python buscar.py --dias 120` y abrir `docs/index.html`.

## Qué hay en la carpeta
| Archivo | Qué es |
|---|---|
| `buscar.py` | Lee los boletines y escribe `datos/` y `docs/` (Python 3 + `pypdf`, ver `requirements.txt`) |
| `plantilla.html` | Diseño de la app; `buscar.py` le mete los datos |
| `docs/` | La app publicada: página, datos, icono, manifest y service worker (instalable y usable sin conexión) |
| `.github/workflows/actualizar.yml` | Tarea diaria de GitHub: ejecuta `buscar.py` y guarda `docs/` y `datos/` |

## De dónde salen los datos (se lee CADA boletín entero y se filtra aquí)
| Fuente | Cómo se lee |
|---|---|
| BOE | API de datos abiertos: sumario de cada día; de los anuncios de ayuntamientos de la CV se lee el texto (dice qué plazas son y el plazo) |
| DOGV | API JSON del portal: calendario de números y sumario completo de cada fecha |
| BOP Valencia | Calendario del portal: el boletín completo de cada día, página a página, comprobando que no falta ningún anuncio |
| BOP Alicante | Servicio de consulta por fecha de la sede electrónica (todos los edictos del día) |
| BOP Castellón | Lista de todos los anuncios de cada mes + búsqueda de texto completo («policia», «agent»); el título se saca del PDF |

- `datos/archivo.json`: todo lo que puede ser de Policía Local (unos 13 meses), para no volver a leerlo cada día. La tarea diaria repasa los últimos 10 días.
- `datos/auditoria.json`: anuncios y días leídos por fuente, y días laborables sin boletín (para detectar huecos).
- Primera vez o para rehacerlo todo: `python buscar.py --dias 400` (unos 8 minutos).
- La app agrupa por proceso (municipio + plaza + bolsa/plazas/comisión), enseña arriba el último anuncio y el historial debajo, y calcula «plazo abierto hasta…» cuando el anuncio dice los días (aproximado).
- No se revisan las webs de cada ayuntamiento.
