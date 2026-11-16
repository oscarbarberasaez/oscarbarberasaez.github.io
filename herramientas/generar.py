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
repositorio, destacada = {si}, version, licencia.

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


# ---------------------------------------------------------------- piezas comunes

def cabeza(titulo: str, raiz: str, extra: str = "", descripcion: str = "") -> str:
    desc = f'<meta name="description" content="{e(descripcion)}">\n' if descripcion else ""
    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(titulo)}</title>
{desc}{extra}<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{FUENTES}">
<link rel="stylesheet" href="{raiz}estilo.css">
</head>
<body>
<div class="marco">
"""


def autores_html(p: Pub) -> str:
    out = []
    for (ap, nom), mio in zip(p.autores, p.es_mio):
        t = e(f"{nom} {ap}".strip())
        out.append(f"<b>{t}</b>" if mio else t)
    return ", ".join(out)


def lugar_texto(p: Pub) -> str:
    partes = [p.lugar] if p.lugar else []
    if p.c("volume"):
        partes.append(f"vol. {p.c('volume')}" + (f"({p.c('number')})" if p.c("number") else ""))
    if p.c("pages"):
        partes.append(f"págs. {p.c('pages')}")
    partes.append(str(p.anio))
    return ", ".join(partes)


def etiquetas(p: Pub) -> str:
    t = f'<span class="etq">{NOMBRE_TIPO[p.tipo]}</span>'
    if p.c("pdf"):
        t += '<span class="etq ab">Acceso abierto</span>'
    return t


def enlaces(p: Pub, raiz_pub: str) -> list[tuple[str, str, str]]:
    """(clase, texto, url) en el orden de lectura: primero el PDF."""
    out = []
    if p.c("pdf"):
        out.append(("pdf", "PDF", f"{raiz_pub}{p.clave}.pdf"))
    if p.c("doi"):
        out.append(("", "DOI", f"https://doi.org/{p.c('doi')}"))
    if p.c("eprint") and (p.tipo == "preprint" or "arxiv" in p.c("archiveprefix").lower()):
        out.append(("", "arXiv", f"https://arxiv.org/abs/{p.c('eprint')}"))
    for campo, texto in (("repositorio", "RUA"), ("codigo", "Código"), ("video", "Vídeo"), ("proyecto", "Proyecto"),
                         ("laminas", "Láminas"), ("poster", "Póster")):
        if p.c(campo):
            out.append(("", texto, p.c(campo)))
    if not p.c("doi") and p.c("url"):
        out.append(("", "Enlace", p.c("url")))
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


def cita_apa(p: Pub) -> str:
    nombres = []
    for ap, nom in p.autores:
        ini = " ".join(f"{x[0]}." for x in re.split(r"[\s-]+", nom) if x) if nom else ""
        nombres.append(f"{ap}, {ini}".strip(", "))
    a = nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]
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


# ---------------------------------------------------------------- portada

def portada(perfil: dict, pubs: list[Pub]) -> str:
    secciones = [("publicaciones", "Publicaciones")] if pubs else []
    if perfil.get("proyectos"):
        secciones.append(("proyectos", "Proyectos"))
    if perfil.get("videos"):
        secciones.append(("videos", "Vídeos y charlas"))
    nav = "".join(f'<a href="#{i}">{t.split(" ")[0]}</a>' for i, t in secciones)
    if perfil.get("cv"):
        nav += f'<a href="{e(perfil["cv"])}">CV</a>'
    s = [cabeza(perfil.get("titulo_web", perfil["nombre"]), "", descripcion=perfil.get("descripcion", ""))]
    s.append(f'<header>\n  <a class="nombre" href="./">{e(perfil["nombre"])}<i class="q"></i></a>\n'
             f'  <nav aria-label="Secciones">{nav}</nav>\n</header>\n<main>\n<div class="intro">\n'
             f'  <p>{cursivas(perfil["presentacion"])}</p>\n  <div class="perfiles" aria-label="Perfiles">\n')
    for pr in perfil.get("perfiles", []):
        s.append(f'    <a href="{e(pr["url"])}"><b>{e(pr["nombre"])}</b><span>{e(pr.get("detalle", ""))}</span></a>\n')
    s.append("  </div>\n")
    if perfil.get("ahora"):
        s.append(f'  <div class="ahora"><b>Ahora</b><span>{cursivas(perfil["ahora"])}</span></div>\n')
    s.append("</div>\n")

    # publicaciones (si aún no hay ninguna, la sección no sale)
    if not pubs:
        return _resto_portada(s, perfil, [x for x in secciones if x[0] != "publicaciones"], 0)
    hay_dest = any(p.destacada for p in pubs)
    tipos = [t for t in NOMBRE_TIPO if any(p.tipo == t for p in pubs)]
    botones = []
    if hay_dest:
        botones.append(('destacadas', 'Destacadas', None))
    botones.append(('todas', 'Todas', len(pubs)))
    if len(tipos) > 1:
        botones += [(t, PLURAL_TIPO[t], sum(p.tipo == t for p in pubs)) for t in tipos]
    inicial = "destacadas" if hay_dest else "todas"
    bt = "".join(f'<button type="button" data-f="{f}" aria-pressed="{str(f == inicial).lower()}">{t}'
                 + (f"<sup>{n}</sup>" if n is not None else "") + "</button>" for f, t, n in botones)
    n = 1
    s.append(f'<section id="publicaciones">\n  <div class="cab-sec">\n    <h2><span class="n">{n:02d}</span>Publicaciones</h2>\n'
             f'    <div class="filtros" role="group" aria-label="Filtrar publicaciones">{bt}</div>\n  </div>\n')
    for anio in sorted({p.anio for p in pubs}, reverse=True):
        s.append(f'  <div class="anio"><h3>{anio}</h3><div>\n')
        for p in (q for q in pubs if q.anio == anio):
            pag = f"publicaciones/{p.clave}/"
            mini = (f'<a class="mini" href="{pag}" tabindex="-1" aria-hidden="true"><img src="{pag}miniatura{Path(p.c("miniatura")).suffix}" alt="" loading="lazy"></a>'
                    if p.c("miniatura") else "")
            cls = "pub" + (" destacada" if p.destacada else "") + ("" if mini else " sin-mini")
            enl = "".join(f'<a{" class=" + chr(34) + c + chr(34) if c else ""} href="{e(u)}">{t}</a>'
                          for c, t, u in enlaces(p, pag))
            enl += '<button type="button" class="vbib" aria-expanded="false">BibTeX</button>'
            llano = f'<p class="llano">{e(p.c("llano"))}</p>' if p.c("llano") else ""
            s.append(f'    <article class="{cls}" data-tipo="{p.tipo}" data-dest="{int(p.destacada)}">{mini}<div>'
                     f'<h4><a href="{pag}">{e(p.titulo)}</a></h4><p class="autores">{autores_html(p)}</p>'
                     f'<p class="lugar">{e(lugar_texto(p))}{etiquetas(p)}</p>{llano}'
                     f'<div class="enlaces">{enl}</div><pre class="bib" hidden>{e(bibtex(p))}</pre></div></article>\n')
        s.append("  </div></div>\n")
    s.append("</section>\n")
    return _resto_portada(s, perfil, secciones[1:], n)


def _resto_portada(s: list, perfil: dict, secciones: list, n: int) -> str:
    for clave_sec, titulo_sec in secciones:
        n += 1
        s.append(f'<section id="{clave_sec}">\n  <div class="cab-sec"><h2><span class="n">{n:02d}</span>{titulo_sec}</h2></div>\n  <div class="filas">\n')
        for it in perfil[clave_sec]:
            img = f'<div class="mini"><img src="img/{e(Path(it["imagen"]).name)}" alt="" loading="lazy"></div>' if it.get("imagen") else ""
            enl = "".join(f'<a href="{e(x["url"])}">{e(x["texto"])}</a>' for x in it.get("enlaces", []))
            enl = f'<div class="enlaces">{enl}</div>' if enl else ""
            s.append(f'    <div class="fila">{img}<h4>{e(it["titulo"])}</h4><p>{cursivas(it.get("frase", ""))}</p>{enl}</div>\n')
        s.append("  </div>\n</section>\n")

    s.append("</main>\n" + pie(perfil) + "</div>\n" + SCRIPT_PORTADA + "</body>\n</html>\n")
    return "".join(s)


def pie(perfil: dict) -> str:
    correo = f'<span><b>Contacto</b> · <span class="correo">{e(perfil["correo"])}</span></span>' if perfil.get("correo") else ""
    return (f'<footer>{correo}<span>{e(perfil.get("pie", ""))}</span>'
            f'<span>Actualizado: {fecha_larga(date.today())}</span></footer>\n')


def fecha_larga(d: date) -> str:
    meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
             "noviembre", "diciembre"]
    return f"{meses[d.month - 1]} de {d.year}"


SCRIPT_PORTADA = """<script>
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
      if(abrir&&navigator.clipboard){navigator.clipboard.writeText(pre.textContent).then(function(){b.textContent='BibTeX copiado';setTimeout(function(){b.textContent='BibTeX';},1600);}).catch(function(){});}
    });
  });
})();
</script>
"""


# ---------------------------------------------------------------- página de un trabajo

def pagina(p: Pub, perfil: dict, url_base: str) -> str:
    raiz = "../../"
    url_pag = f"{url_base}publicaciones/{p.clave}/" if url_base else ""
    fecha = "/".join(str(x) for x in (p.anio, p.mes, p.dia) if x)
    meta = [f'<meta name="citation_title" content="{e(p.titulo)}">']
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
        meta.append(f'<meta name="citation_pdf_url" content="{e(url_pag)}{p.clave}.pdf">')
    if url_pag:
        meta.append(f'<link rel="canonical" href="{e(url_pag)}">')
    ld = {"@context": "https://schema.org", "@type": "ScholarlyArticle", "headline": p.titulo,
          "author": [{"@type": "Person", "name": f"{nom} {ap}".strip()} for ap, nom in p.autores],
          "datePublished": "-".join(f"{x:02d}" if i else str(x) for i, x in enumerate((p.anio, p.mes, p.dia)) if x)}
    if p.lugar:
        ld["isPartOf"] = {"@type": "Periodical" if p.tipo == "revista" else "Event", "name": p.lugar}
    if p.c("doi"):
        ld["sameAs"] = f"https://doi.org/{p.c('doi')}"
    if p.c("resumen") or p.c("abstract"):
        ld["abstract"] = p.c("resumen") or p.c("abstract")
    meta.append('<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False).replace("</", "<\\/") + "</script>")

    resumen = p.c("resumen") or p.c("abstract")
    s = [cabeza(f"{p.titulo} · {perfil['nombre']}", raiz, "\n".join(meta) + "\n", p.c("llano") or resumen[:200])]
    s.append(f'<header>\n  <a class="nombre" href="{raiz}">{e(perfil["nombre"])}<i class="q"></i></a>\n'
             f'  <a class="volver" href="{raiz}#publicaciones">← Todas las publicaciones</a>\n</header>\n')
    tipo = NOMBRE_TIPO[p.tipo] + (" · acceso abierto" if p.c("pdf") else "")
    bot = "".join(f'<a{" class=" + chr(34) + c + chr(34) if c else ""} href="{e(u if c != "pdf" else p.clave + ".pdf")}">{t}</a>'
                  for c, t, u in enlaces(p, ""))
    s.append(f'<main class="art">\n  <div class="cabeza">\n    <div class="tipo">{tipo}</div>\n    <h1{' class="largo"' if len(p.titulo) > 90 else ''}>{e(p.titulo)}</h1>\n'
             f'    <p class="autores">{autores_html(p)}</p>\n    <p class="lugar">{e(lugar_texto(p))}</p>\n'
             f'    <div class="botones">{bot}</div>\n  </div>\n  <div class="cuerpo">\n')
    if resumen:
        s.append(f'    <h2>Resumen</h2>\n    <p class="abstract">{e(resumen)}</p>\n')
    fig = p.c("figura") or p.c("miniatura")
    if fig:
        nombre_fig = "figura" + Path(fig).suffix if p.c("figura") else "miniatura" + Path(fig).suffix
        pie_fig = f'<figcaption>{e(p.c("pie"))}</figcaption>' if p.c("pie") else ""
        s.append(f'    <figure><img src="{nombre_fig}" alt="{e(p.c("pie") or "Figura principal del trabajo")}">{pie_fig}</figure>\n')
    datos = []
    if p.c("version"):
        datos.append(("Versión", p.c("version")))
    if p.c("licencia"):
        datos.append(("Licencia", p.c("licencia")))
    datos_html = "".join(f'<div class="dato"><b>{e(a)}</b>{e(b)}</div>' for a, b in datos)
    s.append(f'  </div>\n  <aside>\n    <h2>Cómo citarlo</h2>\n    <p class="cita">{cita_apa(p)}</p>\n'
             f'    <pre id="bib">{e(bibtex(p))}</pre>\n'
             f'    <div class="botones" style="margin-top:12px"><button type="button" id="copiar">Copiar BibTeX</button>'
             f'<a href="{p.clave}.bib">Descargar .bib</a></div>\n'
             + (f'    <div style="margin-top:26px">{datos_html}</div>\n' if datos_html else "") + "  </aside>\n</main>\n")
    s.append(pie(perfil) + "</div>\n" + SCRIPT_ARTICULO + "</body>\n</html>\n")
    return "".join(s)


SCRIPT_ARTICULO = """<script>
document.getElementById('copiar').addEventListener('click',function(){
  var b=this,pre=document.getElementById('bib');
  function sel(){var r=document.createRange();r.selectNodeContents(pre);var s=getSelection();s.removeAllRanges();s.addRange(r);}
  if(!navigator.clipboard){sel();return;}
  navigator.clipboard.writeText(pre.textContent).then(function(){b.textContent='Copiado';setTimeout(function(){b.textContent='Copiar BibTeX';},1600);}).catch(sel);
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
    url_base = perfil.get("url_base", "").rstrip("/")
    url_base = url_base + "/" if url_base else ""
    if not url_base:
        err.aviso("perfil.toml sin url_base: no hay sitemap y los enlaces al PDF para Scholar quedan relativos")
    pubs = cargar_pubs(datos, perfil, err)
    for sec in ("proyectos", "videos"):
        for it in perfil.get(sec, []):
            if it.get("imagen") and not (datos / it["imagen"]).is_file():
                err.fallo(f"perfil.toml: no existe {it['imagen']} ({sec}: {it.get('titulo')})")
    if err.fallos:
        return err

    if salida.exists():
        shutil.rmtree(salida)
    (salida / "img").mkdir(parents=True)
    shutil.copy(AQUI / "estilo.css", salida / "estilo.css")
    (salida / ".nojekyll").write_text("", encoding="utf-8")
    for sec in ("proyectos", "videos"):
        for it in perfil.get(sec, []):
            if it.get("imagen"):
                shutil.copy(datos / it["imagen"], salida / "img" / Path(it["imagen"]).name)
    (salida / "index.html").write_text(portada(perfil, pubs), encoding="utf-8")
    for p in pubs:
        d = salida / "publicaciones" / p.clave
        d.mkdir(parents=True)
        arch = datos / "archivos"
        if p.c("pdf"):
            shutil.copy(arch / p.c("pdf"), d / f"{p.clave}.pdf")
        if p.c("miniatura"):
            shutil.copy(arch / p.c("miniatura"), d / ("miniatura" + Path(p.c("miniatura")).suffix))
        if p.c("figura"):
            shutil.copy(arch / p.c("figura"), d / ("figura" + Path(p.c("figura")).suffix))
        (d / f"{p.clave}.bib").write_text(bibtex(p) + "\n", encoding="utf-8")
        (d / "index.html").write_text(pagina(p, perfil, url_base), encoding="utf-8")
    if perfil.get("dominio"):  # dominio propio en GitHub Pages
        (salida / "CNAME").write_text(perfil["dominio"].strip() + "\n", encoding="utf-8")
    robots = "User-agent: *\nAllow: /\n" + (f"Sitemap: {url_base}sitemap.xml\n" if url_base else "")
    (salida / "robots.txt").write_text(robots, encoding="utf-8")
    if url_base:
        urls = [url_base] + [f"{url_base}publicaciones/{p.clave}/" for p in pubs]
        (salida / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"  <url><loc>{e(u)}</loc></url>\n" for u in urls) + "</urlset>\n", encoding="utf-8")
    if local:  # para verlo sin servidor: enlaces a carpetas -> carpeta/index.html
        for f in salida.rglob("index.html"):
            t = f.read_text(encoding="utf-8")
            t = re.sub(r'href="((?:\.\./)*(?:publicaciones/[\w-]+/)?)(#[\w-]*)?"',
                       lambda m: f'href="{m.group(1)}index.html{m.group(2) or ""}"' if m.group(1) or m.group(2) is None else m.group(0), t)
            t = t.replace('href="./"', 'href="index.html"')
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
    print(f"sitio generado en {salida}: portada y {err.n_pubs} páginas de publicaciones")
    return 0


if __name__ == "__main__":
    sys.exit(main())
