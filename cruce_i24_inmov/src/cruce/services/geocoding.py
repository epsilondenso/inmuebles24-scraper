"""Geocodificación de direcciones con Nominatim (OpenStreetMap), con caché en disco."""

import json
import logging
import time
from pathlib import Path

import requests

from cruce.utils.texto import valor_limpio

log = logging.getLogger(__name__)

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"


class NominatimGeocoder:
    """Cliente de Nominatim que respeta su límite de 1 consulta/s y guarda las respuestas en un JSON.

    La caché guarda también las consultas sin resultado (``null``) para no repetirlas.
    Con ``offline=True`` nunca consulta la red: lo que no está en caché se trata como sin resultado.
    """

    def __init__(self, cache_path: Path | str, user_agent: str = "cruce-inventario-ventas/1.0",
                 pausa_s: float = 1.1, reintentos: int = 3, timeout_s: float = 30, offline: bool = False):
        self.cache_path = Path(cache_path)
        self.offline = offline
        self.pausa_s = pausa_s
        self.reintentos = reintentos
        self.timeout_s = timeout_s
        self.session = requests.Session()
        self.session.headers["User-Agent"] = user_agent
        self.cache: dict[str, dict | None] = {}
        if self.cache_path.exists():
            self.cache = json.loads(self.cache_path.read_text(encoding="utf-8"))
        log.info("Caché de Nominatim: %d consultas en %s", len(self.cache), self.cache_path)

    def _guardar_cache(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps(self.cache, ensure_ascii=False), encoding="utf-8")

    def buscar(self, consulta: str) -> tuple[float, float] | None:
        if consulta not in self.cache:
            if self.offline:
                return None
            self.cache[consulta] = self._consultar(consulta)
            self._guardar_cache()
        res = self.cache[consulta]
        return (float(res["lat"]), float(res["lon"])) if res else None

    def _consultar(self, consulta: str) -> dict | None:
        params = {"q": consulta, "format": "json", "limit": 1, "countrycodes": "mx"}
        for intento in range(1, self.reintentos + 1):
            try:
                resp = self.session.get(NOMINATIM_URL, params=params, timeout=self.timeout_s)
                time.sleep(self.pausa_s)
                if resp.status_code == 200:
                    res = resp.json()
                    return res[0] if res else None
                log.warning("Nominatim respondió %s (intento %d) para %r", resp.status_code, intento, consulta)
            except requests.RequestException as e:
                log.warning("Error consultando Nominatim (intento %d): %s", intento, e)
                time.sleep(5)
        return None

    def geocodificar_direccion(self, calle: str | None, colonia: str | None, municipio: str | None,
                               estado: str | None) -> tuple[float, float, str] | None:
        """Prueba consultas de más a menos precisas y devuelve ``(lat, lon, nivel)``.

        ``nivel`` es ``calle``, ``colonia`` o ``municipio`` según la consulta que tuvo resultado.
        """
        calle, colonia, municipio, estado = map(valor_limpio, (calle, colonia, municipio, estado))
        candidatos = []
        if calle:
            candidatos += [("calle", [calle, colonia, municipio, estado]), ("calle", [calle, municipio, estado])]
        if colonia:
            candidatos.append(("colonia", [colonia, municipio, estado]))
        if municipio:
            candidatos.append(("municipio", [municipio, estado]))

        for nivel, partes in candidatos:
            consulta = ", ".join(p for p in [*partes, "México"] if p)
            coords = self.buscar(consulta)
            if coords:
                return *coords, nivel
        return None
