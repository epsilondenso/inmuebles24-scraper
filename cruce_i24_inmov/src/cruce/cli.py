"""Cruza las propiedades de ventas contra uno o más inventarios y guarda el resultado en CSV.

Ejemplo:
    python scripts/cruzar_inventario.py --ventas data/ventas4_lat_long.xlsx --inventario data/inventario.csv
"""

import argparse
import logging
import sys
import time
from pathlib import Path

from cruce import Cruzador, NominatimGeocoder, cargar_ventas, preparar_inventarios
from cruce.utils.archivos import escribir_csv

log = logging.getLogger("cruce")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--ventas", required=True, type=Path, help="Excel/CSV de ventas con location, latitude, longitude")
    p.add_argument("--inventario", required=True, type=Path, nargs="+",
                   help="Uno o más CSV/Excel de inventario (formato del inventario interno)")
    p.add_argument("--salida", type=Path, help="CSV de salida (por defecto <ventas>_cruce_inventario.csv)")
    p.add_argument("--cache-dir", type=Path, default=Path("cache"), help="Carpeta de caché de Nominatim")
    p.add_argument("--offline", action="store_true",
                   help="No consultar Nominatim: sólo usa las direcciones ya guardadas en la caché")
    p.add_argument("-v", "--verbose", action="store_true", help="Logs de depuración")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
    salida = args.salida or args.ventas.with_name(f"{args.ventas.stem}_cruce_inventario.csv")
    inicio = time.perf_counter()

    log.info("1/4 Cargando ventas")
    ventas = cargar_ventas(args.ventas)

    log.info("2/4 Preparando %d inventario(s): %s", len(args.inventario), ", ".join(map(str, args.inventario)))
    geocoder = NominatimGeocoder(args.cache_dir / "nominatim.json", offline=args.offline)
    inventario = preparar_inventarios(args.inventario, geocoder=geocoder)

    log.info("3/4 Cruzando")
    resultado = Cruzador(inventario).cruzar(ventas)

    log.info("4/4 Guardando %s", salida)
    escribir_csv(resultado, salida)
    log.info("Listo en %.1f s. %d propiedades de ventas no están en el inventario.",
             time.perf_counter() - inicio, (resultado["en_inventario"] == "No").sum())
    return 0


if __name__ == "__main__":
    sys.exit(main())
 