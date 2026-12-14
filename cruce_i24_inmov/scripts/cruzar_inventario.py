"""Punto de entrada del cruce de ventas contra inventario.

Ejemplo (desde la raíz del proyecto):
    python scripts/cruzar_inventario.py --ventas data/ventas4_lat_long.xlsx --inventario data/inventario.csv
"""

import sys
from pathlib import Path

# Permite ejecutar el script sin instalar el paquete (pip install -e .)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cruce.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
