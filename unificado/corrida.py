"""Una corrida: parámetros, estado, log, bandera de detención, proceso en segundo plano y carpetas de salida.

Control de la corrida (dentro de ``runs_directory``, para poder listarla y retomarla)::

    <AAAAMMDD_HHMMSS>/
      corrida.json          Parámetros: modo, portales (o búsquedas), límites, inventarios, carpetas de salida
      estado.json           Avance que escribe el worker (lo lee la app)
      corrida.log           Log del worker, incluidos los errores que lo detienen
      DETENER               Bandera: si existe, el worker termina tras el anuncio en curso
      inventarios/          Copia de los inventarios subidos (se reusan al retomar)

Resultados, en las carpetas elegidas en la app (por defecto
``<Escritorio>/outputs_cruce_corrida_<AAAAMMDD_HHMMSS>/``, ver ``unificado.rutas``)::

    scraping/<slug>/
      urls.jsonl            Enlaces descubiertos (scraper.storage)
      checkpoint.json       Avance del descubrimiento y anuncios fallidos
      datos_<slug>.csv      Datos extraídos de cada anuncio
    capturas/<slug>/<fila>_<listing_id>.png
    cruce/cruce_<slug>.csv  Datos + columnas del cruce + nombre de la captura

En modo ``scraping`` (pestaña "Sólo scraping") no hay inventarios, capturas ni cruce: cada búsqueda sólo
tiene su carpeta ``scraping/<slug>/`` (por defecto ``<Escritorio>/outputs_cruce_corrida_<...>/scraping``).
"""

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import psutil

from unificado import ROOT
from unificado.config import Portal
from unificado.rutas import SUBCARPETAS, a_local, salidas_por_defecto

ARCHIVO_PARAMETROS = "corrida.json"
ARCHIVO_ESTADO = "estado.json"
ARCHIVO_LOG = "corrida.log"
BANDERA_DETENER = "DETENER"

# Modos de corrida: scraping + captura + cruce por portal, o sólo scraping (discover + extract) por búsqueda
MODO_CRUCE = "cruce"
MODO_SCRAPING = "scraping"

# Fases que escribe el worker en estado.json
FASES_FINALES = {"terminado", "detenido", "error"}


