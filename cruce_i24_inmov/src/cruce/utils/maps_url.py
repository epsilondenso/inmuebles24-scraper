"""Extracción de coordenadas y direcciones de URLs de Google Maps."""

import re
from urllib.parse import parse_qs, unquote_plus, urlparse

import pandas as pd

MAPS_RE = re.compile(r"(google\.[a-z.]+/maps|maps\.google|goo\.gl)", re.I)

_NUM = r"(-?\d{1,3}\.\d+)"
# En orden de preferencia: pin del lugar, centro del mapa, coordenadas como consulta.
_PATRONES_COORD = [
    re.compile(r"!3d" + _NUM + r"!4d" + _NUM),
    re.compile(r"@" + _NUM + r"," + _NUM),
    re.compile(r"[?&](?:q|query|ll|destination)=" + _NUM + r"\s*,\s*" + _NUM),
]


def en_mexico(lat: float, lon: float) -> bool:
    return 14 <= lat <= 33 and -119 <= lon <= -86


def buscar_url_maps(fila: pd.Series) -> str | None:
    """Primera celda de la fila que contiene una URL de Maps (útil cuando las columnas están desalineadas)."""
    return next((v for v in fila.values if isinstance(v, str) and MAPS_RE.search(v)), None)


def coords_de_url(url) -> tuple[float, float] | None:
    if not isinstance(url, str):
        return None
    s = unquote_plus(url)
    for patron in _PATRONES_COORD:
        m = patron.search(s)
        if m:
            lat, lon = float(m.group(1)), float(m.group(2))
            if en_mexico(lat, lon):
                return lat, lon
    return None


def direccion_de_url(url) -> str | None:
    """Texto de dirección de la URL: parámetro ``query``/``q`` o el nombre en ``/place/<nombre>``."""
    if not isinstance(url, str):
        return None
    p = urlparse(url if "//" in url else "https://" + url)
    q = parse_qs(p.query)
    texto = (q.get("query") or q.get("q") or [None])[0]
    if texto is None:
        m = re.search(r"/place/([^/@]+)", p.path)
        texto = unquote_plus(m.group(1)) if m else None
    return re.sub(r"\s+", " ", texto).strip() if texto else None
