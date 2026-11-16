"""Genera el CV académico de Oscar en PDF (español e inglés) con su marca.

    python cv.py <carpeta de datos>          # -> <datos>/cv.pdf, cv-en.pdf, tarjeta.png y tarjeta-en.png

Además del CV, hace la tarjeta de vista previa (1200x630) que se ve al compartir la web por
WhatsApp, LinkedIn o correo (perfil.toml: tarjeta = "tarjeta.png", tarjeta_en = "tarjeta-en.png").

Usa los mismos datos que la web (perfil.toml: formación, equipos, idiomas, perfiles, correo;
publicaciones.bib), así que el CV y la web nunca se contradicen. Lo imprime Chrome (A4) y
comprueba el resultado: que tenga texto, que quepa en una o dos páginas y que no aparezca ningún
dato personal de la lista PRIVADOS (teléfono, Gmail, domicilio, fecha de nacimiento…).
Después, perfil.toml apunta a los PDF con cv = "cv.pdf" y cv_en = "cv-en.pdf".
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generar as g  # noqa: E402

CHROME = [r"C:\Program Files\Google\Chrome\Application\chrome.exe", "/usr/bin/google-chrome", "/usr/bin/chromium"]
# Nada de esto debe salir en un CV público (se comprueba sobre el texto del PDF).
PRIVADOS = ["gmail.com", "640204747", "+34", "Rincón del cencerro", "14/07/2003", "Género", "Gender",
            "Fecha de nacimiento", "Date of birth", "Domicilio"]

ESTILO = """
@page{size:A4;margin:0}
*{box-sizing:border-box}
html,body{margin:0;background:#fff;color:#111;-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{font:400 9.9pt/1.38 "Source Serif 4",Georgia,serif}
.hoja{position:relative;width:210mm;min-height:297mm;padding:15mm 17mm 18mm}
.regla{height:6px;background:#111}
header{display:grid;grid-template-columns:1fr auto;gap:8mm;align-items:end;padding:5mm 0 4mm;border-bottom:1px solid #111}
.fn{font:620 25pt/1 "Source Serif 4",Georgia,serif;font-variation-settings:"opsz" 60;letter-spacing:-.018em}
.q{display:inline-block;width:.2em;height:.2em;background:#e2231a;margin-left:.07em}
.fl{margin-top:2.2mm;font:650 7.6pt/1.2 "Archivo",Arial,sans-serif;font-stretch:88%;text-transform:uppercase;letter-spacing:.14em;white-space:nowrap}
.contacto{font:400 8.6pt/1.55 "Archivo",Arial,sans-serif;text-align:right;color:#3c3b38}
.contacto b{color:#111;font-weight:700}
.tesis{margin:4mm 0 0;font-size:10.6pt;line-height:1.38}
.tesis em{color:#c4170f}
section{margin-top:4.2mm;border-top:3px solid #111;padding-top:1.8mm;break-inside:avoid}
h2{margin:0 0 1mm;display:flex;align-items:center;gap:2.5mm;font:800 9pt/1 "Archivo",Arial,sans-serif;letter-spacing:.12em;text-transform:uppercase;font-stretch:90%}
h2 i{display:inline-block;width:3mm;height:3mm;background:#e2231a}
.item{display:grid;grid-template-columns:24mm 1fr;gap:0 4mm;padding:1.4mm 0;border-bottom:.3pt solid #e2e2e2;break-inside:avoid}
.item:last-child{border-bottom:0}
.fechas{font:600 8.6pt/1.6 "Archivo",Arial,sans-serif;color:#5d5c58;font-variant-numeric:tabular-nums;white-space:nowrap}
h3{margin:0;font:600 10.2pt/1.28 "Source Serif 4",Georgia,serif}
.sub{margin:.2mm 0 0;font-style:italic;color:#5d5c58;font-size:9.2pt}
.item p{margin:.6mm 0 0}
.autores b{font-weight:650}
.etq{font:700 6.8pt/1 "Archivo",Arial,sans-serif;letter-spacing:.08em;text-transform:uppercase;border:.5pt dashed #111;padding:.6mm 1.4mm .4mm;margin-left:2mm;white-space:nowrap;vertical-align:1pt}
.idiomas{display:flex;flex-wrap:wrap;gap:1mm 8mm;padding:2mm 0 0;margin:0;list-style:none}
.idiomas b{font:700 9pt/1.4 "Archivo",Arial,sans-serif;margin-right:1.5mm}
footer{position:absolute;left:17mm;right:17mm;bottom:9mm;font:400 7.6pt/1.3 "Archivo",Arial,sans-serif;color:#8c8c8c;display:flex;justify-content:space-between}
a{color:inherit;text-decoration:none}
"""


def html_cv(perfil: dict, pubs: list, lang: str, err) -> str:
    t, e = g.T[lang], g.e
    titulo = {"es": "Currículum", "en": "Curriculum vitae"}[lang]
    pubs_t = {"es": "Publicaciones", "en": "Publications"}[lang]
    web = perfil.get("url_base", "").rstrip("/")
    contacto = []
    if perfil.get("correo"):
        contacto.append(f'<a href="mailto:{e(perfil["correo"])}">{e(perfil["correo"])}</a>')
    if web:
        url = web + ("/en/" if lang != perfil.get("idioma_principal", "es") else "/")
        contacto.append(f'<a href="{e(url)}">{e(url.replace("https://", "").rstrip("/"))}</a>')
    for pr in perfil.get("perfiles", []):
        det = g.tr(pr, "detalle", lang) or {"es": "perfil", "en": "profile"}[lang]
        contacto.append(f'<a href="{e(pr["url"])}"><b>{e(pr["nombre"])}</b> {e(det)}</a>')
    s = [f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><title>{e(perfil["nombre"])} · {titulo}</title>'
         f'<link rel="stylesheet" href="{g.FUENTES}"><style>{ESTILO}</style></head><body><div class="hoja">'
         '<div class="regla"></div><header><div>'
         f'<div class="fn">{e(perfil["nombre"])}<i class="q"></i></div>'
         f'<div class="fl">{e(g.tr(perfil, "pie", lang))}</div></div>'
         f'<div class="contacto">{"<br>".join(contacto)}</div></header>'
         f'<p class="tesis">{g.cursivas(g.tr(perfil, "presentacion", lang, err, "perfil.toml"))}</p>']

    def seccion(nombre, cuerpo):
        s.append(f'<section><h2><i></i>{nombre}</h2>{cuerpo}</section>')

    if perfil.get("formacion"):
        seccion(t["formacion"], "".join(
            f'<div class="item"><span class="fechas">{e(g.fechas(it, lang))}</span><div>'
            f'<h3>{e(g.tr(it, "titulo", lang))}</h3><p class="sub">{e(g.tr(it, "centro", lang))}</p>'
            + (f'<p>{g.cursivas(g.tr(it, "detalle", lang))}</p>' if it.get("detalle") else "") + "</div></div>"
            for it in perfil["formacion"]))
    if pubs:
        filas = []
        for p in pubs:
            estado = g.tr(p.campos, "estado", lang)
            etq = f'<span class="etq">{e(estado)}</span>' if estado else ""
            doi = f' <a href="https://doi.org/{e(p.c("doi"))}">doi:{e(p.c("doi"))}</a>' if p.c("doi") else ""
            filas.append(f'<div class="item"><span class="fechas">{p.anio}</span><div>'
                         f'<h3>{e(p.titulo)}</h3><p class="autores">{g.autores_html(p)}</p>'
                         f'<p class="sub">{e(g.lugar_texto(p, lang))}{etq}{doi}</p></div></div>')
        seccion(pubs_t, "".join(filas))
    if perfil.get("equipos"):
        seccion(t["equipos"], "".join(
            f'<div class="item"><span class="fechas">{e(g.fechas(it, lang))}</span><div>'
            f'<h3>{e(it["titulo"])}</h3><p class="sub">{e(g.tr(it, "rol", lang))}</p>'
            f'<p>{g.cursivas(g.tr(it, "frase", lang))}</p></div></div>' for it in perfil["equipos"]))
    if perfil.get("idiomas"):
        seccion(t["idiomas"], '<ul class="idiomas">' + "".join(
            f'<li><b>{e(g.tr(it, "nombre", lang))}</b>{e(g.tr(it, "nivel", lang))}</li>' for it in perfil["idiomas"]) + "</ul>")
    s.append(f'<footer><span>{titulo}</span><span>{t["actualizado"]}: {g.fecha_larga(g.date.today(), lang)}</span></footer>'
             "</div></body></html>")
    return "".join(s)


TARJETA = """<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<link rel="stylesheet" href="{fuentes}"><style>
html,body{{margin:0;width:1200px;height:630px;overflow:hidden;background:#fbfaf6;color:#111}}
.t{{position:relative;width:1200px;height:630px}}
.regla{{position:absolute;left:72px;right:72px;top:56px;height:12px;background:#111}}
.cuadro{{position:absolute;right:72px;top:96px;width:120px;height:120px;background:#e2231a}}
.fn{{position:absolute;left:72px;top:250px;font:620 92px/1 "Source Serif 4",Georgia,serif;font-variation-settings:"opsz" 60;letter-spacing:-.02em;white-space:nowrap}}
.q{{display:inline-block;width:.2em;height:.2em;background:#e2231a;margin-left:.07em}}
.fl{{position:absolute;left:76px;top:372px;font:650 21px/1.2 "Archivo",Arial,sans-serif;font-stretch:88%;text-transform:uppercase;letter-spacing:.14em}}
.filete{{position:absolute;left:72px;right:72px;top:452px;height:2px;background:#111}}
.d{{position:absolute;left:72px;right:72px;top:478px;font:400 30px/1.3 "Source Serif 4",Georgia,serif;color:#3c3b38}}
</style></head><body><div class="t"><div class="regla"></div><div class="cuadro"></div>
<div class="fn">{nombre}<i class="q"></i></div><div class="fl">{etiqueta}</div><div class="filete"></div>
<div class="d">{descripcion}</div></div></body></html>"""


def generar_tarjetas(datos: Path, perfil: dict) -> list[str]:
    fallos = []
    for lang, nombre in (("es", "tarjeta.png"), ("en", "tarjeta-en.png")):
        with tempfile.TemporaryDirectory() as tmp:
            h = Path(tmp) / "t.html"
            h.write_text(TARJETA.format(lang=lang, fuentes=g.FUENTES, nombre=g.e(perfil["nombre"]),
                                        etiqueta=g.e(g.tr(perfil, "pie", lang)),
                                        descripcion=g.e(g.tr(perfil, "descripcion", lang))), encoding="utf-8")
            png = datos / nombre
            subprocess.run([chrome(), "--headless=new", "--hide-scrollbars", "--window-size=1200,630",
                            "--virtual-time-budget=8000", f"--screenshot={png}", h.as_uri()], capture_output=True, timeout=120)
        if not png.exists():
            fallos.append(f"{nombre}: Chrome no la generó")
            continue
        from PIL import Image
        with Image.open(png) as im:
            if im.size != (1200, 630):
                fallos.append(f"{nombre}: mide {im.size}, no 1200x630")
    return fallos


def chrome() -> str:
    for c in CHROME:
        if Path(c).exists():
            return c
    raise SystemExit("No encuentro Chrome para imprimir el CV")


def generar_cv(datos: Path) -> list[str]:
    """Imprime los dos PDF y devuelve los fallos de la comprobación (lista vacía si todo bien)."""
    perfil = tomllib.loads((datos / "perfil.toml").read_text(encoding="utf-8"))
    err = g.Errores()
    pubs = g.cargar_pubs(datos, perfil, err)
    fallos = list(err.fallos)
    import fitz
    for lang, nombre in (("es", "cv.pdf"), ("en", "cv-en.pdf")):
        with tempfile.TemporaryDirectory() as tmp:
            h = Path(tmp) / "cv.html"
            h.write_text(html_cv(perfil, pubs, lang, err), encoding="utf-8")
            pdf = datos / nombre
            subprocess.run([chrome(), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                            "--virtual-time-budget=8000", f"--print-to-pdf={pdf}", h.as_uri()],
                           capture_output=True, timeout=180)
        if not pdf.exists():
            fallos.append(f"{nombre}: Chrome no lo generó")
            continue
        with fitz.open(pdf) as d:
            texto = "".join(p.get_text() for p in d)
            paginas, ancho = d.page_count, d[0].rect.width
        if len(texto.strip()) < 400:
            fallos.append(f"{nombre}: sin texto")
        if paginas > 2:
            fallos.append(f"{nombre}: {paginas} páginas (máximo 2)")
        if abs(ancho - 595) > 2:
            fallos.append(f"{nombre}: no es A4 ({ancho:.0f} pt de ancho)")
        fallos += [f"{nombre}: aparece un dato personal ({x})" for x in PRIVADOS if x.lower() in texto.lower()]
        if perfil["nombre"] not in texto:
            fallos.append(f"{nombre}: no aparece el nombre (¿no cargaron las fuentes?)")
    return fallos


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    datos = Path(sys.argv[1]).resolve()
    fallos = generar_cv(datos)
    fallos += generar_tarjetas(datos, tomllib.loads((datos / "perfil.toml").read_text(encoding="utf-8")))
    if fallos:
        print("FALLOS:\n  - " + "\n  - ".join(fallos))
        return 1
    print("cv.pdf, cv-en.pdf, tarjeta.png y tarjeta-en.png generados y comprobados")
    return 0


if __name__ == "__main__":
    sys.exit(main())
