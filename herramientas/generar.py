"""Genera la web personal de Oscar a partir de un .bib y un perfil.

    python generar.py <carpeta de datos> <carpeta de salida> [--local]

--local enlaza a «carpeta/index.html» para abrir el sitio con doble clic, sin servidor
(en GitHub Pages no hace falta: allí las carpetas sirven su index.html).

La carpeta de datos tiene:
    perfil.toml          presentación, perfiles, proyectos, vídeos, contacto (ver ejemplo/)
    publicaciones.bib    una entrada por trabajo, en «Apellidos, Nombre and …»
    archivos/            PDF, miniaturas y figuras que nombran los campos pdf, miniatura y figura

Campos propios del .bib (además de los estándar): resumen (abstract completo), llano (una frase
para no especialistas), pdf, miniatura, figura, pie, codigo, video, proyecto, laminas, poster,
repositorio, destacada = {si}, version, licencia, idioma (del trabajo: «en» por defecto),
estado (p. ej. «Aceptado · actas pendientes», con estado_en; sale como etiqueta).

Bilingüe: la web sale en español y en inglés (el idioma_principal de perfil.toml en la raíz,
el otro en /en/ o /es/). Cada texto de perfil.toml y del .bib tiene su versión inglesa en
<campo>_en (presentacion_en, ahora_en, llano_en, pie_en, version_en, licencia_en, titulo_en…);
si falta, avisa y usa el español. El resumen va en el idioma original del trabajo; resumen_es o
resumen_en son traducciones opcionales. Las etiquetas de Google Scholar y el PDF van solo en la
página del idioma del trabajo, para que Scholar no lo cuente dos veces.

Sale un sitio estático listo para GitHub Pages: index.html, una página por trabajo en
publicaciones/<clave>/ (con su PDF en la misma carpeta y las etiquetas citation_* que lee
Google Scholar), estilo.css, robots.txt, sitemap.xml y .nojekyll.

Para con error (código 1) si falta un dato obligatorio, una clave se repite, un archivo no
existe o un PDF no sirve para Google Scholar (más de 5 MB o sin texto). Avisa, sin parar, de lo
que conviene arreglar (trabajos sin PDF o sin resumen, o en los que no aparece Oscar).
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
import tomllib
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bib  # noqa: E402
import graficas  # noqa: E402

try:   # guiones blandos para el texto justificado de las páginas de proyecto
    import pyphen
except ImportError:   # sin pyphen el texto sale igual, sin cortar palabras
    pyphen = None

AQUI = Path(__file__).resolve().parent
FUENTES = ("https://fonts.googleapis.com/css2?family=Archivo:ital,wdth,wght@0,62..125,300..900;"
           "1,62..125,300..900&family=Source+Serif+4:ital,opsz,wght@0,8..60,300..800;1,8..60,300..700&display=swap")
TIPOS = {"article": "revista", "inproceedings": "congreso", "conference": "congreso", "phdthesis": "tesis",
         "mastersthesis": "tesis", "misc": "otro", "unpublished": "otro", "techreport": "informe", "book": "libro",
         "incollection": "capitulo"}
NOMBRE_TIPO = {"revista": "Revista", "congreso": "Congreso", "preprint": "Preprint", "tesis": "Tesis",
               "informe": "Informe", "libro": "Libro", "capitulo": "Capítulo", "otro": "Otro"}
PLURAL_TIPO = {"revista": "Revistas", "congreso": "Congresos", "preprint": "Preprints", "tesis": "Tesis",
               "informe": "Informes", "libro": "Libros", "capitulo": "Capítulos", "otro": "Otros"}
CAMPOS_BIBTEX = ("title", "author", "journal", "booktitle", "school", "institution", "publisher", "year",
                 "month", "volume", "number", "pages", "address", "doi", "url", "eprint", "archiveprefix", "primaryclass", "note")
MESES = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10,
         "nov": 11, "dec": 12}
MAX_PDF = 5 * 1024 * 1024

e = html.escape


def sin_acentos(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").lower()


def cursivas(s: str) -> str:
    """Escapa el texto y convierte *así* en <em>así</em>."""
    return re.sub(r"\*(.+?)\*", r"<em>\1</em>", e(s))


@dataclass
class Pub:
    clave: str
    tipo: str
    titulo: str
    autores: list[tuple[str, str]]
    anio: int
    mes: int | None
    dia: int | None
    lugar: str
    campos: dict
    crudo: dict
    destacada: bool = False
    es_mio: list[bool] = field(default_factory=list)

    def c(self, k: str) -> str:
        return self.campos.get(k, "")


class Errores:
    def __init__(self):
        self.fallos, self.avisos = [], []

    def fallo(self, m):
        self.fallos.append(m)

    def aviso(self, m):
        self.avisos.append(m)


def es_oscar(ap: str, nom: str, variantes: list[str]) -> bool:
    for v in variantes:
        vap, _, vnom = v.partition(",")
        if sin_acentos(ap) == sin_acentos(vap.strip()) and (not vnom.strip() or not nom or
                                                            sin_acentos(nom)[:1] == sin_acentos(vnom.strip())[:1]):
            return True
    return False


def cargar_pubs(datos: Path, perfil: dict, err: Errores) -> list[Pub]:
    texto = (datos / "publicaciones.bib").read_text(encoding="utf-8")
    try:
        entradas = bib.leer(texto)
    except bib.ErrorBib as ex:
        err.fallo(f"publicaciones.bib: {ex}")
        return []
    pubs, vistas = [], set()
    variantes = perfil.get("variantes_nombre") or [perfil["nombre_bib"]]
    for en in entradas:
        k, crudo = en["clave"], en["campos"]
        if k in vistas:
            err.fallo(f"{k}: clave repetida")
            continue
        vistas.add(k)
        if not re.fullmatch(r"[A-Za-z0-9_-]+", k):
            err.fallo(f"{k}: la clave solo puede tener letras, números, - y _ (es la URL de su página)")
        c = {n: bib.latex_a_texto(v) for n, v in crudo.items()}
        faltan = [n for n in ("title", "author", "year") if not c.get(n)]
        if faltan:
            err.fallo(f"{k}: faltan {', '.join(faltan)}")
            continue
        try:
            anio = int(c["year"][:4])
        except ValueError:
            err.fallo(f"{k}: year no es un año ({c['year']})")
            continue
        tipo = TIPOS.get(en["tipo"], "otro")
        if tipo == "otro" and (c.get("eprint") or "arxiv" in c.get("archiveprefix", "").lower()):
            tipo = "preprint"
        mes = c.get("month", "").lower()[:3]
        mes = MESES.get(mes) or (int(mes) if mes.isdigit() else None)
        dia = int(c["day"]) if c.get("day", "").isdigit() else None
        lugar = c.get("journal") or c.get("booktitle") or c.get("school") or c.get("institution") or \
            c.get("publisher") or ("arXiv" if tipo == "preprint" else c.get("howpublished", ""))
        p = Pub(k, tipo, c["title"], bib.autores(crudo["author"]), anio, mes, dia, lugar, c, crudo,
                destacada=sin_acentos(c.get("destacada", "")) in ("si", "yes", "true", "1"))
        p.es_mio = [es_oscar(ap, nom, variantes) for ap, nom in p.autores]
        if not any(p.es_mio):
            err.aviso(f"{k}: no encuentro a Oscar entre los autores (revisa variantes_nombre en perfil.toml)")
        for campo in ("pdf", "miniatura", "figura"):
            if c.get(campo) and not (datos / "archivos" / c[campo]).is_file():
                err.fallo(f"{k}: no existe archivos/{c[campo]} (campo {campo})")
        if c.get("pdf") and (datos / "archivos" / c["pdf"]).is_file():
            revisar_pdf(datos / "archivos" / c["pdf"], k, err)
        elif not c.get("pdf"):
            err.aviso(f"{k}: sin PDF propio; Google Scholar no podrá enlazar el texto completo desde la web")
        if not c.get("resumen") and not c.get("abstract"):
            err.aviso(f"{k}: sin resumen; Google Scholar pide el resumen completo visible en su página")
        pubs.append(p)
    pubs.sort(key=lambda p: (-p.anio, -(p.mes or 0), -(p.dia or 0), p.titulo))
    return pubs


def revisar_pdf(ruta: Path, clave: str, err: Errores) -> None:
    if ruta.stat().st_size > MAX_PDF:
        err.fallo(f"{clave}: {ruta.name} pesa {ruta.stat().st_size / 2**20:.1f} MB; Google Scholar admite 5 MB")
    try:
        import fitz
    except ImportError:
        err.aviso(f"{clave}: no puedo comprobar si el PDF tiene texto (falta PyMuPDF)")
        return
    try:
        with fitz.open(ruta) as d:
            texto = "".join(p.get_text() for p in d)
            type3 = any(f[2] == "Type3" for p in d for f in p.get_fonts(full=True))
    except Exception as ex:  # PDF dañado o que no es PDF
        err.fallo(f"{clave}: no se puede abrir {ruta.name} como PDF ({type(ex).__name__})")
        return
    if len(texto.strip()) < 200:
        err.fallo(f"{clave}: {ruta.name} no tiene texto buscable (¿es un escaneo?)")
    if type3:
        err.aviso(f"{clave}: {ruta.name} usa fuentes Type 3; Google Scholar recomienda evitarlas")


# ---------------------------------------------------------------- idiomas

IDIOMAS = ("es", "en")
CARPETA_PUBS = {"es": "publicaciones", "en": "publications"}
CARPETA_PROY = {"es": "proyectos", "en": "projects"}
MESES_LARGOS = {
    "es": ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
           "noviembre", "diciembre"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"],
}
T = {
    "es": {
        "secciones": "Secciones", "perfiles": "Perfiles", "ahora": "Ahora", "publicaciones": "Publicaciones",
        "proyectos": "Proyectos", "videos": "Vídeos y charlas", "videos_corto": "Vídeos", "destacadas": "Destacadas",
        "todas": "Todas", "filtrar": "Filtrar publicaciones", "abierto": "Acceso abierto", "contacto": "Contacto",
        "actualizado": "Actualizado", "resumen": "Resumen",
        "resumen_trad": "Resumen (traducción; el original está en inglés)", "citar": "Cómo citarlo",
        "copiar": "Copiar BibTeX", "copiado": "Copiado", "bib_copiado": "BibTeX copiado", "descargar": "Descargar .bib",
        "version": "Versión", "licencia": "Licencia", "volver": "← Todas las publicaciones",
        "volver_proy": "← Todos los proyectos", "ficha": "Ficha", "fig": "Figura principal del trabajo",
        "trayectoria": "Trayectoria", "formacion": "Formación", "equipos": "Equipos universitarios",
        "idiomas": "Idiomas", "actualidad": "actualidad",
        "otro_idioma": "English", "y": "y", "pags": "págs.", "codigo": "Código", "video": "Vídeo", "proyecto": "Proyecto",
        "laminas": "Diapositivas", "poster": "Póster", "enlace": "Enlace",
        "tipo": {"revista": "Revista", "congreso": "Congreso", "preprint": "Preprint", "tesis": "Tesis",
                 "informe": "Informe", "libro": "Libro", "capitulo": "Capítulo", "otro": "Otro"},
        "tipos": {"revista": "Revistas", "congreso": "Congresos", "preprint": "Preprints", "tesis": "Tesis",
                  "informe": "Informes", "libro": "Libros", "capitulo": "Capítulos", "otro": "Otros"},
    },
    "en": {
        "secciones": "Sections", "perfiles": "Profiles", "ahora": "Now", "publicaciones": "Publications",
        "proyectos": "Projects", "videos": "Videos and talks", "videos_corto": "Videos", "destacadas": "Selected",
        "todas": "All", "filtrar": "Filter publications", "abierto": "Open access", "contacto": "Contact",
        "actualizado": "Updated", "resumen": "Abstract",
        "resumen_trad": "Abstract (translation; the original is in Spanish)", "citar": "How to cite",
        "copiar": "Copy BibTeX", "copiado": "Copied", "bib_copiado": "BibTeX copied", "descargar": "Download .bib",
        "version": "Version", "licencia": "License", "volver": "← All publications",
        "volver_proy": "← All projects", "ficha": "At a glance", "fig": "Main figure of the work",
        "trayectoria": "Background", "formacion": "Education", "equipos": "Student teams",
        "idiomas": "Languages", "actualidad": "present",
        "otro_idioma": "Español", "y": "&", "pags": "pp.", "codigo": "Code", "video": "Video", "proyecto": "Project",
        "laminas": "Slides", "poster": "Poster", "enlace": "Link",
        "tipo": {"revista": "Journal", "congreso": "Conference", "preprint": "Preprint", "tesis": "Thesis",
                 "informe": "Report", "libro": "Book", "capitulo": "Chapter", "otro": "Other"},
        "tipos": {"revista": "Journals", "congreso": "Conferences", "preprint": "Preprints", "tesis": "Theses",
                  "informe": "Reports", "libro": "Books", "capitulo": "Chapters", "otro": "Other"},
    },
}


class Sitio:
    """Rutas de cada idioma: el principal en la raíz y el otro en /<idioma>/."""

    def __init__(self, perfil: dict, url_base: str):
        self.principal = perfil.get("idioma_principal", "es")
        self.url_base = url_base

    def prefijo(self, lang: str) -> str:
        return "" if lang == self.principal else f"{lang}/"

    def portada(self, lang: str) -> str:            # ruta desde la raíz del sitio
        return self.prefijo(lang)

    def pub(self, lang: str, clave: str) -> str:
        return f"{self.prefijo(lang)}{CARPETA_PUBS[lang]}/{clave}/"

    def proy(self, lang: str, clave: str) -> str:
        return f"{self.prefijo(lang)}{CARPETA_PROY[lang]}/{clave}/"

    def rel(self, desde: str, hasta: str) -> str:
        """Enlace relativo entre dos rutas de carpeta del sitio (terminan en / o son '')."""
        sube = desde.count("/")
        return "../" * sube + hasta if (sube or hasta) else "./"

    def absoluta(self, ruta: str) -> str:
        return f"{self.url_base}{ruta}" if self.url_base else ""


def tr(d: dict, campo: str, lang: str, err: Errores | None = None, donde: str = "") -> str:
    """Texto en el idioma pedido: el campo base es español; el inglés, campo_en."""
    if lang == "es":
        return d.get(campo, "")
    v = d.get(f"{campo}_en", "")
    if not v and d.get(campo):
        if err is not None:
            err.aviso(f"{donde}: falta {campo}_en (sale en español en la versión inglesa)")
        return d.get(campo, "")
    return v


def idioma_pub(p: Pub, perfil: dict) -> str:
    return (p.c("idioma") or perfil.get("idioma_publicaciones", "en")).lower()


def resumen_en(p: Pub, lang: str, perfil: dict) -> tuple[str, bool]:
    """(texto, es_traducción). El resumen original va en su idioma; resumen_es/resumen_en, traducciones."""
    original = p.c("resumen") or p.c("abstract")
    if lang == idioma_pub(p, perfil):
        return original, False
    trad = p.c(f"resumen_{lang}")
    return (trad, True) if trad else (original, False)


# ---------------------------------------------------------------- piezas comunes

FAVICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
           '<rect width="32" height="32" fill="#fbfaf6"/><rect x="7" y="7" width="18" height="18" fill="#e2231a"/></svg>\n')
VISTA = {}   # la rellena generar(): {"url": ..., "tarjeta": {lang: url absoluta}, "nombre": ...}


def open_graph(lang: str, titulo: str, descripcion: str, url: str) -> str:
    """Vista previa al compartir el enlace (WhatsApp, LinkedIn, correo...)."""
    tarjeta = VISTA.get("tarjeta", {}).get(lang, "")
    m = [f'<meta property="og:type" content="website">', f'<meta property="og:title" content="{e(titulo)}">',
         f'<meta property="og:locale" content="{"es_ES" if lang == "es" else "en_GB"}">']
    if descripcion:
        m.append(f'<meta property="og:description" content="{e(descripcion)}">')
    if url:
        m.append(f'<meta property="og:url" content="{e(url)}">')
    if tarjeta:
        m += [f'<meta property="og:image" content="{e(tarjeta)}">', '<meta property="og:image:width" content="1200">',
              '<meta property="og:image:height" content="630">', '<meta name="twitter:card" content="summary_large_image">']
    return "\n".join(m) + "\n"


def cabeza(lang: str, titulo: str, raiz: str, extra: str = "", descripcion: str = "", url: str = "") -> str:
    desc = f'<meta name="description" content="{e(descripcion)}">\n' if descripcion else ""
    desc += open_graph(lang, titulo, descripcion, url) + f'<link rel="icon" href="{raiz}favicon.svg" type="image/svg+xml">\n'
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" content="#fbfaf6" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#171614" media="(prefers-color-scheme: dark)">
<title>{e(titulo)}</title>
{desc}{extra}<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{FUENTES}">
<link rel="stylesheet" href="{raiz}estilo.css">
</head>
<body>
<div class="marco">
"""


