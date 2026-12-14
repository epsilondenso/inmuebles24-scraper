"""Proceso de una corrida: inventarios → descubrimiento → (extracción + captura + cruce) por anuncio.

Todo es reanudable:

* El descubrimiento guarda la última página revisada en ``checkpoint.json`` (``scraper.discover``).
* Cada anuncio terminado es una fila del CSV de datos (carpeta ``scraping``) y del CSV del cruce (carpeta
  ``cruce``); al retomar se saltan las URLs que ya están en el CSV del cruce.
* Los anuncios que fallan se registran en el log y en ``checkpoint.json`` (``fallidos``) y se reintentan al retomar.

En modo ``scraping`` (sin inventarios) cada portal es una búsqueda y por anuncio sólo se extraen los datos
(sin captura ni cruce); al retomar se saltan las URLs que ya están en el CSV de datos.
"""

import logging
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from cruce import NominatimGeocoder
from cruce.core.matching import COLUMNA_FLAG, COLUMNAS_DETALLE, Cruzador
from scraper.browser import BrowserSession, CloudflareBlockedError
from scraper.discover import close_discovery_session, discover_urls
from scraper.extract import _infer_listing_type, _normalize_contact_fields
from scraper.parsers import extract_property_details
from scraper.screenshots import capture_page
from scraper.storage import OUTPUT_COLUMNS, Storage
from unificado import ROOT
from unificado.config import ConfigUnificado
from unificado.corrida import MODO_CRUCE, Corrida
from unificado.inventarios import cargar_cruzador
from unificado.rutas import a_host

log = logging.getLogger("unificado")

# CSV de datos (carpeta scraping): las columnas del scraper.
COLUMNAS_SCRAPING = ["fila", *OUTPUT_COLUMNS]
# CSV del cruce: las del scraper con ``en_inventario`` después de ``location`` (igual que la salida
# del cruce), el detalle del cruce y la captura al final.
_pos = OUTPUT_COLUMNS.index("location") + 1
COLUMNAS_SALIDA = ["fila", *OUTPUT_COLUMNS[:_pos], COLUMNA_FLAG, *OUTPUT_COLUMNS[_pos:], *COLUMNAS_DETALLE,
                   "captura", "captura_recortada"]

# Caché de Nominatim incluida en el proyecto de cruce; se copia la primera vez para no geocodificar de nuevo.
CACHE_SEMILLA = ROOT / "cruce_i24_inmov" / "cache" / "nominatim.json"
# Segundos de espera tras un bloqueo de Cloudflare antes de reintentar
ESPERA_BLOQUEO_S = 60


class CorridaDetenida(Exception):
    """El usuario pidió detener la corrida (bandera DETENER)."""


