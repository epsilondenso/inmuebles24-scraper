"""Carga del archivo de propiedades publicadas (ventas)."""

import logging
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from cruce.utils.archivos import leer_tabla

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ColumnasVentas:
    direccion: str = "location"
    lat: str = "latitude"
    lon: str = "longitude"


def cargar_ventas(path: Path | str, columnas: ColumnasVentas = ColumnasVentas()) -> pd.DataFrame:
    df = leer_tabla(path)
    faltantes = {columnas.direccion, columnas.lat, columnas.lon} - set(df.columns)
    if faltantes:
        raise ValueError(f"{path}: faltan las columnas {sorted(faltantes)}")
    df[[columnas.lat, columnas.lon]] = df[[columnas.lat, columnas.lon]].apply(pd.to_numeric, errors="coerce")
    sin_coords = df[[columnas.lat, columnas.lon]].isna().any(axis=1).sum()
    log.info("Ventas: %d filas de %s (%d sin coordenadas)", len(df), path, sin_coords)
    if sin_coords:
        log.warning("Las filas de ventas sin coordenadas no se pueden cruzar y quedarán como 'No'")
    return df
