"""Gráficas de las páginas de proyecto, en SVG dibujado aquí a partir de los datos de perfil.toml.

Estilo de la marca: sin caja ni leyenda dentro del dibujo; el eje de los valores, negro y grueso, y la
rejilla, fina; cada serie se nombra donde acaba; la serie o el valor que importa, en rojo; lo demás, en
tinta o en gris. Los colores salen de las variables de estilo.css (clases), así siguen el tema oscuro.

Dos tipos:
- «barras»: barras horizontales por categoría, una por serie (agrupadas si hay varias).
- «lineas»: una línea por serie sobre categorías en el eje horizontal.
"""
from __future__ import annotations

import html
import math

e = html.escape
ANCHO = 640   # ancho del dibujo en px de pantalla; la página lo ajusta a su hueco (clave «_ancho»)


def numero(x: float, lang: str, dec: int | None) -> str:
    """Número con la coma o el punto decimal de cada idioma; sin `dec`, con los decimales que tenga."""
    s = f"{x:g}" if dec is None else f"{x:.{dec}f}"
    return s.replace(".", ",") if lang == "es" else s


def paso_bonito(maximo: float, marcas: int = 4) -> float:
    """Paso de la rejilla: 1, 2, 2,5 o 5 por una potencia de diez, para unas `marcas` divisiones."""
    bruto = maximo / marcas
    base = 10 ** math.floor(math.log10(bruto))
    for m in (1, 2, 2.5, 5, 10):
        if m * base >= bruto:
            return m * base
    return 10 * base


def decimales_de(paso: float) -> int:
    return max(0, -math.floor(math.log10(paso) + 1e-9) + (1 if round(paso / 10 ** math.floor(math.log10(paso)), 3) == 2.5 else 0))


def texto(x: float, y: float, s: str, clase: str = "t", ancla: str = "start", tam: float = 12.5, peso: int = 700,
          extra: str = "") -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" class="{clase}" text-anchor="{ancla}" font-size="{tam}" '
            f'font-weight="{peso}"{extra}>{e(s)}</text>')


def ancho_texto(s: str, tam: float) -> float:
    """Ancho aproximado en Archivo seminegra (para reservar sitio a las etiquetas)."""
    return len(s) * tam * 0.56


def leyenda(series: list[dict], y: float, x0: float) -> str:
    out, x = [], x0
    for i, s in enumerate(series):
        clase = "b-r" if s.get("rojo") else f"b-{min(i, 1)}"
        out.append(f'<rect x="{x:.1f}" y="{y - 9:.1f}" width="10" height="10" class="{clase}"/>')
        out.append(texto(x + 15, y, s["nombre"], "t", tam=12.5, peso=600))
        x += 15 + ancho_texto(s["nombre"], 12.5) + 26
    return "".join(out)


def barras(g: dict, lang: str) -> str:
    """g: categorias, subtitulos (opcional), series [{nombre, valores}], destacado [categoría, serie] (opcional),
    maximo (opcional), decimales, unidad (texto bajo el eje)."""
    W = g.get("_ancho", ANCHO)
    cats, series = g["categorias"], g["series"]
    subs = g.get("subtitulos") or [""] * len(cats)
    dec = g.get("decimales")
    dest = tuple(g["destacado"]) if g.get("destacado") is not None else None
    varias = len(series) > 1
    alto_b = 15 if varias else 24
    sep_b = 4
    sep_g = 20 if varias else 18
    tam_cat = 13.5
    izq = 12 + max(max(ancho_texto(c, tam_cat) for c in cats), max((ancho_texto(s, 12) * 0.9 for s in subs), default=0))
    izq = min(max(izq, 90), 250)
    der = 64
    arriba = 34 if varias else 8
    maximo = g.get("maximo") or max(v for s in series for v in s["valores"]) * 1.08
    paso = paso_bonito(maximo)
    maximo = math.ceil(maximo / paso - 1e-9) * paso
    ancho_util = W - izq - der

    def xv(v: float) -> float:
        return izq + ancho_util * v / maximo

    alto_grupo = len(series) * alto_b + (len(series) - 1) * sep_b
    alto_grupo = max(alto_grupo, 34 if any(subs) else 0)
    y = arriba
    cuerpo, filas_y = [], []
    for ci, c in enumerate(cats):
        y_cat = y
        filas_y.append(y)
        bloque = len(series) * alto_b + (len(series) - 1) * sep_b
        yb = y + (alto_grupo - bloque) / 2
        centro = y + alto_grupo / 2
        if subs[ci]:
            cuerpo.append(texto(izq - 12, centro - 3, c, "t", "end", tam_cat, 800))
            cuerpo.append(texto(izq - 12, centro + 13, subs[ci], "g voz", "end", 13, 400))
        else:
            cuerpo.append(texto(izq - 12, centro + 4.5, c, "t", "end", tam_cat, 800))
        for si, s in enumerate(series):
            v = s["valores"][ci]
            rojo = dest == (ci, si) or (s.get("rojo") and dest is None)
            clase = "b-r" if rojo else f"b-{min(si, 1)}"
            cuerpo.append(f'<rect x="{izq:.1f}" y="{yb:.1f}" width="{xv(v) - izq:.1f}" height="{alto_b}" class="{clase}"/>')
            etq = numero(v, lang, dec)
            if rojo:
                cuerpo.append(texto(xv(v) + 7, yb + alto_b / 2 + 6, etq, "r", tam=19 if varias else 22, peso=900))
            else:
                cuerpo.append(texto(xv(v) + 7, yb + alto_b / 2 + 4.5, etq, "t", tam=13 if varias else 15, peso=700))
            yb += alto_b + sep_b
        y = y_cat + alto_grupo + sep_g
    abajo = y - sep_g + 10
    rejilla = []
    v = 0.0
    while v <= maximo + 1e-9:
        if v > 0:
            rejilla.append(f'<line x1="{xv(v):.1f}" x2="{xv(v):.1f}" y1="{arriba - 6}" y2="{abajo}" class="rej"/>')
        rejilla.append(texto(xv(v), abajo + 18, numero(v, lang, decimales_de(paso)), "g", "middle", 11.5, 500))
        v += paso
    eje = f'<line x1="{izq}" x2="{izq}" y1="{arriba - 6}" y2="{abajo}" class="eje" stroke-width="2.5"/>'
    unidad = texto(izq + ancho_util, abajo + 38, g.get("unidad", ""), "g voz", "end", 13.5, 400) if g.get("unidad") else ""
    alto = abajo + (44 if g.get("unidad") else 26)
    ley = leyenda(series, 14, izq) if varias else ""
    return svg(W, alto, ley + "".join(rejilla) + "".join(cuerpo) + eje + unidad, g)