class Pipeline:
    def __init__(self, corrida: Corrida, cfg: ConfigUnificado) -> None:
        self.corrida = corrida
        self.cfg = cfg
        self.portales: list[dict[str, Any]] = corrida.parametros["portales"]
        self.estado: dict[str, Any] = {
            "pid": os.getpid(),
            "fase": "iniciando",
            "mensaje": "",
            "error": None,
            "inicio": datetime.now().isoformat(timespec="seconds"),
            "portales": {p["slug"]: {"url": p["url"], "limite": p.get("limite"), "enlaces": 0,
                                     "descubrimiento_completo": False, "objetivo": None, "procesados": 0,
                                     "fallidos": 0, "en_inventario": 0}
                         for p in self.portales},
        }
        self._session: BrowserSession | None = None
        self._session_count = 0
        self._bloqueos = 0
        self._errores = 0

    # --- estado y detención -------------------------------------------------

    def _actualizar(self, fase: str | None = None, mensaje: str | None = None, **kwargs: Any) -> None:
        if fase:
            self.estado["fase"] = fase
        if mensaje is not None:
            self.estado["mensaje"] = mensaje
        self.estado.update(kwargs)
        self.estado["actualizado"] = datetime.now().isoformat(timespec="seconds")
        self.corrida.guardar_estado(self.estado)

    def _revisar_detener(self) -> None:
        if self.corrida.detener_solicitado():
            raise CorridaDetenida

    def _esperar(self, segundos: float) -> None:
        """Espera revisando la bandera de detención cada segundo."""
        fin = time.time() + segundos
        while time.time() < fin:
            self._revisar_detener()
            time.sleep(1)

    # --- ejecución ----------------------------------------------------------

    def ejecutar(self) -> int:
        """Corre todas las fases. Devuelve 0 si terminó o se detuvo a petición, 1 si hubo un error."""
        log.info("=== Corrida %s (%s): %d portal(es) ===", self.corrida.id, self.corrida.modo, len(self.portales))
        try:
            cruzador = None
            if self.corrida.modo == MODO_CRUCE:
                self._actualizar("inventarios", "Preparando inventarios (la primera vez geocodifica con Nominatim)")
                cruzador = self._cargar_inventarios()
            for p in self.portales:
                self._descubrir(p)
            for p in self.portales:
                self._procesar_portal(p, cruzador)
            fallidos = sum(e["fallidos"] for e in self.estado["portales"].values())
            mensaje = "Corrida terminada" + (f" con {fallidos} anuncio(s) fallido(s); retómala para reintentarlos"
                                             if fallidos else "")
            self._actualizar("terminado", mensaje)
            log.info(mensaje)
            return 0
        except CorridaDetenida:
            log.info("Corrida detenida a petición del usuario. Se puede retomar desde la app.")
            self._actualizar("detenido", "Detenida. Puedes retomarla desde donde se quedó.")
            return 0
        except Exception as exc:
            log.exception("Error que detuvo la corrida")
            self._actualizar("error", f"Error: {exc}", error=f"{type(exc).__name__}: {exc}")
            return 1
        finally:
            self._cerrar_sesion()
            close_discovery_session()
            self.corrida.limpiar_detener()

    def _cargar_inventarios(self) -> Cruzador:
        cache = self.cfg.cache_directory / "nominatim.json"
        if not cache.exists() and CACHE_SEMILLA.exists():
            cache.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(CACHE_SEMILLA, cache)
            log.info("Caché de Nominatim inicial copiada de %s", CACHE_SEMILLA)
        rutas = self.corrida.rutas_inventarios()
        if not rutas:
            raise ValueError("La corrida no tiene inventarios para cruzar")
        return cargar_cruzador(rutas, NominatimGeocoder(cache))

    def _storage(self, slug: str) -> Storage:
        return Storage(str(self.corrida.dir_scraping(slug)), urls_name="urls.jsonl", details_name="detalles.xlsx",
                       details_csv_name="detalles.csv", checkpoint_name="checkpoint.json")

    # --- fase 1: descubrimiento ---------------------------------------------

    def _descubrir(self, portal: dict[str, Any]) -> None:
        slug, limite = portal["slug"], portal.get("limite")
        storage = self._storage(slug)
        est = self.estado["portales"][slug]

        def enlaces() -> int:
            return len(storage.load_urls())

        def objetivo_alcanzado() -> bool:
            return bool(limite) and enlaces() >= limite

        def should_stop() -> bool:
            est["enlaces"] = enlaces()
            self._actualizar(mensaje=f"[{slug}] Descubriendo enlaces: {est['enlaces']} encontrados")
            return self.corrida.detener_solicitado() or objetivo_alcanzado()

        for intento in range(1, self.cfg.max_consecutive_blocks + 1):
            if storage.load_checkpoint().get("discover_done") or objetivo_alcanzado():
                break
            self._actualizar("descubrimiento", f"[{slug}] Descubriendo enlaces de anuncios")
            log.info("[%s] Descubriendo enlaces de %s", slug, portal["url"])
            try:
                discover_urls(self.cfg.config_scraper(portal["url"]), storage, should_stop=should_stop)
            finally:
                close_discovery_session()
            self._revisar_detener()
            if storage.load_checkpoint().get("discover_done") or objetivo_alcanzado():
                break
            # discover_urls sólo regresa antes de terminar por un bloqueo de Cloudflare
            log.warning("[%s] Cloudflare bloqueó el descubrimiento (intento %d/%d); reintento en %d s",
                        slug, intento, self.cfg.max_consecutive_blocks, ESPERA_BLOQUEO_S)
            self._esperar(ESPERA_BLOQUEO_S)
        else:
            raise RuntimeError(f"[{slug}] Cloudflare bloqueó el descubrimiento {self.cfg.max_consecutive_blocks} "
                               "veces seguidas. Retoma la corrida más tarde.")

        est["enlaces"] = enlaces()
        est["descubrimiento_completo"] = bool(storage.load_checkpoint().get("discover_done"))
        est["objetivo"] = min(limite, est["enlaces"]) if limite else est["enlaces"]
        self._actualizar()
        log.info("[%s] %d enlaces descubiertos; se procesarán %d", slug, est["enlaces"], est["objetivo"])

    # --- fase 2: anuncio por anuncio ----------------------------------------

    def _procesar_portal(self, portal: dict[str, Any], cruzador: Cruzador | None) -> None:
        """Sin ``cruzador`` (modo scraping) sólo se extraen los datos de cada anuncio."""
        slug, limite = portal["slug"], portal.get("limite")
        storage = self._storage(slug)
        est = self.estado["portales"][slug]
        csv_datos = self.corrida.csv_scraping(slug)
        if cruzador is None:
            csv, dir_capturas = csv_datos, None
        else:
            csv = self.corrida.csv_cruce(slug)
            csv.parent.mkdir(parents=True, exist_ok=True)
            dir_capturas = self.corrida.dir_capturas(slug)
            dir_capturas.mkdir(parents=True, exist_ok=True)

        urls = list(storage.load_url_meta().items())
        if limite:
            urls = urls[:limite]
        hechos = _leer_csv(csv)
        hechas_urls = set(hechos["url"]) if len(hechos) else set()
        # ``fila`` es la posición del anuncio en urls.jsonl: no cambia entre reanudaciones
        pendientes = [(fila, url, meta) for fila, (url, meta) in enumerate(urls, 1) if url not in hechas_urls]
        est.update(objetivo=len(urls), procesados=len(hechas_urls), fallidos=0,
                   en_inventario=int((hechos[COLUMNA_FLAG] == "Sí").sum()) if COLUMNA_FLAG in hechos else 0)
        self._actualizar("anuncios", f"[{slug}] {len(pendientes)} anuncio(s) por procesar")
        log.info("[%s] %d/%d anuncios ya procesados; quedan %d", slug, est["procesados"], len(urls), len(pendientes))

        fallidos: list[str] = []
        for fila, url, meta in pendientes:
            while True:
                self._revisar_detener()
                self._actualizar(mensaje=f"[{slug}] Anuncio {fila}/{len(urls)}: {url}")
                try:
                    registro = self._procesar_anuncio(fila, url, meta, cruzador, dir_capturas)
                except CloudflareBlockedError:
                    self._cerrar_sesion()
                    self._bloqueos += 1
                    if self._bloqueos >= self.cfg.max_consecutive_blocks:
                        raise RuntimeError(f"Cloudflare bloqueó {self._bloqueos} anuncios seguidos. "
                                           "Retoma la corrida más tarde.")
                    log.warning("[%s] Cloudflare bloqueó el anuncio %d; reintento en %d s", slug, fila,
                                ESPERA_BLOQUEO_S)
                    self._esperar(ESPERA_BLOQUEO_S)
                    continue
                except Exception:
                    log.exception("[%s] Falló el anuncio %d (%s); se reintentará al retomar", slug, fila, url)
                    self._cerrar_sesion()
                    fallidos.append(url)
                    est["fallidos"] = len(fallidos)
                    self._errores += 1
                    if self._errores >= self.cfg.max_consecutive_errors:
                        raise RuntimeError(f"{self._errores} anuncios fallaron seguidos; revisa el log")
                    break
                self._bloqueos = self._errores = 0
                # Primero los datos: si el proceso se corta entre ambos, el anuncio se repite al retomar
                _agregar_fila(csv_datos, registro, COLUMNAS_SCRAPING)
                est["procesados"] += 1
                if cruzador is None:
                    log.info("[%s] %d/%d listo", slug, est["procesados"], len(urls))
                    break
                _agregar_fila(csv, registro, COLUMNAS_SALIDA)
                est["en_inventario"] += registro[COLUMNA_FLAG] == "Sí"
                log.info("[%s] %d/%d listo: en_inventario=%s, captura=%s", slug, est["procesados"], len(urls),
                         registro[COLUMNA_FLAG], registro["captura"])
                break

        storage.save_checkpoint({"fallidos": fallidos})
        _ordenar_csv(csv_datos)
        self._actualizar(mensaje=f"[{slug}] Portal terminado")
        if cruzador is None:
            log.info("[%s] Búsqueda terminada: %d procesados, %d fallidos. Datos: %s", slug, est["procesados"],
                     len(fallidos), a_host(csv_datos))
            return
        _ordenar_csv(csv)
        log.info("[%s] Portal terminado: %d procesados, %d fallidos. Datos: %s | Cruce: %s | Capturas: %s", slug,
                 est["procesados"], len(fallidos), a_host(csv_datos), a_host(csv), a_host(dir_capturas))

    def _procesar_anuncio(self, fila: int, url: str, meta: dict, cruzador: Cruzador | None,
                          dir_capturas: Path | None) -> dict[str, Any]:
        """Una sola carga de la página: extracción (scraper.parsers), captura y cruce (sólo extracción si
        no hay ``cruzador``)."""
        session = self._sesion()
        session.random_delay()
        html = session.fetch(url)
        self._session_count += 1

        # Mismo post-proceso que scraper.extract.extract_details
        record = extract_property_details(html, url)
        record["listing_type"] = meta.get("listing_type") or _infer_listing_type(record, url)
        record["source_page"] = meta.get("source_page")
        _normalize_contact_fields(record)
        record["scraped_at"] = datetime.now(timezone.utc).isoformat()
        if cruzador is None:
            return {"fila": fila, **record}

        nombre = f"{fila:04d}_{record.get('listing_id') or 'sin_id'}.png"
        try:
            recortada = capture_page(session.page, url, dir_capturas / nombre)
            captura = nombre
        except Exception as exc:
            log.warning("Anuncio %d: no se pudo tomar la captura (%s)", fila, exc)
            recortada, captura = None, None

        cruce = cruzador.cruzar_uno(record.get("location"), record.get("latitude"), record.get("longitude"))
        return {"fila": fila, **record, **cruce, "captura": captura,
                "captura_recortada": None if recortada is None else ("Sí" if recortada else "No")}

    # --- navegador ----------------------------------------------------------

    def _sesion(self) -> BrowserSession:
        """Navegador reutilizado; se reinicia cada ``details_per_session`` anuncios (anti-bot)."""
        if self._session is None or self._session_count >= self.cfg.details_per_session:
            self._cerrar_sesion()
            self._session = BrowserSession()
            self._session.start()
        return self._session

    def _cerrar_sesion(self) -> None:
        if self._session:
            self._session.close()
        self._session = None
        self._session_count = 0


