"""Lector de BibTeX mínimo y sin dependencias para el generador de la web.

Admite lo que hace falta en un .bib propio: @tipo{clave, campo = {valor} | "valor" | 2027, ...},
llaves anidadas, comentarios con % y @comment. Convierte los acentos de LaTeX más comunes
(\\'a, \\~n, {\\"u}, \\c{c}...) a UTF-8. Lo más sencillo es escribir el .bib ya en UTF-8.
"""
from __future__ import annotations

import re
import unicodedata

_ACENTOS = {"'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303", "=": "\u0304",
            ".": "\u0307", "u": "\u0306", "v": "\u030c", "H": "\u030b", "c": "\u0327", "k": "\u0328"}
_SIMBOLOS = {r"\ss": "ß", r"\o": "ø", r"\O": "Ø", r"\aa": "å", r"\AA": "Å", r"\ae": "æ", r"\l": "ł",
             r"\L": "Ł", r"\i": "ı", r"\&": "&", r"\%": "%", r"\_": "_", r"\#": "#", r"\$": "$"}


class ErrorBib(ValueError):
    pass


def latex_a_texto(s: str) -> str:
    """Pasa los acentos y símbolos habituales de LaTeX a texto y quita las llaves de protección."""
    def acento(m):
        letra = m.group(2) or m.group(3)
        letra = {"\\i": "i", "\\j": "j"}.get(letra, letra)
        return unicodedata.normalize("NFC", letra + _ACENTOS[m.group(1)])
    s = re.sub(r"\\([\'`^\"~=.])\s*(?:\{(\\?[A-Za-z])\}|(\\?[A-Za-z]))", acento, s)
    s = re.sub(r"\\([uvHck])\s*(?:\{(\\?[A-Za-z])\}|\s(\\?[A-Za-z]))", acento, s)
    for k, v in sorted(_SIMBOLOS.items(), key=lambda kv: -len(kv[0])):
        cola = r"(?![A-Za-z])\s?" if k[1:].isalpha() else ""   # \ss come el espacio; \& no
        s = re.sub(re.escape(k) + cola, v, s)
    s = s.replace("---", "—").replace("--", "–").replace("~", "\u00a0")
    s = s.replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", s).strip()


def _valor(texto: str, i: int) -> tuple[str, int]:
    """Lee un valor desde la posición i: {…}, "…" o una palabra/número. Devuelve (valor, nueva i)."""
    n = len(texto)
    if texto[i] == "{":
        prof, j = 0, i
        while j < n:
            c = texto[j]
            if c == "{":
                prof += 1
            elif c == "}":
                prof -= 1
                if prof == 0:
                    return texto[i + 1:j], j + 1
            j += 1
        raise ErrorBib("llave sin cerrar")
    if texto[i] == '"':
        prof, j = 0, i + 1
        while j < n:
            c = texto[j]
            if c == "{":
                prof += 1
            elif c == "}":
                prof -= 1
            elif c == '"' and prof == 0:
                return texto[i + 1:j], j + 1
            j += 1
        raise ErrorBib("comillas sin cerrar")
    m = re.match(r"[^,}\s]+", texto[i:])
    if not m:
        raise ErrorBib("valor vacío")
    return m.group(0), i + m.end()


def leer(texto: str) -> list[dict]:
    """Devuelve una lista de entradas: {'tipo', 'clave', 'campos': {nombre: valor crudo}}."""
    texto = re.sub(r"(?m)^\s*%.*$", "", texto)
    entradas, i = [], 0
    while True:
        m = re.compile(r"@\s*([A-Za-z]+)\s*([{(])").search(texto, i)
        if not m:
            break
        tipo = m.group(1).lower()
        i = m.end()
        if tipo in ("comment", "preamble", "string"):
            _, i = _valor(texto, m.start(2))
            continue
        mc = re.compile(r"\s*([^,\s]+)\s*,").match(texto, i)
        if not mc:
            raise ErrorBib(f"entrada @{tipo} sin clave cerca de la posición {i}")
        clave, i, campos = mc.group(1), mc.end(), {}
        while True:
            mf = re.compile(r"\s*([A-Za-z][\w-]*)\s*=\s*").match(texto, i)
            if not mf:
                mfin = re.compile(r"\s*[})]").match(texto, i)
                if mfin:
                    i = mfin.end()
                    break
                raise ErrorBib(f"{clave}: campo mal formado cerca de «{texto[i:i + 30].strip()}»")
            nombre = mf.group(1).lower()
            valor, i = _valor(texto, mf.end())
            campos[nombre] = valor.strip()
            msep = re.compile(r"\s*,").match(texto, i)
            if msep:
                i = msep.end()
        entradas.append({"tipo": tipo, "clave": clave, "campos": campos})
    return entradas


def autores(campo: str) -> list[tuple[str, str]]:
    """Separa «Apellidos, Nombre and …» en [(apellidos, nombre)]. Sin coma: la última palabra es el apellido."""
    out = []
    for a in re.split(r"\s+and\s+", campo.strip()):
        a = latex_a_texto(a)
        if not a:
            continue
        if "," in a:
            ap, nom = [x.strip() for x in a.split(",", 1)]
        else:
            partes = a.split()
            ap, nom = partes[-1], " ".join(partes[:-1])
        out.append((ap, nom))
    return out