def alternas(sitio: Sitio, rutas: dict[str, str]) -> str:
    """<link rel="alternate" hreflang> entre las versiones de una página (solo con url_base)."""
    if not sitio.url_base:
        return ""
    return "".join(f'<link rel="alternate" hreflang="{l}" href="{e(sitio.absoluta(r))}">\n' for l, r in rutas.items())


def autores_html(p: Pub) -> str:
    out = []
    for (ap, nom), mio in zip(p.autores, p.es_mio):
        t = e(f"{nom} {ap}".strip())
        out.append(f"<b>{t}</b>" if mio else t)
    return ", ".join(out)


def lugar_texto(p: Pub, lang: str) -> str:
    partes = [p.lugar] if p.lugar else []
    if p.c("volume"):
        partes.append(f"vol. {p.c('volume')}" + (f"({p.c('number')})" if p.c("number") else ""))
    if p.c("pages"):
        partes.append(f"{T[lang]['pags']} {p.c('pages')}")
    partes.append(str(p.anio))
    return ", ".join(partes)


def etiquetas(p: Pub, lang: str) -> str:
    t = f'<span class="etq">{T[lang]["tipo"][p.tipo]}</span>'
    estado = tr(p.campos, "estado", lang)
    if estado:  # p. ej. «Aceptado · actas pendientes»
        t += f'<span class="etq estado">{e(estado)}</span>'
    if p.c("pdf"):
        t += f'<span class="etq ab">{T[lang]["abierto"]}</span>'
    return t