# --- CSV -------------------------------------------------------------------

def _leer_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=COLUMNAS_SALIDA)
    return pd.read_csv(path, dtype=str, encoding="utf-8-sig")


def _con_reintentos(escribir, path: Path) -> None:
    """Si el CSV está abierto en Excel (Windows lo bloquea) se reintenta durante un minuto."""
    for intento in range(12):
        try:
            escribir()
            return
        except PermissionError:
            if intento == 0:
                log.warning("No se puede escribir %s; ¿está abierto en Excel? Reintentando...", path)
            time.sleep(5)
    raise PermissionError(f"No se pudo escribir {path}. Ciérralo en Excel y retoma la corrida.")


def _agregar_fila(path: Path, registro: dict[str, Any], columnas: list[str]) -> None:
    df = pd.DataFrame([registro]).reindex(columns=columnas)
    nuevo = not path.exists()
    # utf-8-sig (con BOM) sólo al crear el archivo, para que Excel muestre bien los acentos
    _con_reintentos(lambda: df.to_csv(path, mode="a", header=nuevo, index=False,
                                      encoding="utf-8-sig" if nuevo else "utf-8"), path)


def _ordenar_csv(path: Path) -> None:
    """Los anuncios reintentados se agregan al final; al terminar el portal se ordena por ``fila``
    (y se quitan repetidos de un anuncio que se cortó entre la escritura de los dos CSV)."""
    df = _leer_csv(path)
    if df.empty:
        return
    df = df.drop_duplicates(subset=["url"], keep="last")
    df = df.sort_values("fila", key=lambda s: pd.to_numeric(s, errors="coerce"))
    _con_reintentos(lambda: df.to_csv(path, index=False, encoding="utf-8-sig"), path)
