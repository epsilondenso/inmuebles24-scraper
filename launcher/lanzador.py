"""Lanzador del flujo unificado: levanta el contenedor de Docker y abre la app en el navegador.

Se compila a ``Inmuebles24Cruce.exe`` con ``launcher/build_exe.ps1``. El .exe debe quedar en la raíz
del proyecto (junto a ``docker-compose.yml``). Sólo usa la biblioteca estándar.

Pasos:
1. Verifica que Docker esté instalado; si Docker Desktop no está corriendo, lo abre y espera.
2. ``docker compose up -d --build`` (la primera vez construye la imagen: varios minutos).
3. Espera a que la app responda y abre http://localhost:8501.
4. Al presionar Enter detiene el contenedor (cerrar la ventana lo deja corriendo).
"""

import os
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

URL_APP = "http://localhost:8501"
URL_SALUD = f"{URL_APP}/_stcore/health"
URL_DOCKER = "https://www.docker.com/products/docker-desktop/"
# Instalación para todos los usuarios (Program Files) o sólo para el usuario actual (AppData)
CARPETAS_DOCKER = [
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Docker" / "Docker",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "DockerDesktop",
]
DOCKER = "docker"
ESPERA_DOCKER_S = 180
ESPERA_APP_S = 300

# Listas que monta docker-compose.yml (se editan sin reconstruir la imagen)
LISTAS = ("urls_publicaciones.txt", "search_urls.txt", "search_list.txt")


def carpeta_proyecto() -> Path:
    """Carpeta con docker-compose.yml: la del .exe (o del script), o alguna superior."""
    base = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    for carpeta in (base, *base.parents):
        if (carpeta / "docker-compose.yml").exists():
            return carpeta
    salir(f"No se encontró docker-compose.yml junto a {base}. Coloca el lanzador en la carpeta del proyecto.")


def salir(mensaje: str, codigo: int = 1) -> None:
    print(f"\n{mensaje}")
    input("\nPresiona Enter para cerrar...")
    sys.exit(codigo)


def buscar_docker() -> str | None:
    """docker.exe del PATH o, si recién se instaló y el PATH no se actualizó, de la carpeta de Docker Desktop."""
    if shutil.which("docker"):
        return "docker"
    for carpeta in CARPETAS_DOCKER:
        exe = carpeta / "resources" / "bin" / "docker.exe"
        if exe.exists():
            # docker compose también necesita docker-credential-desktop.exe, que está en la misma carpeta
            os.environ["PATH"] = f"{exe.parent}{os.pathsep}{os.environ.get('PATH', '')}"
            return str(exe)
    return None


def docker_listo() -> bool:
    return subprocess.run([DOCKER, "info"], capture_output=True).returncode == 0


def asegurar_docker() -> None:
    global DOCKER
    DOCKER = buscar_docker()
    if not DOCKER:
        webbrowser.open(URL_DOCKER)
        salir("Docker no está instalado. Instala Docker Desktop (se abrió la página de descarga), "
              "reinicia la computadora y vuelve a abrir este programa.")
    if docker_listo():
        return
    print("Docker no está corriendo; abriendo Docker Desktop...")
    desktop = next((c / "Docker Desktop.exe" for c in CARPETAS_DOCKER if (c / "Docker Desktop.exe").exists()), None)
    if desktop:
        subprocess.Popen([str(desktop)])
    else:
        print("Abre Docker Desktop manualmente.")
    fin = time.time() + ESPERA_DOCKER_S
    while time.time() < fin:
        if docker_listo():
            print("Docker listo.")
            return
        time.sleep(3)
    salir(f"Docker no respondió en {ESPERA_DOCKER_S} s. Abre Docker Desktop, espera a que diga "
          "'Engine running' y vuelve a intentar.")


def escritorio() -> str:
    """Escritorio real del usuario (aunque OneDrive lo haya movido); igual que unificado/rutas.py."""
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0:
            return buf.value
    except (AttributeError, OSError):
        pass
    return str(Path.home() / "Desktop")


def app_lista() -> bool:
    try:
        with urllib.request.urlopen(URL_SALUD, timeout=3) as resp:
            return resp.status == 200
    except OSError:
        return False


def asegurar_listas(proyecto: Path) -> None:
    """docker-compose.yml monta estas listas; si una no existe Docker crearía una carpeta en su lugar.
    ``urls_publicaciones.txt`` no está en git (cada máquina tiene la suya): se crea vacía si falta."""
    for nombre in LISTAS:
        lista = proyecto / nombre
        if not lista.exists():
            lista.write_text("", encoding="utf-8")
            print(f"Se creó {lista} vacío (una entrada por línea; edítalo para agregar las tuyas).")


def main() -> None:
    print("=== Inmuebles24 · Scraper + cruce ===\n")
    proyecto = carpeta_proyecto()
    asegurar_docker()
    asegurar_listas(proyecto)

    # docker-compose.yml monta la carpeta del usuario para guardar los resultados (por defecto en el Escritorio)
    os.environ["HOST_HOME"] = str(Path.home())
    os.environ["HOST_DESKTOP"] = escritorio()

    print("Levantando el contenedor (la primera vez construye la imagen y tarda varios minutos)...\n")
    if subprocess.run([DOCKER, "compose", "up", "-d", "--build"], cwd=proyecto).returncode != 0:
        salir("No se pudo levantar el contenedor; revisa los mensajes de arriba.")

    print("\nEsperando a que la app responda...")
    fin = time.time() + ESPERA_APP_S
    while not app_lista():
        if time.time() > fin:
            salir(f"La app no respondió en {ESPERA_APP_S} s. Revisa: docker compose logs")
        time.sleep(2)

    webbrowser.open(URL_APP)
    print(f"\nApp abierta en {URL_APP}")
    print(f"Resultados: por defecto en {os.environ['HOST_DESKTOP']}\\outputs_cruce_corrida_<fecha_hora>")
    print("\nPresiona Enter para APAGAR la app (si hay una corrida en curso se interrumpe; "
          "se puede retomar después).")
    print("Si cierras esta ventana la app sigue corriendo en segundo plano.")
    input()
    print("Deteniendo el contenedor...")
    subprocess.run([DOCKER, "compose", "stop"], cwd=proyecto)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
