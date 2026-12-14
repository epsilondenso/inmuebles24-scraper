"""Carga de inventarios y normalización a un esquema común con coordenadas."""

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from cruce.services.geocoding import NominatimGeocoder
from cruce.utils.archivos import leer_tabla
from cruce.utils.maps_url import buscar_url_maps, coords_de_url, direccion_de_url
from cruce.utils.texto import limpiar_calle

log = logging.getLogger(__name__)

# Columnas del inventario normalizado.
COLUMNAS_NORMALIZADAS = ["inv_archivo", "inv_num", "inv_id_prop", "inv_direccion", "calle", "colonia", "municipio",
                         "estado", "dir_url", "lat", "lon", "fuente_coord"]


@dataclass(frozen=True)
class ColumnasInventario:
    """Nombres de columnas de un inventario. Los valores por defecto son los del CSV del inventario interno.

    * ``url``: columna con la URL de Google Maps; ``None`` busca la URL en cualquier columna de la fila
      (necesario cuando hay filas desalineadas).
    * ``lat``/``lon``: si el inventario ya trae coordenadas, se usan antes que la URL.
    * Cualquier columna opcional que no exista en el archivo se ignora.
    """

    num: str | None = "#"
    id_prop: str | None = "ID PROP"
    calle: str | None = "CALLE"
    colonia: str | None = "COLONIA"
    municipio: str | None = "MUNICIPIO"
    estado: str | None = "ESTADO"
    url: str | None = None
    lat: str | None = None
    lon: str | None = None


def _columna(df: pd.DataFrame, nombre: str | None) -> pd.Series:
    if nombre and nombre in df.columns:
        return df[nombre]
    return pd.Series([None] * len(df), index=df.index, dtype=object)


def preparar_inventario(df: pd.DataFrame, nombre: str, columnas: ColumnasInventario = ColumnasInventario(),
                        geocoder: NominatimGeocoder | None = None) -> pd.DataFrame:
    """Normaliza un inventario y le asigna coordenadas.

    Origen de la coordenada (columna ``fuente_coord``), en orden de preferencia:
    ``columna`` (lat/lon del archivo) → ``url`` (URL de Maps) → ``nominatim_<nivel>`` (geocodificada).
    Sin ``geocoder`` las filas sin coordenadas quedan con ``lat``/``lon`` vacías.
    """
    log.info("[%s] %d filas", nombre, len(df))
    out = pd.DataFrame(index=df.index)
    out["inv_archivo"] = nombre
    out["inv_num"] = _columna(df, columnas.num)
    out["inv_id_prop"] = _columna(df, columnas.id_prop)
    for campo in ("calle", "colonia", "municipio", "estado"):
        out[campo] = _columna(df, getattr(columnas, campo))

    urls = df[columnas.url] if columnas.url else df.apply(buscar_url_maps, axis=1)
    out["dir_url"] = urls.map(direccion_de_url)
    log.info("[%s] %d filas con URL de Maps", nombre, urls.notna().sum())

    out["lat"], out["lon"], out["fuente_coord"] = np.nan, np.nan, None
    if columnas.lat and columnas.lon:
        lat = pd.to_numeric(_columna(df, columnas.lat), errors="coerce")
        lon = pd.to_numeric(_columna(df, columnas.lon), errors="coerce")
        tiene = lat.notna() & lon.notna()
        out.loc[tiene, "lat"] = lat[tiene]
        out.loc[tiene, "lon"] = lon[tiene]
        out.loc[tiene, "fuente_coord"] = "columna"

    for i, url in urls[out["lat"].isna()].items():
        coords = coords_de_url(url)
        if coords:
            out.loc[i, ["lat", "lon", "fuente_coord"]] = [*coords, "url"]
    log.info("[%s] Coordenadas desde columnas/URL: %d", nombre, out["lat"].notna().sum())

    faltan = out.index[out["lat"].isna()]
    if geocoder is not None and len(faltan):
        log.info("[%s] Geocodificando %d direcciones con Nominatim (~1 s por consulta nueva)...", nombre, len(faltan))
        for k, i in enumerate(faltan, 1):
            fila = out.loc[i]
            calle = limpiar_calle(fila["dir_url"]) or limpiar_calle(fila["calle"])
            res = geocoder.geocodificar_direccion(calle, fila["colonia"], fila["municipio"], fila["estado"])
            if res:
                out.loc[i, ["lat", "lon", "fuente_coord"]] = [res[0], res[1], f"nominatim_{res[2]}"]
            if k % 25 == 0 or k == len(faltan):
                log.info("[%s]   geocodificadas %d/%d", nombre, k, len(faltan))
    elif len(faltan):
        log.warning("[%s] %d filas sin coordenadas y sin geocodificador", nombre, len(faltan))

    out[["lat", "lon"]] = out[["lat", "lon"]].astype(float)
    out["inv_direccion"] = (out["dir_url"].fillna("") + " | " + out["calle"].fillna("").astype(str)).str.strip(" |")
    resumen = out["fuente_coord"].fillna("sin_coordenada").value_counts().to_dict()
    log.info("[%s] Origen de coordenadas: %s", nombre, resumen)
    return out[COLUMNAS_NORMALIZADAS]


def preparar_inventarios(rutas: list[Path | str], columnas: ColumnasInventario = ColumnasInventario(),
                         geocoder: NominatimGeocoder | None = None) -> pd.DataFrame:
    """Carga y normaliza varios inventarios (CSV/Excel) y los concatena.

    Para inventarios con columnas distintas, llamar a :func:`preparar_inventario` por separado y
    concatenar con ``pd.concat``.
    """
    partes = [preparar_inventario(leer_tabla(r, dtype=str), Path(r).stem, columnas, geocoder) for r in rutas]
    return pd.concat(partes, ignore_index=True)
