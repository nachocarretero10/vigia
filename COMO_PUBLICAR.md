# Cómo publicar Vigía (una sola vez, unos 15 minutos)

Al terminar tendrás un enlace del tipo `https://TU-USUARIO.github.io/vigia/`.
Se lo mandas a tu amiga, ella lo abre en el móvil y lo añade a la pantalla de inicio.
Desde ahí funciona sola: GitHub revisa los boletines cada mañana y actualiza la app. Es gratis y no usa IA.

## 1 · Crear la cuenta (si no tienes)
1. Entra en https://github.com y pulsa **Sign up**. Usa tu correo y elige un nombre de usuario corto.
2. Confirma el correo.

## 2 · Crear el repositorio
1. Arriba a la derecha, pulsa **+** › **New repository**.
2. En *Repository name* escribe `vigia`.
3. Marca **Public**: GitHub Pages es gratis solo con repositorios públicos.
4. Pulsa **Create repository**.

## 3 · Subir los archivos
1. En la página del repositorio nuevo, pulsa el enlace **uploading an existing file**.
2. Abre la carpeta `C:\Users\nacho\Documents\bolsas_policia_local` en el Explorador.
3. Selecciona **todo su contenido** y arrástralo a la página: `buscar.py`, `plantilla.html`, la carpeta `docs`, la carpeta `.github` y el resto.
   - La carpeta `.github` empieza por punto y puede estar oculta: en el Explorador, *Vista* › *Mostrar* › *Elementos ocultos*.
   - Si la web no acepta la carpeta `.github` al arrastrar, créala a mano: **Add file** › **Create new file**, escribe como nombre `.github/workflows/actualizar.yml`, pega dentro el contenido de ese archivo y guarda.
4. Abajo, pulsa **Commit changes**.

## 4 · Encender la página
1. En el repositorio, pulsa **Settings** › **Pages** (menú de la izquierda).
2. En *Source* elige **Deploy from a branch**.
3. En *Branch* elige **main** y la carpeta **/docs**. Pulsa **Save**.
4. Espera uno o dos minutos y recarga: arriba sale el enlace `https://TU-USUARIO.github.io/vigia/`.

## 5 · Encender la revisión diaria
1. Pulsa la pestaña **Actions**. Si pregunta, pulsa **I understand my workflows, go ahead and enable them**.
2. A la izquierda, pulsa **Actualizar Vigía** › **Run workflow** › **Run workflow** (el verde).
3. En dos o tres minutos debe salir un círculo verde ✓. Desde ese momento se repite sola cada mañana (hacia las 6:30) y a mediodía entre semana.
4. Abre el enlace: arriba pone «Actualizado …» con la fecha de hoy.

## 6 · Pasárselo a ella
Mándale el enlace y esto:
- **iPhone:** ábrelo en Safari › botón Compartir › **Añadir a pantalla de inicio**.
- **Android:** ábrelo en Chrome › menú ⋮ › **Añadir a pantalla de inicio** (o **Instalar aplicación**).

Lo que puede hacer dentro: filtrar por provincia, tipo y municipio; ★ para seguir municipios; ✓ para marcar lo ya visto.
La etiqueta verde **Nuevo** marca lo que ha salido desde la última vez que abrió la app.

## Si algo falla
- **La pestaña Actions sale en rojo:** abre la ejecución y mira el último paso. Lo normal es que un boletín no haya respondido ese día; al día siguiente vuelve a intentarlo. Si sale en rojo varios días seguidos, pásame el texto del error.
- **Abajo, en la app, una fuente sale con ✗:** ese día ese boletín no contestó. Las demás siguen funcionando.
- **GitHub avisa de que ha desactivado la revisión** (pasa si un repositorio está 60 días sin actividad): en **Actions**, pulsa **Enable workflow**.
- **No sé si los boletines dejan entrar a los servidores de GitHub,** que están fuera de España. Lo sabremos en el paso 5: si las cinco fuentes salen con ✓, todo está bien.

## Para probarla en el portátil sin publicar
Doble clic en `ACTUALIZAR_Y_ABRIR.cmd`: revisa los boletines y abre `docs\index.html`.