def lineas(g: dict, lang: str) -> str:
    """g: categorias, categorias2 (segunda línea de las marcas, opcional), series [{nombre, valores, rojo}],
    decimales, unidad (título del eje de los valores), maximo y paso del eje (opcionales)."""
    W = g.get("_ancho", ANCHO)
    cats, series = g["categorias"], g["series"]
    cats2 = g.get("categorias2") or [""] * len(cats)
    dec = g.get("decimales", 2)
    izq, der, arriba = 46, 92, 40
    alto_graf = 230
    abajo = arriba + alto_graf
    maximo = g.get("maximo") or max(v for s in series for v in s["valores"]) * 1.12
    paso = g.get("paso") or paso_bonito(maximo, 4)
    maximo = math.ceil(maximo / paso - 1e-9) * paso
    ancho_util = W - izq - der
    n = len(cats)

    def xc(i: int) -> float:
        return izq + ancho_util * (i + 0.5) / n

    def yv(v: float) -> float:
        return abajo - alto_graf * v / maximo

    out = []
    v = paso
    while v <= maximo + 1e-9:
        out.append(f'<line x1="{izq}" x2="{W - der + 20}" y1="{yv(v):.1f}" y2="{yv(v):.1f}" class="rej"/>')
        out.append(texto(izq - 8, yv(v) + 4, numero(v, lang, decimales_de(paso)), "g", "end", 11.5, 500))
        v += paso
    out.append(texto(izq - 8, abajo + 4, "0", "g", "end", 11.5, 500))
    if g.get("unidad"):
        out.append(texto(izq, arriba - 22, g["unidad"], "g voz", "start", 14, 400))
    for i, (c, c2) in enumerate(zip(cats, cats2)):
        out.append(texto(xc(i), abajo + 21, c, "t", "middle", 12.5, 800))
        if c2:
            out.append(texto(xc(i), abajo + 37, c2, "g", "middle", 11.5, 500))
    # primero las series en tinta y después la roja, encima
    orden = sorted(range(len(series)), key=lambda k: bool(series[k].get("rojo")))
    medias = [sum(s["valores"]) / n for s in series]
    y_nombre: dict[int, float] = {}                 # los nombres del final, separados 17 px aunque las series acaben juntas
    for k in sorted(range(len(series)), key=lambda k: -series[k]["valores"][-1]):
        y_nombre[k] = max(yv(series[k]["valores"][-1]), max(y_nombre.values(), default=-1e9) + 17)
    for k in orden:
        s = series[k]
        rojo = bool(s.get("rojo"))
        pts = [(xc(i), yv(v)) for i, v in enumerate(s["valores"])]
        d = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
        out.append(f'<path d="{d}" fill="none" class="{"l-r" if rojo else "l-t"}" stroke-width="{3 if rojo else 1.6}"/>')
        encima = medias[k] >= max(medias)          # la serie de arriba pone sus valores encima; las demás, debajo
        for (x, y), v in zip(pts, s["valores"]):
            if rojo:
                out.append(f'<rect x="{x - 4.5:.1f}" y="{y - 4.5:.1f}" width="9" height="9" class="b-r"/>')
            else:
                out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" class="m-t" stroke-width="1.6"/>')
            dy = -11 if encima or y + 18 > abajo - 3 else 18   # tampoco debajo si pisaría el eje
            out.append(texto(x, y + dy, numero(v, lang, dec), "r" if rojo else "t", "middle", 12.5 if rojo else 12, 700))
        x_fin, y_fin = pts[-1][0], min(y_nombre[k], abajo - 10)
        out.append(texto(x_fin + 14, y_fin + 4.5, s["nombre"], "r" if rojo else "t", "start", 13.5, 800))
    out.append(f'<line x1="{izq}" x2="{W - der + 20}" y1="{abajo}" y2="{abajo}" class="eje" stroke-width="2.5"/>')
    alto = abajo + (46 if any(cats2) else 30)
    return svg(W, alto, "".join(out), g)


def svg(W: float, alto: float, cuerpo: str, g: dict) -> str:
    resumen = "; ".join(f"{s['nombre']}: " + ", ".join(f"{c} {v}" for c, v in zip(g["categorias"], s["valores"]))
                        for s in g["series"])
    return (f'<svg viewBox="0 0 {W} {alto:.0f}" width="{W}" height="{alto:.0f}" role="img" aria-label="{e(g.get("titulo", ""))}. {e(resumen)}" '
            f'preserveAspectRatio="xMinYMin meet">{cuerpo}</svg>')


def dibujar(g: dict, lang: str) -> str:
    return barras(g, lang) if g["tipo"] == "barras" else lineas(g, lang)