def _leer_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _escribir_json(path: Path, data: dict[str, Any]) -> None:
    """Escritura atómica: la app puede leer el archivo mientras el worker lo actualiza."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


class Corrida:
    def __init__(self, directorio: Path | str) -> None:
        self.dir = Path(directorio)

    # --- creación y listado -------------------------------------------------

    @classmethod
    def nueva(cls, runs_directory: Path, portales: list[tuple[Portal, int | None]],
              inventarios: list[tuple[str, bytes]], salidas: dict[str, str] | None = None,
              modo: str = MODO_CRUCE) -> "Corrida":
        """Crea la corrida. ``portales``: (portal o búsqueda, límite o None); ``inventarios``: (nombre,
        contenido); ``salidas``: carpeta de ``scraping``/``capturas``/``cruce`` (vacía u omitida = por defecto;
        en modo ``scraping`` sólo se usa la de ``scraping``).

        Lanza ``ValueError`` si alguna carpeta de salida no se puede usar; en ese caso no crea nada.
        """
        corrida_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        por_defecto = salidas_por_defecto(corrida_id)
        tipos = SUBCARPETAS if modo == MODO_CRUCE else ("scraping",)
        salidas = {t: ((salidas or {}).get(t) or "").strip().strip('"') or por_defecto[t] for t in tipos}
        for tipo, ruta in salidas.items():
            try:
                a_local(ruta).mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise ValueError(f"No se puede crear la carpeta de {tipo} {ruta}: {exc}") from exc

        corrida = cls(runs_directory / corrida_id)
        dir_inv = corrida.dir / "inventarios"
        dir_inv.mkdir(parents=True, exist_ok=False)
        rutas = []
        for nombre, contenido in inventarios:
            destino = dir_inv / Path(nombre).name
            n = 1
            while destino.exists():  # dos inventarios con el mismo nombre
                n += 1
                destino = dir_inv / f"{Path(nombre).stem}_{n}{Path(nombre).suffix}"
            destino.write_bytes(contenido)
            rutas.append(destino.relative_to(corrida.dir).as_posix())
        corrida.guardar_parametros({
            "id": corrida_id,
            "creada": datetime.now().isoformat(timespec="seconds"),
            "modo": modo,
            "portales": [{"url": p.url, "slug": p.slug, "limite": lim} for p, lim in portales],
            "inventarios": rutas,
            "salidas": salidas,
        })
        return corrida

    @staticmethod
    def listar(runs_directory: Path) -> list["Corrida"]:
        """Corridas existentes, de la más reciente a la más antigua."""
        if not runs_directory.exists():
            return []
        dirs = [d for d in runs_directory.iterdir() if (d / ARCHIVO_PARAMETROS).exists()]
        return [Corrida(d) for d in sorted(dirs, reverse=True)]

    # --- archivos -----------------------------------------------------------

    @property
    def id(self) -> str:
        return self.dir.name

    @property
    def modo(self) -> str:
        return self.parametros.get("modo", MODO_CRUCE)

    @property
    def log_path(self) -> Path:
        return self.dir / ARCHIVO_LOG

    @property
    def parametros(self) -> dict[str, Any]:
        return _leer_json(self.dir / ARCHIVO_PARAMETROS)

    def guardar_parametros(self, data: dict[str, Any]) -> None:
        _escribir_json(self.dir / ARCHIVO_PARAMETROS, data)

    @property
    def estado(self) -> dict[str, Any]:
        return _leer_json(self.dir / ARCHIVO_ESTADO)

    def guardar_estado(self, data: dict[str, Any]) -> None:
        _escribir_json(self.dir / ARCHIVO_ESTADO, data)

    def rutas_inventarios(self) -> list[Path]:
        return [self.dir / r for r in self.parametros.get("inventarios", [])]

    def salidas(self) -> dict[str, str]:
        """Carpetas de salida como las escribió el usuario (rutas de su máquina)."""
        return self.parametros.get("salidas") or {}

    def salida(self, tipo: str) -> Path:
        """Carpeta de ``scraping``, ``capturas`` o ``cruce`` para este proceso (traducida si corre en Docker)."""
        ruta = self.salidas().get(tipo)
        return a_local(ruta) if ruta else self.dir / tipo

    def dir_scraping(self, slug: str) -> Path:
        return self.salida("scraping") / slug

    def csv_scraping(self, slug: str) -> Path:
        return self.dir_scraping(slug) / f"datos_{slug}.csv"

    def dir_capturas(self, slug: str) -> Path:
        return self.salida("capturas") / slug

    def csv_cruce(self, slug: str) -> Path:
        return self.salida("cruce") / f"cruce_{slug}.csv"

    # --- detención ----------------------------------------------------------

    def detener_solicitado(self) -> bool:
        return (self.dir / BANDERA_DETENER).exists()

    def solicitar_detener(self) -> None:
        """Detención ordenada: el worker termina el anuncio en curso, guarda y sale."""
        (self.dir / BANDERA_DETENER).touch()

    def limpiar_detener(self) -> None:
        (self.dir / BANDERA_DETENER).unlink(missing_ok=True)

    # --- proceso ------------------------------------------------------------

    def _proceso(self) -> psutil.Process | None:
        pid = self.estado.get("pid")
        if not pid:
            return None
        try:
            proc = psutil.Process(int(pid))
            if proc.status() == psutil.STATUS_ZOMBIE:
                return None
            # El PID puede haberse reutilizado: debe ser nuestro worker
            if "unificado.worker" not in " ".join(proc.cmdline()):
                return None
            return proc
        except (psutil.Error, ValueError):
            return None

    def en_ejecucion(self) -> bool:
        return self._proceso() is not None

    def iniciar(self) -> None:
        """Lanza ``python -m unificado.worker <carpeta>`` en segundo plano; su salida va a corrida.log."""
        self.limpiar_detener()
        log = open(self.log_path, "a", encoding="utf-8")
        kwargs: dict[str, Any] = {"start_new_session": True} if os.name != "nt" else {
            "creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        proc = subprocess.Popen([sys.executable, "-u", "-m", "unificado.worker", str(self.dir)],
                                cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, **kwargs)
        log.close()
        self.guardar_estado({**self.estado, "pid": proc.pid, "fase": "iniciando", "error": None,
                             "mensaje": "Iniciando..."})

    def forzar_detener(self) -> None:
        """Termina el worker y sus navegadores de inmediato. El anuncio en curso se repite al retomar."""
        proc = self._proceso()
        if proc is None:
            return
        hijos = proc.children(recursive=True)
        for p in [proc, *hijos]:
            try:
                p.kill()
            except psutil.Error:
                pass
        psutil.wait_procs([proc, *hijos], timeout=10)
        self.guardar_estado({**self.estado, "fase": "detenido", "mensaje": "Detenido a la fuerza"})
