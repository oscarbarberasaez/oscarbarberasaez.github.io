# Web personal de Oscar Barberá Sáez

Una sola fuente de datos (un `.bib` y un `perfil.toml`) produce la web entera: portada con las publicaciones y una página por trabajo preparada para Google Scholar. Nada se escribe a mano en el HTML.

## Añadir un trabajo

1. Pon el PDF (texto buscable, ≤ 5 MB, la versión que permita la editorial) y una miniatura (una figura real del trabajo, PNG o JPG) en `archivos/`.
2. Añade su entrada a `publicaciones.bib`, con autores en «Apellidos, Nombre and …». Además de los campos estándar (`title`, `author`, `journal`/`booktitle`, `year`, `month`, `volume`, `number`, `pages`, `doi`, `eprint` + `archiveprefix = {arXiv}`), puede llevar:

| Campo | Qué es |
|---|---|
| `resumen` | El resumen completo (Google Scholar lo pide visible en la página) |
| `llano` | Una frase en lenguaje llano para la portada |
| `pdf`, `miniatura`, `figura`, `pie` | Archivos en `archivos/` y el pie de la figura grande |
| `codigo`, `video`, `proyecto`, `laminas`, `poster`, `repositorio` | Enlaces (repositorio: la copia en RUA) |
| `destacada = {si}` | Sale en el filtro «Destacadas», que es el que se ve al entrar |
| `version`, `licencia` | p. ej. «Aceptada por la revista (postprint)», «CC BY 4.0» |

3. Genera y prueba:

```bash
python herramientas/generar.py datos sitio
python -m pytest -q herramientas/pruebas
```

El generador **para** si falta título, autores o año, si una clave se repite o tiene caracteres que no valen para una URL, si un archivo no existe, o si un PDF pesa más de 5 MB, no tiene texto o no se abre. **Avisa** de los trabajos sin PDF, sin resumen o en los que no encuentra a Oscar (`variantes_nombre` en `perfil.toml`).

Para verlo sin servidor, añade `--local` y abre `sitio/index.html`.

## Añadir un proyecto

Cada `[[proyectos]]` de `perfil.toml` es una tarjeta de la sección «Proyectos»: `titulo`, `frase`, `imagen` (en `img/`) y `enlaces`. Si además lleva `clave`, tiene **página propia** en `proyectos/<clave>/` (`en/projects/<clave>/` en inglés) y el título y la imagen de la tarjeta llevan a ella en lugar de salir de la web. La página se rellena con:

| Campo | Qué es |
|---|---|
| `clave` | La URL de la página (letras, números, `-` y `_`) |
| `tipo` | La etiqueta roja sobre el título, p. ej. «Código abierto» (por defecto, «Proyecto») |
| `estado` | Opcional, p. ej. «Próximamente» (con `estado_en`): etiqueta junto al título en la tarjeta y tras el tipo en la página. Sin `enlaces`, la tarjeta no sale de la web |
| `enlaces` | Los botones de la página (el primero, en rojo) y los enlaces de la tarjeta |
| `datos` | Lista de `{nombre, valor}` para la ficha, a la derecha del título (licencia, lenguaje…) |
| `figuras` | Lista de `{imagen, pie}`: la primera, a todo el ancho; las demás, en galería |
| `[[proyectos.cifras]]` | Cifras grandes en rojo: `valor` y `texto` (qué mide) |
| `texto` | Una explicación breve; los párrafos se separan con una línea en blanco y admiten *cursiva* |
| `[[proyectos.secciones]]` | Secciones numeradas: `titulo`, `texto`, `figuras` y una `[proyectos.secciones.tabla]` con `cabecera` y `filas` |

Las figuras se numeran de corrido en toda la página. Cada texto lleva su versión inglesa en `<campo>_en` (también `cabecera_en` y `filas_en`, con las mismas filas y columnas). El generador **para** si una clave se repite o no vale para una URL, si faltan el título o el contenido (un texto o una sección), si una figura no existe o si una tabla tiene filas de distinto ancho que su cabecera. Ejemplo completo en `herramientas/ejemplo/perfil.toml`.

## Lo que sale

- `index.html`: presentación, perfiles (Scholar, ORCID, GitHub, CV), publicaciones por año con filtro y BibTeX que se copia al pulsar, proyectos y vídeos.
- `proyectos/<clave>/`: la página de cada proyecto que lleva `clave`.
- `publicaciones/<clave>/`: `index.html` con las etiquetas `citation_*` y JSON-LD, resumen visible, cita APA y BibTeX; el PDF `<clave>.pdf` en la misma carpeta (como pide Google Scholar); `<clave>.bib`; la miniatura y la figura.
- `estilo.css` (la marca), `robots.txt`, `sitemap.xml`, `.nojekyll`.

## Estructura

- `datos/perfil.toml`: presentación, perfiles, proyectos, vídeos y contacto.
- `datos/publicaciones.bib` y `datos/archivos/`: los trabajos y sus PDF, miniaturas y figuras.
- `datos/img/`: imágenes de proyectos y vídeos.
- `herramientas/`: el generador, sus pruebas y un ejemplo completo (`herramientas/ejemplo/`).
- `.github/workflows/web.yml`: en cada push pasa las pruebas, genera el sitio y, si está activado, lo publica.

Las rutas de los comandos de arriba, en este repositorio: `python herramientas/generar.py datos sitio --local` y `python -m pytest -q herramientas/pruebas`.

## Publicar

El repositorio es privado y la web está sin publicar. Para abrirla:

1. Rellena `datos/` con tus perfiles y trabajos reales.
2. Sin dominio propio, la web queda en https://oscarbarberasaez.github.io/. Haz el repositorio público (Settings → General → Danger Zone; GitHub Pages gratis solo publica repositorios públicos).
3. Settings → Pages → Source: «GitHub Actions».
4. Settings → Secrets and variables → Actions → Variables: crea `PUBLICAR` con valor `si`.
5. Dominio propio: cómpralo, pon `dominio = "tudominio.es"` y `url_base = "https://tudominio.es/"` en `perfil.toml`, añade el dominio en Settings → Pages y crea en tu proveedor los registros DNS que indica GitHub (A a 185.199.108.153, .109, .110 y .111, o un CNAME a `oscarbarberasaez.github.io` para `www`). Marca «Enforce HTTPS» cuando aparezca.
6. Da de alta la web en Google Search Console (opcional) y espera unas semanas a que Google Scholar la indexe.

La plantilla original de todo esto está en la skill `identidad-doctorado` (`web/`); si mejoras el generador aquí, copia los cambios allí.

## Ejemplo

`herramientas/ejemplo/` tiene un perfil y cinco trabajos de ejemplo (revista, congreso, preprint, taller sin PDF, TFM). Sitio generado: https://claude.ai/artifact/DZR6pHtUEUGjzUUXyd8UmF
