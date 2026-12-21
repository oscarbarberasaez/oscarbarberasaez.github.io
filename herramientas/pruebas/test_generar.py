"""Pruebas del generador de la web:  python -m pytest -q pruebas"""
import json
import re
import shutil
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WEB))
import bib  # noqa: E402
import generar  # noqa: E402

EJEMPLO = WEB / "ejemplo"


class Enlaces(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs, self.metas, self.ld, self._en_ld = [], [], [], False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        for k in ("href", "src"):
            if a.get(k):
                self.refs.append(a[k])
        if tag == "meta" and a.get("name"):
            self.metas.append((a["name"], a.get("content", "")))
        self._en_ld = tag == "script" and a.get("type") == "application/ld+json"

    def handle_data(self, data):
        if self._en_ld:
            self.ld.append(data)

    def handle_endtag(self, tag):
        self._en_ld = False


def analizar(ruta: Path) -> Enlaces:
    p = Enlaces()
    p.feed(ruta.read_text(encoding="utf-8"))
    return p


@pytest.fixture(scope="module")
def sitio(tmp_path_factory):
    out = tmp_path_factory.mktemp("sitio")
    err = generar.generar(EJEMPLO, out)
    assert not err.fallos, err.fallos
    return out


def entradas():
    return bib.leer((EJEMPLO / "publicaciones.bib").read_text(encoding="utf-8"))


CARPETA = {"es": "publicaciones", "en": "en/publications"}   # el español es el idioma principal del ejemplo


def idioma(e):
    return e["campos"].get("idioma", "en")


def pag(sitio, lang, clave):
    return sitio / CARPETA[lang] / clave


def portadas(sitio):
    return {"es": sitio / "index.html", "en": sitio / "en" / "index.html"}


def test_una_pagina_por_trabajo_en_cada_idioma(sitio):
    claves = {e["clave"] for e in entradas()}
    for lang in ("es", "en"):
        assert {p.parent.name for p in (sitio / CARPETA[lang]).glob("*/index.html")} == claves
        portada = portadas(sitio)[lang].read_text(encoding="utf-8")
        assert portada.count('<article class="pub') == len(claves)
        assert f'<html lang="{lang}">' in portada


def test_etiquetas_de_google_scholar_solo_en_el_idioma_del_trabajo(sitio):
    for e in entradas():
        k, orig = e["clave"], idioma(e)
        otro = "es" if orig == "en" else "en"
        d = pag(sitio, orig, k)
        metas = analizar(d / "index.html").metas
        nombres = [n for n, _ in metas]
        assert nombres.count("citation_title") == 1
        assert nombres.count("citation_author") == len(bib.autores(e["campos"]["author"]))
        assert "citation_publication_date" in nombres
        pdf = [c for n, c in metas if n == "citation_pdf_url"]
        if "pdf" in e["campos"]:
            # el PDF va en la misma carpeta que la página, como pide Google Scholar
            assert pdf == [f"https://ejemplo.github.io/{CARPETA[orig]}/{k}/{k}.pdf"]
            assert (d / f"{k}.pdf").is_file()
            assert not (pag(sitio, otro, k) / f"{k}.pdf").exists()   # una sola copia
        else:
            assert pdf == []
        # la otra versión no lleva etiquetas de Scholar, para que no lo cuente dos veces
        assert not [n for n, _ in analizar(pag(sitio, otro, k) / "index.html").metas if n.startswith("citation_")]


def test_resumen_visible_y_traduccion(sitio):
    for e in entradas():
        k, orig = e["clave"], idioma(e)
        texto = (pag(sitio, orig, k) / "index.html").read_text(encoding="utf-8")
        resumen = bib.latex_a_texto(e["campos"]["resumen"])
        assert f'<p class="abstract">{generar.e(resumen)}</p>' in texto
        ld = json.loads(analizar(pag(sitio, orig, k) / "index.html").ld[0])
        assert ld["@type"] == "ScholarlyArticle" and ld["headline"]
    # la revista está en inglés y trae resumen_es: la página española muestra la traducción y lo dice
    es = (pag(sitio, "es", "barbera2027revista") / "index.html").read_text(encoding="utf-8")
    assert "Traducción al español del resumen original" in es and "traducción; el original está en inglés" in es


def test_textos_en_su_idioma(sitio):
    es = portadas(sitio)["es"].read_text(encoding="utf-8")
    en = portadas(sitio)["en"].read_text(encoding="utf-8")
    assert "Publicaciones" in es and "Destacadas" in es and "Acceso abierto" in es
    assert "Publications" in en and "Selected" in en and "Open access" in en
    assert "PhD student at the University of Alicante" in en
    assert "Doctorando" not in en and "Publicaciones" not in en
    assert "One plain-language sentence" in en and "Una frase en lenguaje llano" in es


def test_selector_de_idioma_enlaza_la_misma_pagina(sitio):
    assert "en/" in analizar(portadas(sitio)["es"]).refs
    art = (pag(sitio, "en", "barbera2026congreso") / "index.html").read_text(encoding="utf-8")
    assert 'href="../../../publicaciones/barbera2026congreso/" hreflang="es"' in art


def test_oscar_en_negrita_en_cada_trabajo(sitio):
    for portada in portadas(sitio).values():
        autores = re.findall(r'<p class="autores">(.*?)</p>', portada.read_text(encoding="utf-8"))
        assert len(autores) == len(entradas())
        assert all("<b>Oscar Barberá Sáez</b>" in a or "<b>O. Barberá Sáez</b>" in a for a in autores)


def test_el_nombre_aparece_una_vez_fuera_de_las_listas_de_autores(sitio):
    for portada in portadas(sitio).values():
        t = portada.read_text(encoding="utf-8")
        t = re.sub(r'<p class="autores">.*?</p>', "", t)
        t = re.sub(r'<pre class="bib".*?</pre>', "", t, flags=re.S)
        assert t.split("<body>", 1)[1].count("Oscar Barberá Sáez") == 1   # la cabecera


def test_sin_restos_de_latex(sitio):
    for portada in portadas(sitio).values():
        visible = re.sub(r"<(script|style|pre)[^>]*>.*?</\1>", "", portada.read_text(encoding="utf-8"), flags=re.S)
        visible = re.sub(r"<[^>]+>", "", visible)
        assert "\\" not in visible and "{" not in visible


def test_bibtex_sin_campos_propios(sitio):
    for e in entradas():
        t = (pag(sitio, "es", e["clave"]) / f"{e['clave']}.bib").read_text(encoding="utf-8")
        for propio in ("resumen", "llano", "pdf", "miniatura", "destacada", "codigo", "idioma"):
            assert not re.search(rf"^\s*{propio}\s*=", t, re.M), (e["clave"], propio)
        assert bib.leer(t)[0]["clave"] == e["clave"]   # el .bib exportado se vuelve a leer


def test_todos_los_enlaces_internos_existen(sitio):
    for pagina in sitio.rglob("index.html"):
        for ref in analizar(pagina).refs:
            if re.match(r"(https?:|mailto:|#)", ref):
                continue
            destino = (pagina.parent / ref.split("#")[0]).resolve()
            if destino.is_dir():
                destino = destino / "index.html"
            assert destino.exists(), f"{pagina.relative_to(sitio)} → {ref}"


def test_sitemap_y_robots(sitio):
    mapa = (sitio / "sitemap.xml").read_text(encoding="utf-8")
    assert mapa.count("<loc>") == 2 * (1 + len(entradas()) + 1)   # portada, trabajos y el proyecto con página
    assert "Sitemap: https://ejemplo.github.io/sitemap.xml" in (sitio / "robots.txt").read_text(encoding="utf-8")
    assert (sitio / ".nojekyll").exists()


def test_filtros_cuadran(sitio):
    for portada in portadas(sitio).values():
        cuentas = dict(re.findall(r'data-f="(\w+)"[^>]*>[^<]+<sup>(\d+)</sup>', portada.read_text(encoding="utf-8")))
        total = int(cuentas.pop("todas"))
        assert total == len(entradas()) == sum(int(v) for v in cuentas.values())


def test_aviso_si_falta_una_traduccion(tmp_path):
    d = copia(tmp_path)
    t = (d / "perfil.toml").read_text(encoding="utf-8")
    (d / "perfil.toml").write_text(re.sub(r'ahora_en = "[^"]*"\n', "", t), encoding="utf-8")
    err = generar.generar(d, tmp_path / "s")
    assert not err.fallos and any("falta ahora_en" in a for a in err.avisos)


# ---------------------------------------------------------------- casos que deben fallar

def copia(tmp_path, bib_extra="", cambiar=None):
    d = tmp_path / "datos"
    shutil.copytree(EJEMPLO, d)
    t = (d / "publicaciones.bib").read_text(encoding="utf-8")
    if cambiar:
        t = cambiar(t)
    (d / "publicaciones.bib").write_text(t + bib_extra, encoding="utf-8")
    return d


def falla_con(tmp_path, d, texto):
    out = tmp_path / "sitio"
    err = generar.generar(d, out)
    assert any(texto in f for f in err.fallos), err.fallos
    assert not out.exists()   # con fallos no se escribe nada


def test_clave_repetida(tmp_path):
    falla_con(tmp_path, copia(tmp_path, "@misc{barbera2025tfm, title={X}, author={A, B}, year={2020}}"), "clave repetida")


def test_falta_el_anio(tmp_path):
    falla_con(tmp_path, copia(tmp_path, "@misc{sinanio, title={X}, author={A, B}}"), "faltan year")


def test_pdf_que_no_existe(tmp_path):
    falla_con(tmp_path, copia(tmp_path, "@misc{nopdf, title={X}, author={A, B}, year={2020}, pdf={no.pdf}}"),
              "no existe archivos/no.pdf")


def test_pdf_sin_texto(tmp_path):
    fitz = pytest.importorskip("fitz")
    d = copia(tmp_path, "@misc{vacio, title={X}, author={A, B}, year={2020}, pdf={vacio.pdf}}")
    doc = fitz.open(); doc.new_page(); doc.save(d / "archivos" / "vacio.pdf"); doc.close()
    falla_con(tmp_path, d, "no tiene texto buscable")


def test_pdf_demasiado_grande(tmp_path):
    d = copia(tmp_path, "@misc{grande, title={X}, author={A, B}, year={2020}, pdf={grande.pdf}}")
    (d / "archivos" / "grande.pdf").write_bytes(b"%PDF-1.4\n" + b"0" * (5 * 1024 * 1024 + 10))
    falla_con(tmp_path, d, "Google Scholar admite 5 MB")


def test_bib_mal_formado(tmp_path):
    falla_con(tmp_path, copia(tmp_path, "@misc{roto, title={sin cerrar, year=2020}"), "publicaciones.bib")


def test_acentos_de_latex():
    assert bib.latex_a_texto(r"Barber{\'a} S\'{a}ez \~n {\"u} \c{c} {\'\i} \& x---y") == "Barberá Sáez ñ ü ç í & x—y"


def test_modo_local_enlaza_a_archivos(tmp_path):
    out = tmp_path / "local"
    assert not generar.generar(EJEMPLO, out, local=True).fallos
    for pag in out.rglob("index.html"):
        for ref in analizar(pag).refs:
            if re.match(r"(https?:|mailto:|#)", ref):
                continue
            assert (pag.parent / ref.split("#")[0]).resolve().is_file(), f"{pag.relative_to(out)} → {ref}"


def test_sin_publicaciones_todavia(tmp_path):
    d = copia(tmp_path)
    (d / "publicaciones.bib").write_text("% aún no hay trabajos\n", encoding="utf-8")
    out = tmp_path / "vacio"
    err = generar.generar(d, out)
    assert not err.fallos
    portada = (out / "index.html").read_text(encoding="utf-8")
    assert 'id="publicaciones"' not in portada and "Publicaciones</a>" not in portada
    assert 'id="proyectos"' in portada and '<span class="n">01</span>Proyectos' in portada
    assert not (out / "publicaciones").exists()


def test_dominio_propio(tmp_path):
    d = copia(tmp_path)
    perfil = (d / "perfil.toml").read_text(encoding="utf-8")
    (d / "perfil.toml").write_text('dominio = "ejemplo.es"\n' + perfil, encoding="utf-8")
    out = tmp_path / "dom"
    assert not generar.generar(d, out).fallos
    assert (out / "CNAME").read_text(encoding="utf-8") == "ejemplo.es\n"


def test_titulo_largo_se_reduce(tmp_path):
    d = copia(tmp_path, "@misc{largo, title={" + "Título muy largo " * 8 + "}, author={Barberá Sáez, Oscar}, year={2020}, resumen={R}}")
    out = tmp_path / "largo"
    assert not generar.generar(d, out).fallos
    assert '<h1 class="largo">' in (out / "en" / "publications" / "largo" / "index.html").read_text(encoding="utf-8")


def test_estado_actas_pendientes_sin_pdf(tmp_path):
    d = copia(tmp_path, "@inproceedings{pend, title={Aceptado}, author={Barberá Sáez, Oscar}, booktitle={Congreso}, "
                        "year={2026}, resumen={R}, estado={Aceptado · actas pendientes}, "
                        "estado_en={Accepted · proceedings forthcoming}}")
    out = tmp_path / "pend"
    assert not generar.generar(d, out).fallos
    es = (out / "index.html").read_text(encoding="utf-8")
    en = (out / "en" / "index.html").read_text(encoding="utf-8")
    trozo_es = es.split('data-dest="0">', 1)[0] if False else es[es.index("Aceptado</a>"):][:900]
    assert "Aceptado · actas pendientes" in trozo_es and "Acceso abierto" not in trozo_es and ">PDF<" not in trozo_es
    assert "Accepted · proceedings forthcoming" in en
    art = (out / "en" / "publications" / "pend" / "index.html").read_text(encoding="utf-8")
    assert "citation_pdf_url" not in art and "proceedings forthcoming" in art


def test_trayectoria_en_los_dos_idiomas(tmp_path):
    d = copia(tmp_path)
    (d / "perfil.toml").write_text((d / "perfil.toml").read_text(encoding="utf-8") + """
[[formacion]]
titulo = "Máster Universitario en Automática y Robótica"
titulo_en = "MSc in Automation and Robotics"
centro = "Universidad de Alicante"
centro_en = "University of Alicante"
inicio = "2025"
fin = "2026"

[[formacion]]
titulo = "Doctorado"
titulo_en = "PhD"
centro = "Universidad de Alicante"
centro_en = "University of Alicante"
inicio = "2026"
fin = ""

[[idiomas]]
nombre = "Inglés"
nombre_en = "English"
nivel = "C1"
nivel_en = "C1"
""", encoding="utf-8")
    out = tmp_path / "tr"
    err = generar.generar(d, out)
    assert not err.fallos and not [a for a in err.avisos if "_en" in a]
    es = (out / "index.html").read_text(encoding="utf-8")
    en = (out / "en" / "index.html").read_text(encoding="utf-8")
    assert 'id="trayectoria"' in es and ">Trayectoria</a>" in es and "2026 – actualidad" in es
    assert ">Background</a>" in en and "MSc in Automation and Robotics" in en and "2026 – present" in en
    assert "Máster" not in en


def test_cv_sin_datos_personales(tmp_path):
    cv = pytest.importorskip("cv")
    try:
        cv.chrome()
    except SystemExit:
        pytest.skip("sin Chrome para imprimir el CV")
    d = copia(tmp_path)
    (d / "perfil.toml").write_text((d / "perfil.toml").read_text(encoding="utf-8") + """
[[idiomas]]
nombre = "Inglés"
nombre_en = "English"
nivel = "C1"
nivel_en = "C1"
""", encoding="utf-8")
    assert cv.generar_cv(d) == []
    for n in ("cv.pdf", "cv-en.pdf"):
        assert (d / n).is_file()
    # y si se cuela un dato personal, la comprobación lo detecta
    t = (d / "perfil.toml").read_text(encoding="utf-8").replace('correo = "nombre@ua.es"', 'correo = "alguien@gmail.com"')
    (d / "perfil.toml").write_text(t, encoding="utf-8")
    assert any("dato personal" in f for f in cv.generar_cv(d))


def test_icono_vista_previa_y_material(tmp_path):
    d = copia(tmp_path)
    from PIL import Image
    Image.new("RGB", (1200, 630), "white").save(d / "tarjeta.png")
    (d / "material").mkdir()
    (d / "material" / "laminas.pdf").write_bytes(b"%PDF-1.4 ejemplo")
    perfil = (d / "perfil.toml").read_text(encoding="utf-8")
    perfil = 'tarjeta = "tarjeta.png"\n' + perfil
    perfil = perfil.replace('enlaces = [{texto = "Ver", texto_en = "Watch", url = "#"}]',
                            'enlaces = [{texto = "Láminas", texto_en = "Slides", url = "material/laminas.pdf"}]')
    (d / "perfil.toml").write_text(perfil, encoding="utf-8")
    out = tmp_path / "s"
    assert not generar.generar(d, out).fallos
    es = (out / "index.html").read_text(encoding="utf-8")
    en = (out / "en" / "index.html").read_text(encoding="utf-8")
    assert (out / "favicon.svg").is_file() and 'href="./favicon.svg"' in es and 'href="../favicon.svg"' in en
    assert '<meta property="og:image" content="https://ejemplo.github.io/tarjeta.png">' in es
    assert 'property="og:url" content="https://ejemplo.github.io/en/"' in en
    assert 'href="material/laminas.pdf"' in es and 'href="../material/laminas.pdf"' in en
    assert (out / "material" / "laminas.pdf").is_file() and (out / "tarjeta.png").is_file()


def test_titulo_de_la_seccion_de_videos(tmp_path):
    d = copia(tmp_path)
    cabecera = 'titulo_videos = "Charlas"\ntitulo_videos_en = "Talks"\n'
    (d / "perfil.toml").write_text(cabecera + (d / "perfil.toml").read_text(encoding="utf-8"), encoding="utf-8")
    out = tmp_path / "s"
    assert not generar.generar(d, out).fallos
    es = (out / "index.html").read_text(encoding="utf-8")
    en = (out / "en" / "index.html").read_text(encoding="utf-8")
    assert "Charlas</h2>" in es and ">Charlas</a>" in es and "Vídeos y charlas" not in es
    assert "Talks</h2>" in en and "Videos and talks" not in en
    assert ">Diapositivas<" in (out / "publicaciones" / "barbera2026congreso" / "index.html").read_text(encoding="utf-8")


def test_tema_oscuro_segun_el_sistema(sitio):
    import re as _re
    css = (sitio / "estilo.css").read_text(encoding="utf-8")
    claro = css.split("@media (prefers-color-scheme:dark)")[0]
    oscuro = css.split("@media (prefers-color-scheme:dark)")[1].split("}")[0]
    tokens = set(_re.findall(r"--([a-z-]+):#", claro))
    redefinidos = set(_re.findall(r"--([a-z-]+):#", oscuro))
    # todos los colores que cambian de tema están redefinidos (salvo los que se quedan igual a propósito)
    assert tokens - redefinidos <= {"sobre-rojo", "fondo-figura"}, tokens - redefinidos
    assert "color-scheme:dark" in oscuro
    # fuera de las variables no quedan colores escritos a mano, salvo dentro de :root
    cuerpo = _re.sub(r":root\{.*?\}", "", css, flags=_re.S)
    assert not _re.findall(r"#[0-9a-fA-F]{3,6}", cuerpo)
    assert '<meta name="color-scheme" content="light dark">' in (sitio / "index.html").read_text(encoding="utf-8")


def perfil_con(tmp_path, cambiar):
    d = copia(tmp_path)
    t = (d / "perfil.toml").read_text(encoding="utf-8")
    nuevo = cambiar(t)
    assert nuevo != t
    (d / "perfil.toml").write_text(nuevo, encoding="utf-8")
    return d


def test_proyecto_con_pagina_propia(sitio):
    """Con «clave», la tarjeta lleva a una página del proyecto en cada idioma, y esta al repositorio."""
    for portada, pag, volver in ((sitio / "index.html", sitio / "proyectos/nombre-del-proyecto/index.html", "Todos los proyectos"),
                                 (sitio / "en/index.html", sitio / "en/projects/nombre-del-proyecto/index.html", "All projects")):
        html = portada.read_text(encoding="utf-8")
        carpeta = pag.parent.relative_to(sitio).as_posix() + "/"
        assert len(re.findall(rf'href="(?:\.\./)*{carpeta}"', html)) == 2   # la imagen y el título
        assert "Simulador propio</h4>" in html or "In-house simulator</h4>" in html   # sin clave, sin enlace
        p = pag.read_text(encoding="utf-8")
        assert volver in p and '#proyectos"' in p
        # figuras numeradas de corrido: la principal, la galería, la de la sección y la gráfica
        assert re.findall(r"<b>Fig\. (\d)</b>", p) == ["1", "2", "3", "4"] and p.count("<figure") == 4
        assert p.index('<figure class="principal">') < p.index('class="cifras"') < p.index('class="galeria g1"') < p.index("<section")
        assert p.count('<div class="cifra">') == 2 and "490 m" in p
        assert p.count('<div class="dato">') == 2 and "Apache-2.0" in p and 'class="ficha"' in p
        assert '<div class="botones"><a class="pdf" href="#">' in p
        # tres secciones numeradas; la primera, con texto y tabla; la tercera, con texto y gráfica lado a lado
        assert p.count("<section") == 3 and all(f'<span class="n">0{i}</span>' in p for i in (1, 2, 3))
        assert p.count('<div class="bloque lado">') == 1 and p.count("<table>") == 1 and p.count("<svg") == 1
        assert p.count('<th scope="col">') == 3 and p.count('<th scope="row">') == 2 and p.count("<td>") == 4
        assert "citation_title" not in p                        # no es un artículo
        for ref in analizar(pag).refs:                          # sus imágenes y la hoja de estilo existen
            if not re.match(r"(https?:|mailto:|#)", ref) and not ref.split("#")[0].endswith("/"):
                assert (pag.parent / ref).resolve().is_file(), ref
    sin_guiones = {ord("\u00ad"): None}   # el texto justificado lleva guiones blandos
    es = (sitio / "proyectos/nombre-del-proyecto/index.html").read_text(encoding="utf-8").translate(sin_guiones)
    en = (sitio / "en/projects/nombre-del-proyecto/index.html").read_text(encoding="utf-8").translate(sin_guiones)
    assert "Código abierto" in es and "Open source" in en and "First paragraph" in en and "Primer párrafo" in es
    assert "0,26 s" in es and "0.26 s" in en and "0,26 s" not in en
    assert '<th scope="row">Completo</th><td>5,9 GB</td>' in es and '<th scope="row">Full</th><td>5.9 GB</td>' in en
    assert "Resultados</h2>" in es and "Results</h2>" in en
    assert 'hreflang="en" href="https://ejemplo.github.io/en/projects/nombre-del-proyecto/"' in es
    mapa = (sitio / "sitemap.xml").read_text(encoding="utf-8")
    assert "/proyectos/nombre-del-proyecto/" in mapa and "/en/projects/nombre-del-proyecto/" in mapa
    assert len(list((sitio / "proyectos").iterdir())) == 1


def test_proyecto_mal_definido_para(tmp_path):
    casos = [
        (lambda t: t.replace('clave = "nombre-del-proyecto"', 'clave = "con espacios"'), "solo puede tener letras"),
        (lambda t: t.replace("img/proyecto2.png\", pie = \"Qué", "img/no-existe.png\", pie = \"Qué"), "no existe la figura"),
        (lambda t: t.replace("img/proyecto2.png\", pie = \"Una figura", "img/no-existe.png\", pie = \"Una figura"), "no existe la figura"),
        (lambda t: t.replace('titulo = "Simulador propio"', 'titulo = "Simulador propio"\nclave = "nombre-del-proyecto"\ntexto = "x"'),
         "repetida"),
        (lambda t: t.replace('titulo = "Simulador propio"', 'titulo = "Simulador propio"\ntexto = "x"'), "pero no clave"),
        (lambda t: t.replace('titulo = "Simulador propio"', 'titulo = "Simulador propio"\nclave = "simulador"'), "le falta titulo o texto"),
        (lambda t: t.replace('["Reducido", "2,0 GB", "0,45 s"]', '["Reducido", "2,0 GB"]'), "deben tener 3 celdas"),
        (lambda t: t.replace(', ["Reduced", "2.0 GB", "0.45 s"]', ""), "las mismas filas y columnas"),
        (lambda t: t.replace('titulo = "Resultados"\n', ""), "le falta titulo"),
    ]
    for i, (cambiar, mensaje) in enumerate(casos):
        base = tmp_path / str(i)
        base.mkdir()
        falla_con(base, perfil_con(base, cambiar), mensaje)


def test_graficas_y_fichas_del_proyecto(sitio):
    """Cabecera con titular y entradilla, gráfica dibujada con los datos y fichas numeradas, en los dos idiomas."""
    es = (sitio / "proyectos/nombre-del-proyecto/index.html").read_text(encoding="utf-8")
    en = (sitio / "en/projects/nombre-del-proyecto/index.html").read_text(encoding="utf-8")
    for p, titular, entr, unidad, cat in ((es, "Un titular corto, en dos líneas.", "La entradilla", "imágenes por segundo", "Rápido"),
                                          (en, "A short headline, on two lines.", "The standfirst", "frames per second", "Fast")):
        assert f"<h2>{titular}</h2>" in p and f'<p class="entr">{entr}' in p
        svg = p[p.index("<svg"):p.index("</svg>")]
        assert unidad in svg and f">{cat}</text>" in svg
        assert svg.count('class="b-r"') == 1 and ">54</text>" in svg            # el valor destacado, en rojo
        assert not re.search(r"#[0-9a-fA-F]{3,6}", svg)                       # colores de la hoja: siguen el tema
        assert '<span class="fi-n">3.1</span>' in p and '<span class="fi-n">3.2</span>' in p
        assert p.count('class="fi prov"') == 1
    assert ">1,5</text>" in es and ">1.5</text>" in en                         # la coma o el punto de cada idioma
    assert "0,4\u00a0%" in es and "0.4\u00a0%" in en                           # el número no se separa de su unidad


SECCION_REPARTO = """[[proyectos.secciones]]
titulo = "Reparto"
titulo_en = "Layout"
texto = "Texto."
texto_en = "Text."
%s
fondo = true
franja = {imagen = "img/proyecto2.png", pie = "Franja.", pie_en = "Strip.", proporcion = "32/9"}
figuras = [
  {imagen = "img/proyecto2.png", pie = "Una.", pie_en = "One.", marcas = [{n = "1.1", x = 10, y = 20}]},
  {imagen = "img/proyecto2.png", pie = "Dos.", pie_en = "Two."},
]
fichas = [{titulo = "A", titulo_en = "A", texto = "a", texto_en = "a"}, {titulo = "B", titulo_en = "B", texto = "b", texto_en = "b"}]

[[proyectos.secciones]]
"""


@pytest.mark.parametrize("disp, clase", [("figuras", 'class="figs"'), ("lista", 'class="bloque mitad"'),
                                         ("filas", 'class="fichas filas"'), ("destacada", 'class="fichas destacada"')])
def test_reparto_de_las_secciones(tmp_path, disp, clase):
    """Cada reparto coloca una sola vez el texto, las figuras, las fichas y la franja, numeradas de corrido."""
    d = perfil_con(tmp_path, lambda t: t.replace("[[proyectos.secciones]]\n", SECCION_REPARTO % f'disposicion = "{disp}"', 1))
    err = generar.generar(d, tmp_path / "sitio")
    assert not err.fallos, err.fallos
    p = (tmp_path / "sitio/proyectos/nombre-del-proyecto/index.html").read_text(encoding="utf-8")
    assert p.count(clase) == 1 and p.count('class="zona"') == 1 and p.count('class="marca"') == 1
    assert p.count('<span class="fi-n">1.') == 2 and p.count("Una.</figcaption>") == 1 and p.count("<p>Texto.</p>") == 1
    assert p.index('id="s1"') < p.index('class="franja"') < p.index('id="s2"')
    nums = [int(n) for n in re.findall(r"<b>Fig\. (\d+)</b>", p)]
    assert nums == list(range(1, len(nums) + 1)) and p.count("<figure") == len(nums) == 7


def test_reparto_mal_definido_para(tmp_path):
    for i, (valor, mensaje) in enumerate((("tarta", "no existe"), ("grafica", "necesita texto y graficas"))):
        base = tmp_path / str(i)
        base.mkdir()
        falla_con(base, perfil_con(base, lambda t: t.replace(
            "[[proyectos.secciones]]\n", SECCION_REPARTO % f'disposicion = "{valor}"', 1)), mensaje)


def test_texto_del_proyecto_con_guiones_blandos():
    pytest.importorskip("pyphen")
    h = generar.partir("La simulación <em>reaprovecha</em> &amp; corre", "es")
    assert "si\u00admu\u00adla\u00adción" in h and "<em>" in h and "&amp;" in h
    assert "\u00ad" not in generar.partir("<a href=\"https://ejemplo\">x</a>", "es")


def test_grafica_mal_definida_para(tmp_path):
    casos = [
        (lambda t: t.replace('valores = [2, 54]', 'valores = [2]'), "2 valores numéricos"),
        (lambda t: t.replace('tipo = "barras"', 'tipo = "tarta"'), "necesita tipo"),
        (lambda t: t.replace('destacado = [1, 0]', 'destacado = [5, 0]'), "destacado debe ser"),
        (lambda t: t.replace('categorias_en = ["Slow", "Fast"]', 'categorias_en = ["Slow"]'), "categorias_en debe tener 2"),
        (lambda t: t.replace('titulo = "Sin referencia", titulo_en = "No reference", ', ''), "le falta titulo o texto"),
    ]
    for cambiar, mensaje in casos:
        d = perfil_con(tmp_path / mensaje[:6].replace(" ", "_"), cambiar)
        err = generar.generar(d, tmp_path / "sitio")
        assert any(mensaje in f for f in err.fallos), (mensaje, err.fallos)