def enlaces(p: Pub, lang: str, pdf_url: str, raiz: str = "./") -> list[tuple[str, str, str]]:
    """(clase, texto, url) en el orden de lectura: primero el PDF."""
    out = []
    if p.c("pdf"):
        out.append(("pdf", "PDF", pdf_url))
    if p.c("doi"):
        out.append(("", "DOI", f"https://doi.org/{p.c('doi')}"))
    if p.c("eprint") and (p.tipo == "preprint" or "arxiv" in p.c("archiveprefix").lower()):
        out.append(("", "arXiv", f"https://arxiv.org/abs/{p.c('eprint')}"))
    for campo, clave in (("repositorio", None), ("codigo", "codigo"), ("video", "video"), ("proyecto", "proyecto"),
                         ("laminas", "laminas"), ("poster", "poster")):
        if p.c(campo):
            out.append(("", "RUA" if clave is None else T[lang][clave], relativa(p.c(campo), raiz)))
    if not p.c("doi") and p.c("url"):
        out.append(("", T[lang]["enlace"], p.c("url")))
    return out


def bibtex(p: Pub) -> str:
    tipo = {"preprint": "misc"}.get(p.tipo, None)
    tipo = tipo or next((t for t, v in TIPOS.items() if v == p.tipo), "misc")
    lineas = [f"@{tipo}{{{p.clave},"]
    ancho = max(len(k) for k in CAMPOS_BIBTEX if p.crudo.get(k))
    for k in CAMPOS_BIBTEX:
        if p.crudo.get(k):
            lineas.append(f"  {k.ljust(ancho)} = {{{p.crudo[k]}}},")
    lineas[-1] = lineas[-1].rstrip(",")
    return "\n".join(lineas) + "\n}"


def cita_apa(p: Pub, lang: str) -> str:
    nombres = []
    for ap, nom in p.autores:
        ini = " ".join(f"{x[0]}." for x in re.split(r"[\s-]+", nom) if x) if nom else ""
        nombres.append(f"{ap}, {ini}".strip(", "))
    a = nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + f" {T[lang]['y']} " + nombres[-1]
    s = f"{e(a)} ({p.anio}). {e(p.titulo)}."
    if p.lugar:
        s += f" <i>{e(p.lugar)}</i>"
        if p.c("volume"):
            s += f", {e(p.c('volume'))}" + (f"({e(p.c('number'))})" if p.c("number") else "")
        if p.c("pages"):
            s += f", {e(p.c('pages'))}"
        s += "."
    if p.c("doi"):
        s += f" https://doi.org/{e(p.c('doi'))}"
    return s


def pie(perfil: dict, lang: str, err: Errores) -> str:
    t = T[lang]
    correo = (f'<span><b>{t["contacto"]}</b> · <span class="correo">{e(perfil["correo"])}</span></span>'
              if perfil.get("correo") else "")
    return (f'<footer>{correo}<span>{e(tr(perfil, "pie", lang, err, "perfil.toml"))}</span>'
            f'<span>{t["actualizado"]}: {fecha_larga(date.today(), lang)}</span></footer>\n')


def fecha_larga(d: date, lang: str = "es") -> str:
    m = MESES_LARGOS[lang][d.month - 1]
    return f"{m} de {d.year}" if lang == "es" else f"{m} {d.year}"


def cambio_idioma(lang: str, href: str) -> str:
    otro = "en" if lang == "es" else "es"
    return f'<a class="idioma" href="{e(href)}" hreflang="{otro}" lang="{otro}">{T[lang]["otro_idioma"]}</a>'


# ---------------------------------------------------------------- portada

def portada(perfil: dict, pubs: list[Pub], lang: str, sitio: Sitio, err: Errores) -> str:
    t = T[lang]
    aqui = sitio.portada(lang)
    raiz = sitio.rel(aqui, "")
    secciones = []   # en el orden en que se leen: proyectos, publicaciones, vídeos y trayectoria
    if perfil.get("proyectos"):
        secciones.append(("proyectos", t["proyectos"], t["proyectos"]))
    if pubs:
        secciones.append(("publicaciones", t["publicaciones"], t["publicaciones"]))
    if perfil.get("videos"):   # el título se puede cambiar: titulo_videos / titulo_videos_en (p. ej. «Charlas»)
        tv = tr(perfil, "titulo_videos", lang)
        secciones.append(("videos", tv or t["videos"], tv or t["videos_corto"]))
    if hay_trayectoria(perfil):
        secciones.append(("trayectoria", t["trayectoria"], t["trayectoria"]))
    nav = "".join(f'<a href="#{i}">{corto}</a>' for i, _, corto in secciones)
    if tr(perfil, "cv", lang):
        nav += f'<a href="{raiz}{e(tr(perfil, "cv", lang))}">CV</a>'
    otro = "en" if lang == "es" else "es"
    nav += cambio_idioma(lang, sitio.rel(aqui, sitio.portada(otro)))
    extra = alternas(sitio, {l: sitio.portada(l) for l in IDIOMAS})
    s = [cabeza(lang, tr(perfil, "titulo_web", lang) or perfil["nombre"], raiz, extra,
                tr(perfil, "descripcion", lang, err, "perfil.toml"), sitio.absoluta(aqui))]
    s.append(f'<header>\n  <a class="nombre" href="./">{e(perfil["nombre"])}<i class="q"></i></a>\n'
             f'  <nav aria-label="{t["secciones"]}">{nav}</nav>\n</header>\n<main>\n<div class="intro">\n'
             f'  <p>{cursivas(tr(perfil, "presentacion", lang, err, "perfil.toml"))}</p>\n'
             f'  <div class="perfiles" aria-label="{t["perfiles"]}">\n')
    for pr in perfil.get("perfiles", []):
        det = tr(pr, "detalle", lang)
        det = f"<span>{e(det)}</span>" if det else '<span aria-hidden="true">↗</span>'
        s.append(f'    <a href="{e(tr(pr, "url", lang))}"><b>{e(tr(pr, "nombre", lang))}</b>{det}</a>\n')
    s.append("  </div>\n")
    if perfil.get("ahora"):
        s.append(f'  <div class="ahora"><b>{t["ahora"]}</b><span>{cursivas(tr(perfil, "ahora", lang, err, "perfil.toml"))}</span></div>\n')
    s.append("</div>\n")
    for n, (clave_sec, titulo_sec, _) in enumerate(secciones, 1):
        if clave_sec == "publicaciones":
            s.append(seccion_pubs(pubs, perfil, lang, sitio, err, n))
            continue
        if clave_sec == "trayectoria":
            s.append(seccion_trayectoria(perfil, lang, err, n))
            continue
        s.append(f'<section id="{clave_sec}">\n  <div class="cab-sec"><h2><span class="n">{n:02d}</span>{titulo_sec}</h2></div>\n'
                 f'  <div class="filas{" uno" if len(perfil[clave_sec]) == 1 else ""}">\n')   # una sola: a lo ancho
        for i, it in enumerate(perfil[clave_sec]):
            donde = f"perfil.toml {clave_sec}[{i}]"
            titulo = e(tr(it, "titulo", lang, err, donde))
            img = f'<img src="{raiz}img/{e(Path(it["imagen"]).name)}" alt="" loading="lazy">' if it.get("imagen") else ""
            if clave_sec == "proyectos" and it.get("clave"):   # tiene página propia
                ir = e(sitio.rel(aqui, sitio.proy(lang, it["clave"])))
                img = f'<a class="mini" href="{ir}" tabindex="-1" aria-hidden="true">{img}</a>' if img else ""
                titulo = f'<a href="{ir}">{titulo}</a>'
            elif img:
                img = f'<div class="mini">{img}</div>'
            enl = "".join(f'<a href="{e(relativa(tr(x, "url", lang), raiz))}">{e(tr(x, "texto", lang, err, donde))}</a>'
                          for x in it.get("enlaces", []))
            enl = f'<div class="enlaces">{enl}</div>' if enl else ""
            s.append(f'    <div class="fila">{img}<h4>{titulo}</h4>'
                     f'<p>{cursivas(tr(it, "frase", lang, err, donde))}</p>{enl}</div>\n')
        s.append("  </div>\n</section>\n")
    s.append("</main>\n" + pie(perfil, lang, err) + "</div>\n" + script_portada(lang) + "</body>\n</html>\n")
    return "".join(s)


