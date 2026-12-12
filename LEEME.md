# Vigía · Policía Local CV

App web para el móvil. Cada día revisa los boletines oficiales y enseña solo lo de Policía Local en la Comunitat Valenciana:
bolsas, oposiciones, interinos, movilidad, comisiones de servicios, listas de admitidos, exámenes y nombramientos.
No usa IA: lee los boletines y filtra por palabras clave.

- **Publicarla para que funcione sola (gratis, GitHub):** ver `COMO_PUBLICAR.md`.
- **Probarla en el portátil:** doble clic en `ACTUALIZAR_Y_ABRIR.cmd`, o `python buscar.py --dias 120` y abrir `docs/index.html`.

## Qué hay en la carpeta
| Archivo | Qué es |
|---|---|
| `buscar.py` | Lee los boletines y escribe `docs/datos.json` y `docs/index.html` (Python 3, sin instalar nada más) |
| `plantilla.html` | Diseño de la app; `buscar.py` le mete los datos |
| `docs/` | La app publicada: página, datos, icono, manifest y service worker (instalable y usable sin conexión) |
| `.github/workflows/actualizar.yml` | Tarea diaria de GitHub: ejecuta `buscar.py` y guarda `docs/` |

## De dónde salen los datos
| Fuente | Cómo se lee |
|---|---|
| BOE | API de datos abiertos (sumario diario); se lee el texto de cada anuncio de ayuntamientos de la CV |
| DOGV | API JSON del portal del DOGV (sumario por fecha) |
| BOP Valencia | Buscador del portal («policia local» + fechas), todas las páginas |
| BOP Alicante | Servicio de consulta por fecha de la sede electrónica |
| BOP Castellón | Boletines anteriores del buscador (los ~30 últimos, unos dos meses y medio) |

Los tablones de anuncios de cada ayuntamiento no se revisan.
«Nuevo» = no estaba la última vez que se abrió la app en ese móvil (se guarda en el propio móvil).
