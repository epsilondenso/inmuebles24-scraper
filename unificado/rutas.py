"""Carpetas de salida que elige el usuario (scraping, capturas, cruce) y su traducción en Docker.

El usuario siempre escribe y ve rutas de su máquina (``C:\\Users\\Ana\\Desktop\\...``). Dentro de Docker
la app no ve ese disco: docker-compose.yml monta la carpeta del usuario (``HOST_HOME``) en ``/host_home``,
así que sólo se pueden usar rutas dentro de ella, y aquí se traducen a rutas del contenedor.
Sin Docker las rutas se usan tal cual.
"""

import os
import re
from pathlib import Path

MONTAJE = Path("/host_home")
SUBCARPETAS = ("scraping", "capturas", "cruce")
PREFIJO_CARPETA = "outputs_cruce_corrida_"

# CSIDL_DESKTOPDIRECTORY: el Escritorio real, aunque OneDrive lo haya movido
_CSIDL_ESCRITORIO = 0x10


def en_docker() -> bool:
    return bool(os.getenv("HOST_HOME")) and MONTAJE.is_dir()


def _es_windows(ruta: str) -> bool:
    return bool(re.match(r"^[A-Za-z]:", ruta)) or "\\" in ruta


def _normalizar(ruta: str) -> str:
    return ruta.strip().strip('"').replace("\\", "/").rstrip("/")


def unir(base: str, *partes: str) -> str:
    """Une partes con el separador de la ruta base (``\\`` si es de Windows)."""
    sep = "\\" if _es_windows(base) else "/"
    return sep.join([base.rstrip("\\/"), *partes])


def a_local(ruta: str) -> Path:
    """Ruta escrita por el usuario → ruta que puede usar este proceso.

    Lanza ``ValueError`` si no es absoluta o, en Docker, si queda fuera de la carpeta del usuario.
    """
    if not ruta or not ruta.strip():
        raise ValueError("Ruta vacía")
    if not en_docker():
        local = Path(ruta.strip().strip('"')).expanduser()
        if not local.is_absolute():
            raise ValueError(f"Usa una ruta completa (p. ej. {escritorio()}): {ruta}")
        return local
    home, normal = _normalizar(os.environ["HOST_HOME"]), _normalizar(ruta)
    if normal.lower() == home.lower() or normal.lower().startswith(home.lower() + "/"):
        return MONTAJE / normal[len(home):].lstrip("/")
    raise ValueError(f"Con Docker sólo se puede guardar dentro de {os.environ['HOST_HOME']}: {ruta}")


def a_host(local: Path) -> str:
    """Inversa de :func:`a_local`: ruta como la ve el usuario (para logs y mensajes)."""
    if en_docker():
        try:
            return unir(os.environ["HOST_HOME"], *Path(local).relative_to(MONTAJE).parts)
        except ValueError:
            pass
    return str(local)


def _escritorio_windows() -> str | None:
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, _CSIDL_ESCRITORIO, None, 0, buf) == 0:
            return buf.value
    except (AttributeError, OSError):
        pass
    return None


def escritorio() -> str:
    """Escritorio del usuario como ruta de su máquina."""
    if en_docker():
        # El lanzador (.exe) pasa el Escritorio real; si no, se busca dentro de la carpeta montada
        if os.getenv("HOST_DESKTOP"):
            return os.environ["HOST_DESKTOP"]
        home = os.environ["HOST_HOME"]
        for nombre in ("Desktop", "Escritorio", "OneDrive/Desktop", "OneDrive/Escritorio"):
            if (MONTAJE / nombre).is_dir():
                return unir(home, *nombre.split("/"))
        return home
    if os.name == "nt" and (ruta := _escritorio_windows()):
        return ruta
    for nombre in ("Desktop", "Escritorio"):
        if (Path.home() / nombre).is_dir():
            return str(Path.home() / nombre)
    return str(Path.home())


def salidas_por_defecto(corrida_id: str) -> dict[str, str]:
    """``<Escritorio>/outputs_cruce_corrida_<fecha_hora>/{scraping,capturas,cruce}``."""
    base = unir(escritorio(), f"{PREFIJO_CARPETA}{corrida_id}")
    return {tipo: unir(base, tipo) for tipo in SUBCARPETAS}