def relativa(url: str, raiz: str) -> str:
    """Las direcciones del propio sitio (material/..., cv.pdf) se escriben desde la raíz; aquí se ajustan."""
    if not url or url.startswith(("http:", "https:", "mailto:", "#", "/")):
        return url
    return raiz + url if raiz != "./" else url


def hay_trayectoria(perfil: dict) -> bool:
    return any(perfil.get(k) for k in ("formacion", "equipos", "idiomas"))


def fechas(it: dict, lang: str) -> str:
    ini, fin = str(it.get("inicio", "")), str(it.get("fin", ""))
    if not ini:
        return fin
    return f"{ini} – {fin or T[lang]['actualidad']}" if fin != ini else ini


def seccion_trayectoria(perfil: dict, lang: str, err: Errores, n: int) -> str:
    t = T[lang]
    s = [f'<section id="trayectoria">\n  <div class="cab-sec"><h2><span class="n">{n:02d}</span>{t["trayectoria"]}</h2></div>\n']
    if perfil.get("formacion"):
        s.append(f'  <div class="tray"><h3>{t["formacion"]}</h3><div>\n')
        for i, it in enumerate(perfil["formacion"]):
            donde = f"perfil.toml formacion[{i}]"
            det = tr(it, "detalle", lang, err, donde)
            det = f'<p>{cursivas(det)}</p>' if det else ""
            s.append(f'    <div class="item"><span class="fechas">{e(fechas(it, lang))}</span><div>'
                     f'<h4>{e(tr(it, "titulo", lang, err, donde))}</h4>'
                     f'<p class="centro">{e(tr(it, "centro", lang, err, donde))}</p>{det}</div></div>\n')
        s.append("  </div></div>\n")
    if perfil.get("equipos"):
        s.append(f'  <div class="tray"><h3>{t["equipos"]}</h3><div>\n')
        for i, it in enumerate(perfil["equipos"]):
            donde = f"perfil.toml equipos[{i}]"
            titulo = e(it["titulo"])
            if it.get("url"):
                titulo = f'<a href="{e(it["url"])}">{titulo}</a>'
            s.append(f'    <div class="item"><span class="fechas">{e(fechas(it, lang))}</span><div>'
                     f'<h4>{titulo}</h4><p class="centro">{e(tr(it, "rol", lang, err, donde))}</p>'
                     f'<p>{cursivas(tr(it, "frase", lang, err, donde))}</p></div></div>\n')
        s.append("  </div></div>\n")
    if perfil.get("idiomas"):
        filas = "".join(f'<li><b>{e(tr(it, "nombre", lang, err, "perfil.toml idiomas"))}</b> '
                        f'{e(tr(it, "nivel", lang, err, "perfil.toml idiomas"))}</li>' for it in perfil["idiomas"])
        s.append(f'  <div class="tray"><h3>{t["idiomas"]}</h3><ul class="idiomas">{filas}</ul></div>\n')
    s.append("</section>\n")
    return "".join(s)


def seccion_pubs(pubs: list[Pub], perfil: dict, lang: str, sitio: Sitio, err: Errores, n: int = 1) -> str:
    t = T[lang]
    aqui = sitio.portada(lang)
    hay_dest = any(p.destacada for p in pubs)
    tipos = [k for k in t["tipo"] if any(p.tipo == k for p in pubs)]
    botones = [("destacadas", t["destacadas"], None)] if hay_dest else []
    botones.append(("todas", t["todas"], len(pubs)))
    if len(tipos) > 1:
        botones += [(k, t["tipos"][k], sum(p.tipo == k for p in pubs)) for k in tipos]
    inicial = "destacadas" if hay_dest else "todas"
    bt = "".join(f'<button type="button" data-f="{f}" aria-pressed="{str(f == inicial).lower()}">{x}'
                 + (f"<sup>{c}</sup>" if c is not None else "") + "</button>" for f, x, c in botones)
    s = [f'<section id="publicaciones">\n  <div class="cab-sec">\n    <h2><span class="n">{n:02d}</span>{t["publicaciones"]}</h2>\n'
         f'    <div class="filtros" role="group" aria-label="{t["filtrar"]}">{bt}</div>\n  </div>\n']
    for anio in sorted({p.anio for p in pubs}, reverse=True):
        s.append(f'  <div class="anio"><h3>{anio}</h3><div>\n')
        for p in (q for q in pubs if q.anio == anio):
            pag = sitio.rel(aqui, sitio.pub(lang, p.clave))
            pdf = sitio.rel(aqui, sitio.pub(idioma_pub(p, perfil), p.clave)) + f"{p.clave}.pdf"
            mini = (f'<a class="mini" href="{pag}" tabindex="-1" aria-hidden="true"><img src="{pag}miniatura{Path(p.c("miniatura")).suffix}" alt="" loading="lazy"></a>'
                    if p.c("miniatura") else "")
            cls = "pub" + (" destacada" if p.destacada else "") + ("" if mini else " sin-mini")
            enl = "".join(f'<a{" class=" + chr(34) + c + chr(34) if c else ""} href="{e(u)}">{x}</a>'
                          for c, x, u in enlaces(p, lang, pdf, sitio.rel(aqui, "")))
            enl += '<button type="button" class="vbib" aria-expanded="false">BibTeX</button>'
            llano = tr(p.campos, "llano", lang, err, p.clave)
            llano = f'<p class="llano">{e(llano)}</p>' if llano else ""
            s.append(f'    <article class="{cls}" data-tipo="{p.tipo}" data-dest="{int(p.destacada)}">{mini}<div>'
                     f'<h4><a href="{pag}">{e(p.titulo)}</a></h4><p class="autores">{autores_html(p)}</p>'
                     f'<p class="lugar">{e(lugar_texto(p, lang))}{etiquetas(p, lang)}</p>{llano}'
                     f'<div class="enlaces">{enl}</div><pre class="bib" hidden>{e(bibtex(p))}</pre></div></article>\n')
        s.append("  </div></div>\n")
    s.append("</section>\n")
    return "".join(s)


