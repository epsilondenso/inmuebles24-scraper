"""Flujo unificado: scraper de Inmuebles24 + cruce contra inventarios.

Por cada portal (inmobiliaria) de ``urls_publicaciones.txt``:

1. Descubre los enlaces de todos sus anuncios (``scraper.discover``).
2. Por cada anuncio: extrae los datos (``scraper.parsers``), toma la captura
   (``scraper.screenshots``) y lo cruza contra los inventarios (``cruce``).
   El resultado se agrega como una fila al CSV del portal.

La interfaz es una app de Streamlit (``unificado/app.py``) que lanza el proceso
en segundo plano (``python -m unificado.worker <carpeta de corrida>``).
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CRUCE_SRC = ROOT / "cruce_i24_inmov" / "src"

# Permite importar ``scraper`` y ``cruce`` sin instalarlos (igual que scripts/cruzar_inventario.py)
for _ruta in (ROOT, CRUCE_SRC):
    if str(_ruta) not in sys.path:
        sys.path.insert(0, str(_ruta))
