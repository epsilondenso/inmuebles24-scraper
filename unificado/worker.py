"""Ejecuta (o retoma) una corrida en segundo plano. Lo lanza la app; también se puede usar a mano.

Ejemplo (desde la raíz del proyecto):
    python -m unificado.worker output/unificado/corridas/20261211_120000
"""

import argparse
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from unificado import ROOT


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("corrida", type=Path, help="Carpeta de la corrida (contiene corrida.json)")
    p.add_argument("-v", "--verbose", action="store_true", help="Logs de depuración")
    args = p.parse_args(argv)
    corrida_dir = args.corrida.resolve()

    # scraper.storage lee config.yaml y el navegador guarda su perfil en output/, relativos a la raíz
    os.chdir(ROOT)
    load_dotenv(ROOT / ".env")
    # La salida va a corrida.log (la app redirige stdout/stderr del proceso); en Windows
    # la salida redirigida usaría cp1252 y la app lee el log como UTF-8
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, stream=sys.stdout,
                        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s", datefmt="%Y-%m-%d %H:%M:%S")

    from unificado.config import cargar_config
    from unificado.corrida import Corrida
    from unificado.pipeline import Pipeline

    return Pipeline(Corrida(corrida_dir), cargar_config()).ejecutar()


if __name__ == "__main__":
    sys.exit(main())