def script_portada(lang: str) -> str:
    return """<script>
(function(){
  var botones=[].slice.call(document.querySelectorAll('.filtros button'));
  function aplicar(f){
    botones.forEach(function(b){b.setAttribute('aria-pressed',String(b.dataset.f===f));});
    document.querySelectorAll('.pub').forEach(function(p){
      p.hidden=!(f==='todas'||(f==='destacadas'?p.dataset.dest==='1':p.dataset.tipo===f));
    });
    document.querySelectorAll('.anio').forEach(function(a){a.hidden=!a.querySelector('.pub:not([hidden])');});
  }
  botones.forEach(function(b){b.addEventListener('click',function(){aplicar(b.dataset.f);});});
  var ini=botones.filter(function(b){return b.getAttribute('aria-pressed')==='true';})[0];
  if(ini)aplicar(ini.dataset.f);
  document.querySelectorAll('.vbib').forEach(function(b){
    b.addEventListener('click',function(){
      var pre=b.closest('.pub').querySelector('.bib'),abrir=pre.hidden;
      pre.hidden=!abrir;b.setAttribute('aria-expanded',String(abrir));
      if(abrir&&navigator.clipboard){navigator.clipboard.writeText(pre.textContent).then(function(){b.textContent='""" + T[lang]["bib_copiado"] + """';setTimeout(function(){b.textContent='BibTeX';},1600);}).catch(function(){});}
    });
  });
})();
</script>
"""


# ---------------------------------------------------------------- página de un trabajo

