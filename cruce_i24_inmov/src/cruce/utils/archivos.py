"""Lectura y escritura de tablas."""

from pathlib import Path

import pandas as pd


def leer_tabla(path: Path | str, **kwargs) -> pd.DataFrame:
    """Lee un CSV o Excel según la extensión."""
    path = Path(path)
    if path.suffix.lower() in {".xlsx", ".xls", ".xlsm"}:
        return pd.read_excel(path, **kwargs)
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path, **kwargs)
    raise ValueError(f"Formato no soportado: {path}")


def escribir_csv(df: pd.DataFrame, path: Path | str) -> None:
    # utf-8-sig para que Excel muestre bien los acentos.
    df.to_csv(path, index=False, encoding="utf-8-sig")
