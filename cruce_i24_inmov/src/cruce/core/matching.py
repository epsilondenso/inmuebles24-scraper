"""Cruce de ventas contra el inventario normalizado."""

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from cruce.config import ReglasCruce
from cruce.utils.texto import numeros, numeros_primer_segmento, similitud_tokens, tokens_calle
from cruce.core.ventas import ColumnasVentas

log = logging.getLogger(__name__)

COLUMNA_FLAG = "en_inventario"
COLUMNAS_DETALLE = ["inv_regla", "inv_archivo", "inv_num", "inv_id_prop", "inv_direccion", "inv_fuente_coord",
                    "inv_distancia_m"]
# Coordenadas exactas; el resto (nominatim_colonia/municipio) son aproximadas.
_FUENTES_PRECISAS = {"columna", "url", "nominatim_calle"}


def haversine_m(lat1: float, lon1: float, lat2: np.ndarray, lon2: np.ndarray) -> np.ndarray:
    r = 6_371_000
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


@dataclass(frozen=True)
class Coincidencia:
    regla: str
    indice_inventario: int
    distancia_m: float
    similitud_calle: float
    mismo_numero: bool
    fuerte: bool  # misma calle y mismo número: no hace falta seguir buscando


class Cruzador:
    """Busca, para cada dirección de ventas, la propiedad del inventario que le corresponde.

    ``inventario`` es la salida de :func:`cruce.inventario.preparar_inventario(s)`.
    """

    def __init__(self, inventario: pd.DataFrame, reglas: ReglasCruce = ReglasCruce()):
        self.inventario = inventario.reset_index(drop=True)
        self.reglas = reglas
        self._lat = self.inventario["lat"].to_numpy(dtype=float)
        self._lon = self.inventario["lon"].to_numpy(dtype=float)
        self._fuente = self.inventario["fuente_coord"].to_numpy()
        self._desde_url = self._fuente == "url"
        self._tokens = [set(tokens_calle(t)) for t in self.inventario["inv_direccion"]]
        # Incluye interiores/lotes; un número sólo cuenta junto con la similitud de calle.
        self._numeros = [numeros_primer_segmento(u) | numeros_primer_segmento(c)
                         for u, c in zip(self.inventario["dir_url"], self.inventario["calle"])]

    def buscar(self, direccion: str, lat: float, lon: float) -> Coincidencia | None:
        """Mejor coincidencia: la más cercana que cumpla alguna regla, salvo que más lejos haya una con
        calle y número iguales."""
        if pd.isna(lat) or pd.isna(lon):
            return None
        r = self.reglas
        dist = np.nan_to_num(haversine_m(lat, lon, self._lat, self._lon), nan=np.inf)
        tokens = tokens_calle(direccion)
        nums = numeros(direccion)

        mejor = None
        for j in np.argsort(dist):
            d = dist[j]
            if d > r.dist_max_m:
                break
            regla, sim, mismo_num = self._evaluar(j, d, tokens, nums)
            if regla is None:
                continue
            cand = Coincidencia(regla, int(j), float(d), sim, mismo_num, mismo_num and sim >= r.sim_calle_fuerte)
            if mejor is None or (cand.fuerte and not mejor.fuerte):
                mejor = cand
            if cand.fuerte:
                break
        return mejor

    def _evaluar(self, j: int, d: float, tokens: list[str], nums: set[str]) -> tuple[str | None, float, bool]:
        r = self.reglas
        nums_inv = self._numeros[j]
        mismo_num = bool(nums & nums_inv)
        conflicto = bool(nums) and bool(nums_inv) and not mismo_num
        if tokens:
            sim = similitud_tokens(tokens, self._tokens[j])
        else:  # calle con nombre numérico ("Calle 5 101"): todos sus números deben aparecer
            sim = 1.0 if len(nums) >= 2 and nums <= nums_inv else 0.0
        precisa = self._fuente[j] in _FUENTES_PRECISAS
        dist_calle_numero = r.dist_calle_numero_m if precisa else r.dist_calle_numero_aprox_m

        if d <= r.dist_coord_calle_m and not conflicto and (sim >= r.sim_calle_parcial or mismo_num):
            regla = "coord+calle"
        elif sim >= r.sim_calle_fuerte and mismo_num and d <= dist_calle_numero:
            regla = "calle+numero"
        elif sim >= r.sim_calle_fuerte and not nums and d <= r.dist_calle_sin_numero_m:
            regla = "calle_sin_numero"
        elif d <= r.dist_coord_exacta_m and self._desde_url[j] and not conflicto:
            regla = "coord_exacta"
        else:
            regla = None
        return regla, sim, mismo_num

    def cruzar(self, ventas: pd.DataFrame, columnas: ColumnasVentas = ColumnasVentas()) -> pd.DataFrame:
        """Copia de ``ventas`` con ``en_inventario`` ("Sí"/"No") después de la columna de dirección
        y columnas de detalle del cruce al final."""
        log.info("Cruzando %d propiedades de ventas contra %d del inventario...", len(ventas), len(self.inventario))
        filas = []
        for k, (direccion, lat, lon) in enumerate(
                zip(ventas[columnas.direccion], ventas[columnas.lat], ventas[columnas.lon]), 1):
            filas.append(self._detalle(self.buscar(str(direccion), lat, lon)))
            if k % 100 == 0 or k == len(ventas):
                log.info("  %d/%d procesadas", k, len(ventas))

        detalle = pd.DataFrame(filas, index=ventas.index, columns=[COLUMNA_FLAG, *COLUMNAS_DETALLE])
        base = ventas.drop(columns=[COLUMNA_FLAG, *COLUMNAS_DETALLE], errors="ignore")
        pos = base.columns.get_loc(columnas.direccion) + 1
        salida = pd.concat([base.iloc[:, :pos], detalle[[COLUMNA_FLAG]], base.iloc[:, pos:],
                            detalle[COLUMNAS_DETALLE]], axis=1)
        self._log_resumen(salida)
        return salida

    def cruzar_uno(self, direccion, lat, lon) -> dict:
        """Cruce de una sola propiedad: ``{en_inventario, inv_regla, ...}`` (mismas columnas que :meth:`cruzar`).

        Útil para cruzar las publicaciones conforme se extraen, sin esperar al archivo completo.
        """
        direccion = "" if direccion is None or pd.isna(direccion) else str(direccion)
        lat = pd.to_numeric(lat, errors="coerce")
        lon = pd.to_numeric(lon, errors="coerce")
        return dict(zip([COLUMNA_FLAG, *COLUMNAS_DETALLE], self._detalle(self.buscar(direccion, lat, lon))))

    def _detalle(self, c: Coincidencia | None) -> list:
        if c is None:
            return ["No"] + [None] * len(COLUMNAS_DETALLE)
        inv = self.inventario.loc[c.indice_inventario]
        return ["Sí", c.regla, inv["inv_archivo"], inv["inv_num"], inv["inv_id_prop"], inv["inv_direccion"],
                inv["fuente_coord"], round(c.distancia_m)]

    @staticmethod
    def _log_resumen(salida: pd.DataFrame) -> None:
        conteo = salida[COLUMNA_FLAG].value_counts()
        log.info("Resultado: %d en inventario, %d no encontradas", conteo.get("Sí", 0), conteo.get("No", 0))
        log.info("Coincidencias por regla: %s", salida["inv_regla"].value_counts().to_dict())
        if salida["inv_archivo"].nunique() > 1:
            log.info("Coincidencias por inventario: %s", salida["inv_archivo"].value_counts().to_dict())
