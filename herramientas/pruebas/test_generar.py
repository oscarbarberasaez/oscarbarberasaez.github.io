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


def test_una_pagina_por_trabajo(sitio):
    claves = {e["clave"] for e in entradas()}
    paginas = {p.parent.name for p in (sitio / "publicaciones").glob("*/index.html")}
    assert paginas == claves
    portada = (sitio / "index.html").read_text(encoding="utf-8")
    assert portada.count('<article class="pub') == len(claves)


def test_etiquetas_de_google_scholar(sitio):
    for e in entradas():
        d = sitio / "publicaciones" / e["clave"]
        metas = analizar(d / "index.html").metas
        nombres = [n for n, _ in metas]
        assert nombres.count("citation_title") == 1
        assert nombres.count("citation_author") == len(bib.autores(e["campos"]["author"]))
        assert "citation_publication_date" in nombres
        pdf = [c for n, c in metas if n == "citation_pdf_url"]
        if "pdf" in e["campos"]:
            # el PDF va en la misma carpeta que la página, como pide Google Scholar
            assert pdf == [f"https://ejemplo.github.io/publicaciones/{e['clave']}/{e['clave']}.pdf"]
            assert (d / f"{e['clave']}.pdf").is_file()
        else:
            assert pdf == []


def test_resumen_visible_y_json_ld(sitio):
    for e in entradas():
        pag = sitio / "publicaciones" / e["clave"] / "index.html"
        texto = pag.read_text(encoding="utf-8")
        resumen = bib.latex_a_texto(e["campos"]["resumen"])
        assert f'<p class="abstract">{generar.e(resumen)}</p>' in texto
        ld = json.loads(analizar(pag).ld[0])
        assert ld["@type"] == "ScholarlyArticle" and ld["headline"]


def test_oscar_en_negrita_en_cada_trabajo(sitio):
    portada = (sitio / "index.html").read_text(encoding="utf-8")
    autores = re.findall(r'<p class="autores">(.*?)</p>', portada)
    assert len(autores) == len(entradas())
    assert all("<b>Oscar Barberá Sáez</b>" in a or "<b>O. Barberá Sáez</b>" in a for a in autores)


def test_el_nombre_aparece_una_vez_fuera_de_las_listas_de_autores(sitio):
    portada = (sitio / "index.html").read_text(encoding="utf-8")
    sin_autores = re.sub(r'<p class="autores">.*?</p>', "", portada)
    sin_autores = re.sub(r'<pre class="bib".*?</pre>', "", sin_autores, flags=re.S)
    cuerpo = sin_autores.split("<body>", 1)[1]
    assert cuerpo.count("Oscar Barberá Sáez") == 1   # la cabecera


def test_sin_restos_de_latex(sitio):
    portada = (sitio / "index.html").read_text(encoding="utf-8")
    visible = re.sub(r"<(script|style|pre)[^>]*>.*?</\1>", "", portada, flags=re.S)
    visible = re.sub(r"<[^>]+>", "", visible)
    assert "\\" not in visible and "{" not in visible


def test_bibtex_sin_campos_propios(sitio):
    for e in entradas():
        t = (sitio / "publicaciones" / e["clave"] / f"{e['clave']}.bib").read_text(encoding="utf-8")
        for propio in ("resumen", "llano", "pdf", "miniatura", "destacada", "codigo"):
            assert not re.search(rf"^\s*{propio}\s*=", t, re.M), (e["clave"], propio)
        assert bib.leer(t)[0]["clave"] == e["clave"]   # el .bib exportado se vuelve a leer


def test_todos_los_enlaces_internos_existen(sitio):
    for pag in [sitio / "index.html", *sitio.glob("publicaciones/*/index.html")]:
        for ref in analizar(pag).refs:
            if re.match(r"(https?:|mailto:|#)", ref) or ref == "cv.pdf":
                continue
            destino = (pag.parent / ref.split("#")[0]).resolve()
            if destino.is_dir():
                destino = destino / "index.html"
            assert destino.exists(), f"{pag.relative_to(sitio)} → {ref}"


def test_sitemap_y_robots(sitio):
    mapa = (sitio / "sitemap.xml").read_text(encoding="utf-8")
    assert mapa.count("<loc>") == 1 + len(entradas())
    assert "Sitemap: https://ejemplo.github.io/sitemap.xml" in (sitio / "robots.txt").read_text(encoding="utf-8")
    assert (sitio / ".nojekyll").exists()


def test_filtros_cuadran(sitio):
    portada = (sitio / "index.html").read_text(encoding="utf-8")
    cuentas = dict(re.findall(r'data-f="(\w+)"[^>]*>[^<]+<sup>(\d+)</sup>', portada))
    total = int(cuentas.pop("todas"))
    assert total == len(entradas()) == sum(int(v) for v in cuentas.values())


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
    for pag in [out / "index.html", *out.glob("publicaciones/*/index.html")]:
        for ref in analizar(pag).refs:
            if re.match(r"(https?:|mailto:|#)", ref) or ref == "cv.pdf":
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
    assert '<h1 class="largo">' in (out / "publicaciones" / "largo" / "index.html").read_text(encoding="utf-8")