def pagina(p: Pub, perfil: dict, lang: str, sitio: Sitio, err: Errores) -> str:
    t = T[lang]
    aqui = sitio.pub(lang, p.clave)
    raiz = sitio.rel(aqui, "")
    original = idioma_pub(p, perfil)
    es_cita = lang == original           # solo esta versión lleva las etiquetas de Google Scholar y el PDF
    pdf_rel = sitio.rel(aqui, sitio.pub(original, p.clave)) + f"{p.clave}.pdf" if not es_cita else f"{p.clave}.pdf"
    fecha = "/".join(str(x) for x in (p.anio, p.mes, p.dia) if x)
    meta = []
    if es_cita:
        meta.append(f'<meta name="citation_title" content="{e(p.titulo)}">')
        meta += [f'<meta name="citation_author" content="{e(f"{ap}, {nom}".strip(", "))}">' for ap, nom in p.autores]
        meta.append(f'<meta name="citation_publication_date" content="{fecha}">')
        if p.tipo == "revista" and p.lugar:
            meta.append(f'<meta name="citation_journal_title" content="{e(p.lugar)}">')
        elif p.tipo == "congreso" and p.lugar:
            meta.append(f'<meta name="citation_conference_title" content="{e(p.lugar)}">')
        elif p.tipo == "tesis" and p.lugar:
            meta.append(f'<meta name="citation_dissertation_institution" content="{e(p.lugar)}">')
        for campo, nombre in (("volume", "citation_volume"), ("number", "citation_issue"), ("doi", "citation_doi"),
                              ("publisher", "citation_publisher")):
            if p.c(campo):
                meta.append(f'<meta name="{nombre}" content="{e(p.c(campo))}">')
        if "-" in p.c("pages") or "–" in p.c("pages"):
            a, b = re.split(r"\s*[-–]+\s*", p.c("pages"), maxsplit=1)
            meta += [f'<meta name="citation_firstpage" content="{e(a)}">', f'<meta name="citation_lastpage" content="{e(b)}">']
        if p.c("pdf"):
            meta.append(f'<meta name="citation_pdf_url" content="{e(sitio.absoluta(aqui))}{p.clave}.pdf">')
        ld = {"@context": "https://schema.org", "@type": "ScholarlyArticle", "headline": p.titulo, "inLanguage": original,
              "author": [{"@type": "Person", "name": f"{nom} {ap}".strip()} for ap, nom in p.autores],
              "datePublished": "-".join(f"{x:02d}" if i else str(x) for i, x in enumerate((p.anio, p.mes, p.dia)) if x)}
        if p.lugar:
            ld["isPartOf"] = {"@type": "Periodical" if p.tipo == "revista" else "Event", "name": p.lugar}
        if p.c("doi"):
            ld["sameAs"] = f"https://doi.org/{p.c('doi')}"
        if p.c("resumen") or p.c("abstract"):
            ld["abstract"] = p.c("resumen") or p.c("abstract")
        meta.append('<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False).replace("</", "<\\/") + "</script>")
    if sitio.url_base:
        meta.append(f'<link rel="canonical" href="{e(sitio.absoluta(aqui))}">')
    extra = "\n".join(meta) + "\n" + alternas(sitio, {l: sitio.pub(l, p.clave) for l in IDIOMAS})

    resumen, es_trad = resumen_en(p, lang, perfil)
    llano = tr(p.campos, "llano", lang)
    s = [cabeza(lang, f"{p.titulo} · {perfil['nombre']}", raiz, extra, llano or resumen[:200], sitio.absoluta(aqui))]
    otro = "en" if lang == "es" else "es"
    s.append(f'<header>\n  <a class="nombre" href="{sitio.rel(aqui, sitio.portada(lang))}">{e(perfil["nombre"])}<i class="q"></i></a>\n'
             f'  <nav><a class="volver" href="{sitio.rel(aqui, sitio.portada(lang))}#publicaciones">{t["volver"]}</a>'
             f'{cambio_idioma(lang, sitio.rel(aqui, sitio.pub(otro, p.clave)))}</nav>\n</header>\n')
    estado = tr(p.campos, "estado", lang, err, p.clave)
    tipo = e(t["tipo"][p.tipo] + (f" · {estado.lower()}" if estado else "") + (f" · {t['abierto'].lower()}" if p.c("pdf") else ""))
    bot = "".join(f'<a{" class=" + chr(34) + c + chr(34) if c else ""} href="{e(u)}">{x}</a>'
                  for c, x, u in enlaces(p, lang, pdf_rel, raiz))
    h1 = ' class="largo"' if len(p.titulo) > 90 else ""
    s.append(f'<main class="art">\n  <div class="cabeza">\n    <div class="tipo">{tipo}</div>\n    <h1{h1}>{e(p.titulo)}</h1>\n'
             f'    <p class="autores">{autores_html(p)}</p>\n    <p class="lugar">{e(lugar_texto(p, lang))}</p>\n'
             f'    <div class="botones">{bot}</div>\n  </div>\n  <div class="cuerpo">\n')
    if resumen:
        titulo_res = t["resumen_trad"] if es_trad else t["resumen"]
        if es_trad and original == "en" and lang == "es":
            titulo_res = T["es"]["resumen_trad"]
        elif es_trad and original == "es" and lang == "en":
            titulo_res = T["en"]["resumen_trad"]
        s.append(f'    <h2>{titulo_res}</h2>\n    <p class="abstract">{e(resumen)}</p>\n')
    fig = p.c("figura") or p.c("miniatura")
    if fig:
        nombre_fig = ("figura" if p.c("figura") else "miniatura") + Path(fig).suffix
        pie_fig = tr(p.campos, "pie", lang, err, p.clave)
        cap = f"<figcaption>{e(pie_fig)}</figcaption>" if pie_fig else ""
        s.append(f'    <figure><img src="{nombre_fig}" alt="{e(pie_fig or t["fig"])}">{cap}</figure>\n')
    datos = [(t[k], tr(p.campos, k, lang, err, p.clave)) for k in ("version", "licencia") if p.c(k)]
    datos_html = "".join(f'<div class="dato"><b>{e(a)}</b>{e(b)}</div>' for a, b in datos)
    s.append(f'  </div>\n  <aside>\n    <h2>{t["citar"]}</h2>\n    <p class="cita">{cita_apa(p, lang)}</p>\n'
             f'    <pre id="bib">{e(bibtex(p))}</pre>\n'
             f'    <div class="botones" style="margin-top:12px"><button type="button" id="copiar">{t["copiar"]}</button>'
             f'<a href="{p.clave}.bib">{t["descargar"]}</a></div>\n'
             + (f'    <div style="margin-top:26px">{datos_html}</div>\n' if datos_html else "") + "  </aside>\n</main>\n")
    s.append(pie(perfil, lang, err) + "</div>\n" + script_articulo(lang) + "</body>\n</html>\n")
    return "".join(s)


# ---------------------------------------------------------------- página de un proyecto

def figuras_de(it: dict) -> list[dict]:
    """Todas las figuras de un proyecto, en el orden en que salen: las suyas y las de sus secciones."""
    return list(it.get("figuras", [])) + [f for sec in it.get("secciones", [])
                                          for f in sec.get("figuras", []) + ([sec["franja"]] if sec.get("franja") else [])]


# Cómo se reparte una sección (clave «disposicion»); sin ella, texto, gráficas, fichas y figuras van seguidos:
# - figuras: el texto a la izquierda y las figuras a la derecha, la primera grande
# - lista: las figuras a la izquierda y las fichas a la derecha, en una lista
# - filas: el texto a la izquierda y las fichas a la derecha, una por fila
# - destacada: la primera ficha, muy grande, y las demás a su lado de dos en dos
# - grafica: la gráfica a la izquierda y el texto a la derecha
DISPOSICIONES = ("figuras", "lista", "filas", "destacada", "grafica")


_SILABAS: dict = {}


def partir(h: str, lang: str) -> str:
    """Guiones blandos en las palabras largas de un HTML ya escapado (fuera de etiquetas y entidades), para que el
    texto justificado no abra huecos aunque el navegador no sepa cortar en ese idioma."""
    if pyphen is None:
        return h
    d = _SILABAS.setdefault(lang, pyphen.Pyphen(lang=lang, left=2, right=3))
    return "".join(t if t.startswith(("<", "&")) else
                   re.sub(r"[^\W\d_]{7,}", lambda m: d.inserted(m.group(), hyphen="\u00ad"), t)
                   for t in re.split(r"(<[^>]+>|&[#\w]+;)", h))


def fino(h: str) -> str:
    """Espacio irrompible entre un número y su unidad, y sin corte dentro de un intervalo como 6,5–9,5."""
    h = re.sub(r"(\d) (?=(?:%|°|(?:km|mm|cm|m|ms|s|GB|MB|min|fps|px)(?!\w)))", "\\1\u00a0", h)
    return re.sub(r"(\d)–(\d)", "\\1–\u2060\\2", h)


def tabla_html(tb: dict, lang: str, err: Errores, donde: str) -> str:
    """Tabla de datos: la primera columna nombra la fila; las celdas admiten *cursiva*."""
    cab = "".join(f'<th scope="col">{cursivas(c)}</th>' for c in tr(tb, "cabecera", lang, err, donde))
    filas = "".join('<tr>' + "".join(f'<th scope="row">{cursivas(c)}</th>' if i == 0 else f"<td>{cursivas(c)}</td>"
                                     for i, c in enumerate(fila)) + "</tr>"
                    for fila in tr(tb, "filas", lang, err, donde))
    return f'<div class="tabla"><table><thead><tr>{cab}</tr></thead><tbody>{filas}</tbody></table></div>'


def pagina_proyecto(it: dict, perfil: dict, lang: str, sitio: Sitio, err: Errores) -> str:
    """Página propia de un proyecto de perfil.toml que lleva «clave»: título y ficha, figura principal,
    cifras, texto, galería y secciones numeradas con texto, tabla y figuras."""
    t = T[lang]
    clave = it["clave"]
    donde = f"perfil.toml proyecto {clave}"
    aqui = sitio.proy(lang, clave)
    raiz = sitio.rel(aqui, "")
    otro = "en" if lang == "es" else "es"
    titulo = tr(it, "titulo", lang, err, donde)
    frase = tr(it, "frase", lang, err, donde)
    extra = f'<link rel="canonical" href="{e(sitio.absoluta(aqui))}">\n' if sitio.url_base else ""
    extra += alternas(sitio, {l: sitio.proy(l, clave) for l in IDIOMAS})
    s = [cabeza(lang, f"{titulo} · {perfil['nombre']}", raiz, extra, frase.replace("*", ""), sitio.absoluta(aqui))]
    s.append(f'<header>\n  <a class="nombre" href="{sitio.rel(aqui, sitio.portada(lang))}">{e(perfil["nombre"])}<i class="q"></i></a>\n'
             f'  <nav><a class="volver" href="{sitio.rel(aqui, sitio.portada(lang))}#proyectos">{t["volver_proy"]}</a>'
             f'{cambio_idioma(lang, sitio.rel(aqui, sitio.proy(otro, clave)))}</nav>\n</header>\n')
    tipo = tr(it, "tipo", lang, err, donde) or t["proyecto"]
    bot = "".join(f'<a{chr(32) + "class=" + chr(34) + "pdf" + chr(34) if i == 0 else ""} '
                  f'href="{e(relativa(tr(x, "url", lang), raiz))}">{e(tr(x, "texto", lang, err, donde))}</a>'
                  for i, x in enumerate(it.get("enlaces", [])))
    bot = f'      <div class="botones">{bot}</div>\n' if bot else ""
    datos_html = "".join(f'<div class="dato"><b>{e(tr(d, "nombre", lang, err, donde))}</b>{e(tr(d, "valor", lang))}</div>'
                         for d in it.get("datos", []))
    ficha = f'    <div class="ficha" aria-label="{t["ficha"]}">{datos_html}</div>\n' if datos_html else ""
    s.append(f'<main class="art proy">\n  <div class="cabeza{"" if ficha else " sola"}">\n    <div>\n      <div class="tipo">{e(tipo)}</div>\n'
             f'      <h1>{e(titulo)}</h1>\n      <p class="entradilla">{cursivas(frase)}</p>\n{bot}    </div>\n{ficha}  </div>\n')

    cuenta = [0]   # la numeración de las figuras recorre toda la página, fotos y gráficas

    def fig_n() -> int:
        cuenta[0] += 1
        return cuenta[0]

    def figura(f: dict, clase: str = "") -> str:
        n = fig_n()
        pie_fig = tr(f, "pie", lang, err, f"{donde}, figura {n}")
        cap = f"<figcaption><b>Fig. {n}</b>{cursivas(pie_fig)}</figcaption>" if pie_fig else ""
        perezosa = ' loading="lazy"' if n > 1 else ""
        cl = f' class="{clase}"' if clase else ""
        datos_f = "".join(f'<div class="dato"><b>{e(tr(d, "nombre", lang, err, donde))}</b>{fino(cursivas(tr(d, "valor", lang)))}</div>'
                          for d in f.get("datos", []))
        datos_f = f'<div class="datos-fig">{datos_f}</div>' if datos_f else ""
        estilo = "".join(f"{k}:{f[c]};" for k, c in (("--prop", "proporcion"), ("--foco", "foco")) if f.get(c))
        estilo = f' style="{e(estilo)}"' if estilo else ""
        img = (f'<img src="{raiz}img/{e(Path(f["imagen"]).name)}" alt="{e(pie_fig.replace("*", ""))}"{estilo}{perezosa}>')
        if f.get("marcas"):     # números de las fichas, puestos sobre lo que describen (x, y en % de la imagen)
            img = '<div class="marcada">' + img + "".join(
                f'<span class="marca" aria-hidden="true" style="left:{m["x"]}%;top:{m["y"]}%">{e(m["n"])}</span>' for m in f["marcas"]) + "</div>"
        return f'  <figure{cl}>{img}{cap}{datos_f}</figure>\n'

    def galeria(figs: list[dict]) -> str:
        if not figs:
            return ""
        return f'  <div class="galeria g{min(len(figs), 3) if len(figs) != 4 else 2}">\n' + "".join(figura(f) for f in figs) + "  </div>\n"

    def parrafos(texto: str) -> str:
        return "".join(f'<p>{partir(fino(cursivas(" ".join(p.split()))), lang)}</p>'
                       for p in re.split(r"\n\s*\n", texto.strip()) if p.strip())

    def grafica(g: dict, aqui_g: str, ancho: int) -> str:
        n = fig_n()
        datos_g = dict(g, _ancho=ancho)
        for campo in ("titulo", "unidad", "categorias", "categorias2", "subtitulos"):
            if g.get(campo):
                datos_g[campo] = tr(g, campo, lang, err, aqui_g)
        datos_g["series"] = [dict(x, nombre=tr(x, "nombre", lang, err, aqui_g)) for x in g["series"]]
        nota = tr(g, "nota", lang, err, aqui_g) if g.get("nota") else ""
        pie_g = tr(g, "pie", lang, err, aqui_g) if g.get("pie") else ""
        return (f'<figure class="graf"><div class="graf-cab"><span><b>Fig. {n}</b>{cursivas(datos_g.get("titulo", ""))}</span>'
                + (f'<span class="nota">{cursivas(nota)}</span>' if nota else "") + '</div>'
                f'<div class="graf-svg">{graficas.dibujar(datos_g, lang)}</div>'
                + (f"<figcaption>{fino(cursivas(pie_g))}</figcaption>" if pie_g else "") + "</figure>")

    def fichas(sec: dict, n_sec: int, aqui_sec: str) -> str:
        items = []
        for k, f in enumerate(sec.get("fichas", []), start=1):
            valor = tr(f, "valor", lang) if f.get("valor") else ""
            prov = " prov" if f.get("provisional") else ""
            items.append(f'<div class="fi{prov}"><span class="fi-n">{n_sec}.{k}</span>'
                         + (f'<b class="fi-v">{fino(cursivas(valor))}</b>' if valor else "")
                         + f'<h3>{cursivas(tr(f, "titulo", lang, err, aqui_sec))}</h3>'
                         f'<p>{fino(cursivas(tr(f, "texto", lang, err, aqui_sec)))}</p></div>')
        if not items:
            return ""
        disp = sec.get("disposicion")
        clase = disp if disp in ("lista", "filas", "destacada") else f"c{sec.get('columnas_fichas', 3)}"
        return f'  <div class="fichas {clase}">{"".join(items)}</div>\n'

    figuras = it.get("figuras", [])
    if figuras:
        s.append(figura(figuras[0], "principal"))
    cifras = "".join(f'<div class="cifra"><b>{e(tr(c, "valor", lang))}</b><span>{cursivas(tr(c, "texto", lang, err, donde))}</span></div>'
                     for c in it.get("cifras", []))
    if cifras:
        s.append(f'  <div class="cifras{" una" if it.get("cifra_grande") else ""}">{cifras}</div>\n')
    texto = tr(it, "texto", lang, err, donde) if it.get("texto") else ""
    if texto:
        s.append(f'  <div class="texto">{parrafos(texto)}</div>\n')
    s.append(galeria(figuras[1:]))
    for n, sec in enumerate(it.get("secciones", []), start=1):
        aqui_sec = f"{donde}, sección {n}"
        titulo_sec = tr(sec, "titulo", lang, err, aqui_sec)
        titular = tr(sec, "titular", lang, err, aqui_sec) if sec.get("titular") else titulo_sec
        entr = tr(sec, "entradilla", lang, err, aqui_sec) if sec.get("entradilla") else ""
        entr = f'<p class="entr">{fino(cursivas(entr))}</p>' if entr else ""
        txt = tr(sec, "texto", lang, err, aqui_sec) if sec.get("texto") else ""
        gs = sec.get("graficas", [])
        ancho = 600 if len(gs) == 1 and txt else 520 if len(gs) > 1 else 760   # px que ocupa en la página a 1440 px
        graf = [grafica(g, f"{aqui_sec}, gráfica {k}", ancho) for k, g in enumerate(gs, start=1)]
        largo = len(txt) > 900
        txt_html = f'<div class="texto{" dos" if largo and len(graf) != 1 else ""}">{parrafos(txt)}</div>' if txt else ""
        disp = sec.get("disposicion", "")
        fichas_html, figs = fichas(sec, n, aqui_sec), sec.get("figuras", [])
        if disp in ("figuras", "lista", "filas"):
            txt_html = txt_html.replace('"texto dos"', '"texto"')
        if disp == "figuras":
            cuerpo = (f'  <div class="bloque lado">{txt_html}<div class="figs">' + figura(figs[0], "grande")
                      + "".join(figura(f) for f in figs[1:]) + "</div></div>\n")
            figs = []
        elif disp == "lista":
            cuerpo = (f'  <div class="bloque">{txt_html}</div>\n' if txt_html else "") + \
                     f'  <div class="bloque mitad"><div>{"".join(figura(f) for f in figs)}</div>{fichas_html}</div>\n'
            figs, fichas_html = [], ""
        elif disp == "filas":
            cuerpo, fichas_html = f'  <div class="bloque lado">{txt_html}{fichas_html}</div>\n', ""
        elif len(graf) == 1 and txt_html:     # el texto a la izquierda y su gráfica a la derecha, o al revés
            cuerpo = f'  <div class="bloque lado{" inversa" if disp == "grafica" else ""}">{txt_html}{graf[0]}</div>\n'
        else:
            cuerpo = (f'  <div class="bloque">{txt_html}</div>\n' if txt_html else "") + \
                     (f'  <div class="graficas g{len(graf)}">{"".join(graf)}</div>\n' if graf else "")
        tabla = f'  <div class="bloque">{tabla_html(sec["tabla"], lang, err, aqui_sec)}</div>\n' if sec.get("tabla") else ""
        resto = galeria(figs)     # antes que la franja: las figuras se numeran en el orden en que se dibujan
        franja = figura(sec["franja"], "franja") if sec.get("franja") else ""
        s.append(f'<section id="s{n}"{" class=" + chr(34) + "zona" + chr(34) if sec.get("fondo") else ""}>\n  <div class="cab-proy"><span class="n">{n:02d}</span><h2>{e(titular)}</h2>{entr}</div>\n'
                 f'{cuerpo}{fichas_html}{tabla}{resto}</section>\n{franja}')
    s.append("</main>\n" + pie(perfil, lang, err) + "</div>\n</body>\n</html>\n")
    return "".join(s)


def imagenes_de(it: dict) -> list[str]:
    """La imagen de la tarjeta y, en un proyecto con página, las de sus figuras."""
    return ([it["imagen"]] if it.get("imagen") else []) + [f["imagen"] for f in figuras_de(it) if f.get("imagen")]


def script_articulo(lang: str) -> str:
    return """<script>
document.getElementById('copiar').addEventListener('click',function(){
  var b=this,pre=document.getElementById('bib');
  function sel(){var r=document.createRange();r.selectNodeContents(pre);var s=getSelection();s.removeAllRanges();s.addRange(r);}
  if(!navigator.clipboard){sel();return;}
  navigator.clipboard.writeText(pre.textContent).then(function(){b.textContent='""" + T[lang]["copiado"] + """';setTimeout(function(){b.textContent='""" + T[lang]["copiar"] + """';},1600);}).catch(sel);
});
</script>
"""


# ---------------------------------------------------------------- montaje

def generar(datos: Path, salida: Path, local: bool = False) -> Errores:
    err = Errores()
    perfil = tomllib.loads((datos / "perfil.toml").read_text(encoding="utf-8"))
    for k in ("nombre", "presentacion"):
        if not perfil.get(k):
            err.fallo(f"perfil.toml: falta {k}")
    if perfil.get("idioma_principal", "es") not in IDIOMAS:
        err.fallo("perfil.toml: idioma_principal debe ser «es» o «en»")
    url_base = perfil.get("url_base", "").rstrip("/")
    url_base = url_base + "/" if url_base else ""
    if not url_base:
        err.aviso("perfil.toml sin url_base: no hay sitemap y los enlaces al PDF para Scholar quedan relativos")
    pubs = cargar_pubs(datos, perfil, err)
    for p in pubs:
        if idioma_pub(p, perfil) not in IDIOMAS:
            err.fallo(f"{p.clave}: idioma debe ser «es» o «en»")
    for sec in ("proyectos", "videos"):
        for it in perfil.get(sec, []):
            if it.get("imagen") and not (datos / it["imagen"]).is_file():
                err.fallo(f"perfil.toml: no existe {it['imagen']} ({sec}: {it.get('titulo')})")
    claves_proy = set()
    for it in perfil.get("proyectos", []):
        clave = it.get("clave")
        if not clave:   # sin clave no tiene página propia
            if any(it.get(k) for k in ("texto", "figuras", "datos", "cifras", "secciones")):
                err.fallo(f"perfil.toml: el proyecto «{it.get('titulo')}» tiene texto, figuras o datos pero no clave "
                          "(la URL de su página)")
            continue
        if not re.fullmatch(r"[A-Za-z0-9_-]+", clave):
            err.fallo(f"perfil.toml: la clave de proyecto «{clave}» solo puede tener letras, números, - y _ "
                      "(es la URL de su página)")
        if clave in claves_proy:
            err.fallo(f"perfil.toml: la clave de proyecto «{clave}» está repetida")
        claves_proy.add(clave)
        if not it.get("titulo") or not (it.get("texto") or it.get("secciones")):
            err.fallo(f"perfil.toml: al proyecto «{clave}» le falta titulo o texto (lo que cuenta su página)")
        for f in figuras_de(it):
            if not f.get("imagen") or not (datos / f["imagen"]).is_file():
                err.fallo(f"perfil.toml: no existe la figura {f.get('imagen')} (proyecto {clave})")
        for n, sec in enumerate(it.get("secciones", []), start=1):
            if not sec.get("titulo"):
                err.fallo(f"perfil.toml: a la sección {n} del proyecto «{clave}» le falta titulo")
            disp = sec.get("disposicion")
            necesita = {"figuras": ("texto", "figuras"), "lista": ("figuras", "fichas"), "filas": ("texto", "fichas"),
                        "destacada": ("fichas",), "grafica": ("texto", "graficas")}
            if disp and disp not in DISPOSICIONES:
                err.fallo(f"perfil.toml: la disposicion «{disp}» de la sección {n} del proyecto «{clave}» no existe "
                          f"(hay: {', '.join(DISPOSICIONES)})")
            elif disp and not all(sec.get(c) for c in necesita[disp]):
                err.fallo(f"perfil.toml: la sección {n} del proyecto «{clave}», con disposicion «{disp}», "
                          f"necesita {' y '.join(necesita[disp])}")
            for k, f in enumerate(sec.get("fichas", []), start=1):
                if not f.get("titulo") or not f.get("texto"):
                    err.fallo(f"perfil.toml: a la ficha {n}.{k} del proyecto «{clave}» le falta titulo o texto")
            for k, g in enumerate(sec.get("graficas", []), start=1):
                donde_g = f"la gráfica {k} de la sección {n} del proyecto «{clave}»"
                cats = g.get("categorias", [])
                if g.get("tipo") not in ("barras", "lineas") or not cats or not g.get("series"):
                    err.fallo(f"perfil.toml: {donde_g} necesita tipo («barras» o «lineas»), categorias y series")
                    continue
                for campo in ("categorias_en", "categorias2", "categorias2_en", "subtitulos", "subtitulos_en"):
                    if campo in g and len(g[campo]) != len(cats):
                        err.fallo(f"perfil.toml: en {donde_g}, {campo} debe tener {len(cats)} elementos, como categorias")
                for x in g["series"]:
                    if not x.get("nombre") or len(x.get("valores", [])) != len(cats) \
                            or not all(isinstance(v, (int, float)) for v in x["valores"]):
                        err.fallo(f"perfil.toml: en {donde_g}, cada serie necesita nombre y {len(cats)} valores numéricos")
                d = g.get("destacado")
                if d is not None and not (len(d) == 2 and 0 <= d[0] < len(cats) and 0 <= d[1] < len(g["series"])):
                    err.fallo(f"perfil.toml: en {donde_g}, destacado debe ser [categoría, serie], contando desde 0")
            tb = sec.get("tabla")
            if tb is None:
                continue
            ancho = len(tb.get("cabecera", []))
            for campo in ("filas", "filas_en"):
                if campo in tb and any(len(fila) != ancho for fila in tb[campo]):
                    err.fallo(f"perfil.toml: en la tabla de la sección {n} del proyecto «{clave}», todas las filas de "
                              f"{campo} deben tener {ancho} celdas, como la cabecera")
            if not ancho or not tb.get("filas") or len(tb.get("cabecera_en", tb["cabecera"])) != ancho \
                    or len(tb.get("filas_en", tb["filas"])) != len(tb["filas"]):
                err.fallo(f"perfil.toml: la tabla de la sección {n} del proyecto «{clave}» necesita cabecera y filas, "
                          "y su versión inglesa, las mismas filas y columnas")
    for cv in sorted({tr(perfil, "cv", l) for l in IDIOMAS} - {""}):
        if not (datos / cv).is_file():
            err.fallo(f"perfil.toml: no existe el CV {cv}")
    if err.fallos:
        return err

    sitio = Sitio(perfil, url_base)
    VISTA.clear()
    VISTA["tarjeta"] = {}
    for l in IDIOMAS:
        tarjeta = tr(perfil, "tarjeta", l)
        if tarjeta and not (datos / tarjeta).is_file():
            err.fallo(f"perfil.toml: no existe la tarjeta {tarjeta}")
        elif tarjeta and url_base:
            VISTA["tarjeta"][l] = url_base + Path(tarjeta).name
        elif tarjeta:
            err.aviso("la tarjeta de vista previa necesita url_base para funcionar al compartir")
    if err.fallos:
        return err
    if salida.exists():
        shutil.rmtree(salida)
    (salida / "img").mkdir(parents=True)
    shutil.copy(AQUI / "estilo.css", salida / "estilo.css")
    (salida / ".nojekyll").write_text("", encoding="utf-8")
    (salida / "favicon.svg").write_text(FAVICON, encoding="utf-8")
    for tarjeta in {tr(perfil, "tarjeta", l) for l in IDIOMAS} - {""}:
        shutil.copy(datos / tarjeta, salida / Path(tarjeta).name)
    if (datos / "material").is_dir():   # archivos públicos tal cual (láminas, pósteres...)
        shutil.copytree(datos / "material", salida / "material")
    for sec in ("proyectos", "videos"):
        for it in perfil.get(sec, []):
            for img in imagenes_de(it):
                shutil.copy(datos / img, salida / "img" / Path(img).name)
    for cv in {tr(perfil, "cv", l) for l in IDIOMAS} - {""}:
        shutil.copy(datos / cv, salida / Path(cv).name)
    arch = datos / "archivos"
    for lang in IDIOMAS:
        d = salida / sitio.portada(lang)
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(portada(perfil, pubs, lang, sitio, err), encoding="utf-8")
        for p in pubs:
            dp = salida / sitio.pub(lang, p.clave)
            dp.mkdir(parents=True)
            if p.c("pdf") and lang == idioma_pub(p, perfil):
                shutil.copy(arch / p.c("pdf"), dp / f"{p.clave}.pdf")
            if p.c("miniatura"):
                shutil.copy(arch / p.c("miniatura"), dp / ("miniatura" + Path(p.c("miniatura")).suffix))
            if p.c("figura"):
                shutil.copy(arch / p.c("figura"), dp / ("figura" + Path(p.c("figura")).suffix))
            (dp / f"{p.clave}.bib").write_text(bibtex(p) + "\n", encoding="utf-8")
            (dp / "index.html").write_text(pagina(p, perfil, lang, sitio, err), encoding="utf-8")
        for it in perfil.get("proyectos", []):
            if it.get("clave"):
                dp = salida / sitio.proy(lang, it["clave"])
                dp.mkdir(parents=True)
                (dp / "index.html").write_text(pagina_proyecto(it, perfil, lang, sitio, err), encoding="utf-8")
    # cada aviso de traducción, una vez
    err.avisos = list(dict.fromkeys(err.avisos))
    if perfil.get("dominio"):  # dominio propio en GitHub Pages
        (salida / "CNAME").write_text(perfil["dominio"].strip() + "\n", encoding="utf-8")
    robots = "User-agent: *\nAllow: /\n" + (f"Sitemap: {url_base}sitemap.xml\n" if url_base else "")
    (salida / "robots.txt").write_text(robots, encoding="utf-8")
    if url_base:
        urls = [sitio.absoluta(sitio.portada(l)) for l in IDIOMAS]
        urls += [sitio.absoluta(sitio.pub(l, p.clave)) for p in pubs for l in IDIOMAS]
        urls += [sitio.absoluta(sitio.proy(l, it["clave"])) for it in perfil.get("proyectos", []) if it.get("clave")
                 for l in IDIOMAS]
        (salida / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"  <url><loc>{e(u)}</loc></url>\n" for u in urls) + "</urlset>\n", encoding="utf-8")
    if local:  # para verlo sin servidor: los enlaces a carpetas apuntan a su index.html
        for f in salida.rglob("index.html"):
            t = f.read_text(encoding="utf-8")
            t = re.sub(r'href="((?:\.\./|\./)?[^"#:]*/)(#[^"]*)?"',
                       lambda m: f'href="{m.group(1)}index.html{m.group(2) or ""}"', t)
            t = t.replace('href="./index.html', 'href="index.html')
            f.write_text(t, encoding="utf-8")
    err.n_pubs = len(pubs)
    return err


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        print(__doc__)
        return 2
    datos, salida = Path(args[0]).resolve(), Path(args[1]).resolve()
    err = generar(datos, salida, local="--local" in sys.argv)
    for a in err.avisos:
        print("aviso:", a)
    if err.fallos:
        print("FALLOS (no se ha generado nada):\n  - " + "\n  - ".join(err.fallos))
        return 1
    print(f"sitio generado en {salida}: portada y {err.n_pubs} trabajos, en español y en inglés")
    return 0


if __name__ == "__main__":
    sys.exit(main())
