"""Normalización y comparación de direcciones."""

import re
import unicodedata
from difflib import SequenceMatcher

# Palabras que no distinguen una calle de otra (tipos de vialidad, artículos, títulos).
STOPWORDS = {
    "av", "avenida", "calle", "c", "cda", "cerrada", "priv", "privada", "blvd", "boulevard", "bulevar", "calz",
    "calzada", "prol", "prolongacion", "circuito", "cto", "paseo", "camino", "carretera", "and", "andador",
    "de", "del", "la", "las", "los", "el", "y", "no", "num", "numero", "gral", "general", "lic", "ing",
    "dr", "sn", "s", "n", "mexico", "colonia", "col",
}

# Primera palabra que introduce datos de la unidad (lote, depto, interior...) o de la colonia/CP.
_UNIDAD_RE = re.compile(
    r"\s*\b(lote|lt|mza|manzana|depto|dpto|departamento|int|interior|casa|modulo|edificio|torre|"
    r"cond|condominio|fraccion|ubicacion|predio|etapa|col|colonia|cp|c\.p|seccion|local|unidad|vivienda)\b\.?.*$",
    re.I,
)
_VACIOS = {"", "—", "-", "nan", "none"}


def quitar_acentos(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def normalizar(s) -> str:
    """Minúsculas, sin acentos y sólo caracteres alfanuméricos separados por un espacio."""
    s = quitar_acentos(str(s)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def valor_limpio(s) -> str | None:
    """Devuelve el texto sin espacios extremos, o None si está vacío o es un marcador ('—')."""
    if not isinstance(s, str):
        return None
    s = s.strip()
    return None if s.lower() in _VACIOS else s


def limpiar_calle(texto) -> str | None:
    """Calle y número: primer segmento de la dirección, sin datos de unidad (lote, depto, ...)."""
    texto = valor_limpio(texto)
    if texto is None:
        return None
    calle = re.sub(r"^\s*\*\s*", "", texto.split(",")[0])
    calle = re.sub(r"\b(no|num|número|numero)\.?\s*(?=\d)", "", calle, flags=re.I).replace("#", " ")
    # NFKD conserva la longitud en texto español, así que la posición vale para la cadena original.
    m = _UNIDAD_RE.search(quitar_acentos(calle))
    if m and m.start() > 3:
        calle = calle[: m.start()]
    calle = re.sub(r"\s+", " ", calle).strip(" .-")
    return calle or None


def tokens_calle(s) -> list[str]:
    """Palabras significativas del nombre de la calle (sin números ni stopwords)."""
    return [t for t in normalizar(s).split() if t not in STOPWORDS and not t.isdigit() and len(t) > 1]


def numeros(s) -> set[str]:
    return set(re.findall(r"\d+", normalizar(s)))


def numeros_primer_segmento(s) -> set[str]:
    """Números del primer segmento de una dirección (número exterior, y también interiores o lotes)."""
    return numeros(str(s).split(",")[0]) if valor_limpio(s) else set()


def similitud_tokens(tokens: list[str], otros: set[str], umbral_letras: float = 0.85) -> float:
    """Fracción de ``tokens`` presentes en ``otros``, tolerando erratas en palabras de más de 3 letras."""
    if not tokens or not otros:
        return 0.0
    aciertos = sum(
        any(t == u or (len(t) > 3 and SequenceMatcher(None, t, u).ratio() >= umbral_letras) for u in otros)
        for t in tokens
    )
    return aciertos / len(tokens)
