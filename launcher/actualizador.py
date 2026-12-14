"""Actualización automática del código desde GitHub, usada por el lanzador. Sólo usa la biblioteca estándar.

- Pregunta a la API de GitHub el último commit de ``RAMA``; si es distinto del instalado (``ARCHIVO_ESTADO``),
  descarga ese commit en .zip (repositorio público: no hace falta token ni git) y copia sus archivos sobre la
  carpeta del proyecto.
- No toca lo que no está en git (corridas, cachés, ``.env``, inventarios, ``urls_publicaciones.txt``).
- Las listas de ``PROTEGIDOS`` son de cada máquina: sólo se copian del repo si en la máquina no existen.
- Borra los archivos que se quitaron del repo desde la actualización anterior.
- Windows no deja sobrescribir el .exe en ejecución, pero sí renombrarlo: se renombra a ``<nombre>.old`` y se
  escribe el nuevo, que se usa la próxima vez (``limpiar_viejos`` borra el ``.old``).

La rama se puede cambiar con la variable de entorno ``INMUEBLES24_RAMA`` (p. ej. para probar una rama).
"""

import io
import json
import os
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

REPO = "epsilondenso/inmuebles24-scraper"
RAMA = os.environ.get("INMUEBLES24_RAMA", "main")
ARCHIVO_ESTADO = ".actualizacion.json"
PROTEGIDOS = {"urls_publicaciones.txt", "search_urls.txt", "search_list.txt"}
SUFIJO_VIEJO = ".old"
ESPERA_CONSULTA_S = 15
ESPERA_DESCARGA_S = 180


def _descargar(url: str, accept: str | None = None, timeout: float = ESPERA_CONSULTA_S) -> bytes:
    headers = {"User-Agent": "Inmuebles24Cruce-lanzador"}
    if accept:
        headers["Accept"] = accept
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as resp:
        return resp.read()


def estado(proyecto: Path) -> dict:
    """Versión instalada: ``sha`` del commit, ``fecha`` y ``archivos`` que trajo."""
    try:
        return json.loads((proyecto / ARCHIVO_ESTADO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ultimo_commit() -> str:
    """SHA del último commit de ``RAMA`` en GitHub. Lanza ``OSError`` sin conexión."""
    url = f"https://api.github.com/repos/{REPO}/commits/{RAMA}"
    return _descargar(url, accept="application/vnd.github.sha").decode().strip()


def pendiente(proyecto: Path) -> str | None:
    """SHA de la versión nueva, o ``None`` si la carpeta ya tiene la última."""
    sha = ultimo_commit()
    return None if sha == estado(proyecto).get("sha") else sha


def _archivos_del_zip(datos: bytes) -> dict[str, bytes]:
    """{ruta relativa (con /): contenido}, sin la carpeta raíz ``<repo>-<sha>/`` que agrega GitHub."""
    archivos: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(datos)) as z:
        for info in z.infolist():
            partes = PurePosixPath(info.filename).parts[1:]
            if info.is_dir() or not partes or ".." in partes:
                continue
            archivos["/".join(partes)] = z.read(info)
    if "docker-compose.yml" not in archivos:
        raise ValueError("la descarga no parece el proyecto (falta docker-compose.yml)")
    return archivos


def _escribir(destino: Path, contenido: bytes) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    try:
        destino.write_bytes(contenido)
    except PermissionError:
        # El .exe en ejecución: se aparta y se escribe el nuevo en su lugar
        os.replace(destino, destino.with_name(destino.name + SUFIJO_VIEJO))
        destino.write_bytes(contenido)


def aplicar(proyecto: Path, sha: str) -> list[str]:
    """Descarga el commit ``sha`` y actualiza la carpeta. Devuelve las rutas que cambiaron.

    Si falla a medias no guarda el estado, así que la próxima vez se vuelve a intentar completa.
    """
    archivos = _archivos_del_zip(_descargar(f"https://codeload.github.com/{REPO}/zip/{sha}",
                                            timeout=ESPERA_DESCARGA_S))
    cambiados = []
    for rel, contenido in sorted(archivos.items()):
        destino = proyecto / rel
        if rel in PROTEGIDOS and destino.exists():
            continue
        if destino.is_file() and destino.read_bytes() == contenido:
            continue
        _escribir(destino, contenido)
        cambiados.append(rel)

    for rel in sorted(set(estado(proyecto).get("archivos", [])) - archivos.keys() - PROTEGIDOS):
        destino = proyecto / rel
        if destino.is_file():
            destino.unlink()
            cambiados.append(f"{rel} (borrado)")

    (proyecto / ARCHIVO_ESTADO).write_text(json.dumps({
        "repo": REPO,
        "rama": RAMA,
        "sha": sha,
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "archivos": sorted(archivos),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return cambiados


def limpiar_viejos(proyecto: Path) -> None:
    """Borra los .exe apartados en una actualización anterior (ya no están en uso)."""
    for viejo in proyecto.glob(f"*{SUFIJO_VIEJO}"):
        try:
            viejo.unlink()
        except OSError:
            pass
