"""Configuración del flujo unificado (sección ``unificado`` de config.yaml) y lista de portales."""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from unificado import ROOT

CONFIG_PATH = ROOT / "config.yaml"

_SLUG_RE = re.compile(r"/inmobiliarias/(.+?)-inmuebles", re.I)


@dataclass(frozen=True)
class ConfigUnificado:
    """Valores de la sección ``unificado`` de config.yaml. Las rutas son relativas a la raíz del proyecto."""

    portals_file: Path
    runs_directory: Path
    cache_directory: Path
    page_pattern: str = "{base}-pagina-{page}.html"
    max_listing_pages: int | None = None
    listing_pages_per_session: int = 50
    details_per_session: int = 25
    max_consecutive_blocks: int = 3
    max_consecutive_errors: int = 5

    def config_scraper(self, url_portal: str) -> dict:
        """Config con la forma que esperan ``scraper.discover``/``scraper.extract`` para un solo portal."""
        return {
            "search_urls": {"sale": {"base": url_portal, "page_pattern": self.page_pattern}},
            "scraping": {
                "max_listing_pages": self.max_listing_pages,
                "listing_pages_per_session": self.listing_pages_per_session,
                "details_per_session": self.details_per_session,
            },
        }


def cargar_config(path: Path | str = CONFIG_PATH) -> ConfigUnificado:
    with open(path, encoding="utf-8") as f:
        sec = (yaml.safe_load(f) or {}).get("unificado", {})
    rutas = {k: ROOT / sec.get(k, d) for k, d in (("portals_file", "urls_publicaciones.txt"),
                                                  ("runs_directory", "output/unificado/corridas"),
                                                  ("cache_directory", "output/unificado/cache"))}
    otros = {k: v for k, v in sec.items() if k not in rutas}
    return ConfigUnificado(**rutas, **otros)


@dataclass(frozen=True)
class Portal:
    """Página de una inmobiliaria en Inmuebles24. ``slug`` nombra su carpeta y su CSV."""

    url: str
    slug: str


def slug_portal(url: str) -> str:
    """``.../inmobiliarias/inmobiliaria-ejemplo_123456789-inmuebles-...html`` → ``inmobiliaria-ejemplo_123456789``."""
    m = _SLUG_RE.search(url)
    texto = m.group(1) if m else url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".html")
    return re.sub(r"[^A-Za-z0-9_-]+", "-", texto).strip("-")[:80] or "portal"


def leer_portales(path: Path | str) -> list[Portal]:
    """Una URL por línea; se ignoran líneas vacías y las que empiezan con ``#``."""
    path = Path(path)
    if not path.exists():
        return []
    portales: dict[str, Portal] = {}
    for linea in path.read_text(encoding="utf-8").splitlines():
        url = linea.strip()
        if url and not url.startswith("#"):
            portales.setdefault(url, Portal(url, slug_portal(url)))
    return list(portales.values())
