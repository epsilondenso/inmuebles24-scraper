"""Carga de los inventarios subidos y construcción del ``Cruzador``.

Reutiliza ``cruce.preparar_inventario``; sólo agrega la detección de columnas para que
inventarios con encabezados distintos (``CALLE``/``Calle``, ``ID PROP``/``Folio``...) se
carguen sin configurar nada.
"""

import logging
from pathlib import Path

import pandas as pd

from cruce import ColumnasInventario, Cruzador, NominatimGeocoder, preparar_inventario
from cruce.utils.archivos import leer_tabla
from cruce.utils.texto import normalizar

log = logging.getLogger(__name__)

EXTENSIONES = {".csv", ".xlsx", ".xls", ".xlsm"}

# Nombres aceptados por campo de ColumnasInventario, ya normalizados (minúsculas, sin acentos).
_ALIAS = {
    "num": ["#", "num", "no"],
    "id_prop": ["id prop", "folio", "id", "clave"],
    "calle": ["calle", "direccion", "domicilio"],
    "colonia": ["colonia"],
    "municipio": ["municipio", "alcaldia", "delegacion"],
    "estado": ["estado"],
    "lat": ["lat", "latitud", "latitude"],
    "lon": ["lon", "lng", "longitud", "longitude"],
}


def _clave(nombre: str) -> str:
    return "#" if str(nombre).strip() == "#" else normalizar(nombre)


def detectar_columnas(df: pd.DataFrame) -> ColumnasInventario:
    """Columnas del inventario por nombre, sin importar mayúsculas ni acentos.

    La URL de Maps se sigue buscando en cualquier columna (``url=None``), como en el cruce original.
    """
    por_clave = {}
    for col in df.columns:
        por_clave.setdefault(_clave(col), col)
    encontrado = {campo: next((por_clave[a] for a in alias if a in por_clave), None) for campo, alias in _ALIAS.items()}
    if not (encontrado["lat"] and encontrado["lon"]):
        encontrado["lat"] = encontrado["lon"] = None
    return ColumnasInventario(url=None, **encontrado)


def cargar_cruzador(rutas: list[Path], geocoder: NominatimGeocoder) -> Cruzador:
    """Normaliza todos los inventarios (geocodificando lo que falte) y arma un único Cruzador."""
    partes = []
    for ruta in rutas:
        df = leer_tabla(ruta, dtype=str)
        columnas = detectar_columnas(df)
        log.info("[%s] Columnas detectadas: %s", ruta.stem,
                 {k: v for k, v in vars(columnas).items() if v})
        partes.append(preparar_inventario(df, ruta.stem, columnas, geocoder))
    inventario = pd.concat(partes, ignore_index=True)
    log.info("Inventario total: %d propiedades (%d con coordenadas)", len(inventario), inventario["lat"].notna().sum())
    return Cruzador(inventario)
