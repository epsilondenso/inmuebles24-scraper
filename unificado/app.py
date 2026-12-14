"""App local (Streamlit) del flujo unificado: elegir portales y límites, subir inventarios,
iniciar/detener/retomar corridas y seguir su avance. La pestaña "Sólo scraping" corre discover + extract
sobre una lista de URLs de búsqueda, sin capturas ni cruce.

Ejecutar (desde la raíz del proyecto):
    streamlit run unificado/app.py
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st  # noqa: E402

from unificado import ROOT  # noqa: E402
from unificado.config import Portal, cargar_config, leer_busquedas, leer_portales  # noqa: E402
from unificado.corrida import MODO_SCRAPING, Corrida  # noqa: E402
from unificado.rutas import PREFIJO_CARPETA, SUBCARPETAS, en_docker, escritorio, unir  # noqa: E402

REFRESCO_S = 2
LINEAS_LOG = 200

ETIQUETAS_FASE = {
    "iniciando": "Iniciando",
    "inventarios": "Preparando inventarios",
    "descubrimiento": "Descubriendo enlaces",
    "anuncios": "Extrayendo, capturando y cruzando anuncios",
    "terminado": "Terminada",
    "detenido": "Detenida",
    "error": "Detenida por un error",
}

st.set_page_config(page_title="Inmuebles24 · Scraper + cruce", page_icon="🏠", layout="wide")
cfg = cargar_config()


def _ruta_visible(path: Path) -> str:
    """Ruta relativa a la carpeta del proyecto (dentro de Docker la raíz es /app)."""
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def _limite(valor: int) -> int | None:
    return int(valor) or None


def _leer_texto(path: Path) -> str | None:
    return path.read_text(encoding="utf-8-sig") if path.exists() else None


def _etiqueta_fase(corrida: Corrida, fase: str | None) -> str:
    if fase == "anuncios" and corrida.modo == MODO_SCRAPING:
        return "Extrayendo datos de los anuncios"
    return ETIQUETAS_FASE.get(fase, "Sin iniciar")


def _cola_log(corrida: Corrida, n: int = LINEAS_LOG) -> str:
    if not corrida.log_path.exists():
        return "(sin log todavía)"
    lineas = corrida.log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lineas[-n:])


def _resumen(corrida: Corrida) -> str:
    est = corrida.estado
    portales = est.get("portales", {}).values()
    procesados = sum(p.get("procesados", 0) for p in portales)
    modo = "sólo scraping" if corrida.modo == MODO_SCRAPING else "scraping + cruce"
    return f"{corrida.id} · {modo} · {_etiqueta_fase(corrida, est.get('fase'))} · {procesados} anuncio(s)"


# --- avance ------------------------------------------------------------------

def mostrar_avance(corrida: Corrida, activa: bool) -> None:
    est = corrida.estado
    fase = est.get("fase")
    portales = est.get("portales", {})

    solo_scraping = corrida.modo == MODO_SCRAPING
    st.markdown(f"**Corrida {corrida.id}**{' (sólo scraping)' if solo_scraping else ''} — "
                f"{_etiqueta_fase(corrida, fase)}")
    if est.get("mensaje"):
        st.caption(est["mensaje"])
    if fase == "error":
        st.error(f"{est.get('error') or 'Error'}\n\nRevisa el log abajo. La corrida se puede retomar.")

    salidas = corrida.salidas()
    if salidas:
        st.caption("  \n".join(f"**{tipo.capitalize()}:** `{salidas[tipo]}`" for tipo in SUBCARPETAS if tipo in salidas))

    objetivos = [p.get("objetivo") for p in portales.values()]
    if portales and all(o is not None for o in objetivos):
        total = sum(objetivos)
        hechos = sum(p.get("procesados", 0) for p in portales.values())
        st.progress(hechos / total if total else 1.0, text=f"Total: {hechos}/{total} anuncios")

    for slug, p in portales.items():
        with st.container(border=True):
            limite = p.get("limite") or "todos"
            st.markdown(f"**{slug}** · límite: {limite}")
            objetivo = p.get("objetivo")
            if objetivo is None:
                st.progress(0.0, text=f"Descubriendo enlaces: {p.get('enlaces', 0)} encontrados")
            else:
                hechos = p.get("procesados", 0)
                st.progress(hechos / objetivo if objetivo else 1.0, text=f"{hechos}/{objetivo} anuncios")
            metricas = [("Enlaces descubiertos", "enlaces"), ("Procesados", "procesados"),
                        ("En inventario", "en_inventario"), ("Fallidos", "fallidos")]
            if solo_scraping:
                metricas.pop(2)
            for col, (etiqueta, clave) in zip(st.columns(4), metricas):
                col.metric(etiqueta, p.get(clave, 0))
            if not activa:
                try:
                    csv = corrida.csv_scraping(slug) if solo_scraping else corrida.csv_cruce(slug)
                except ValueError as exc:  # la carpeta ya no es accesible (p. ej. otra máquina)
                    st.warning(str(exc))
                    continue
                if csv.exists():
                    st.download_button(f"Descargar CSV {'de datos' if solo_scraping else 'del cruce'}",
                                       csv.read_bytes(), file_name=csv.name, mime="text/csv",
                                       key=f"csv_{corrida.id}_{slug}")

    with st.expander("Log", expanded=fase == "error"):
        st.code(_cola_log(corrida), language="log")
        if not activa and corrida.log_path.exists():
            st.download_button("Descargar log completo", corrida.log_path.read_bytes(),
                               file_name=f"{corrida.id}.log", key=f"log_{corrida.id}")


@st.fragment(run_every=REFRESCO_S)
def panel_activo(corrida: Corrida) -> None:
    """Se refresca solo mientras el worker corre; al terminar recarga la app completa."""
    if not corrida.en_ejecucion():
        st.rerun(scope="app")
    fase = corrida.estado.get("fase")
    c1, c2, _ = st.columns([1, 1, 4])
    if corrida.detener_solicitado():
        c1.button("Deteniendo...", disabled=True)
        st.info("Terminando el anuncio en curso; después se guarda todo y el proceso se detiene.")
    elif c1.button("⏹ Detener", type="primary"):
        if fase in ("iniciando", "inventarios"):
            # La geocodificación no revisa la bandera; su caché se guarda tras cada consulta
            corrida.forzar_detener()
        else:
            corrida.solicitar_detener()
        st.rerun(scope="app")
    if c2.button("Forzar detención", help="Cierra el proceso y el navegador de inmediato. "
                                         "El anuncio en curso se repite al retomar."):
        corrida.forzar_detener()
        st.rerun(scope="app")
    mostrar_avance(corrida, activa=True)


# --- formularios -------------------------------------------------------------

def formulario_nueva() -> None:
    portales = leer_portales(cfg.portals_file)
    if not portales:
        st.warning(f"No hay portales en `{_ruta_visible(cfg.portals_file)}` (una URL por línea).")
        return

    elegidos: list[Portal] = st.multiselect("Portales a scrapear", portales, default=portales,
                                            format_func=lambda p: p.slug)
    limites: dict[str, int] = {}
    if elegidos:
        st.caption("Límite de anuncios por portal (0 = todos los disponibles)")
        cols = st.columns(len(elegidos))
        for col, p in zip(cols, elegidos):
            limites[p.slug] = col.number_input(p.slug, min_value=0, value=0, step=10, key=f"lim_{p.slug}",
                                               help=p.url)

    archivos = st.file_uploader("Inventarios para cruzar (CSV o Excel)", type=["csv", "xlsx", "xls", "xlsm"],
                                accept_multiple_files=True)
    st.caption("Se detectan las columnas `#`, `ID PROP`/`Folio`, `Calle`, `Colonia`, `Municipio`, `Estado` "
               "sin importar mayúsculas; la URL de Google Maps se busca en cualquier columna.")

    st.markdown("**Carpetas de salida**")
    base = unir(escritorio(), f"{PREFIJO_CARPETA}<fecha_hora>")
    ayuda = "Deja vacío para usar la carpeta por defecto."
    if en_docker():
        ayuda += f" Deben quedar dentro de `{os.environ['HOST_HOME']}`."
    st.caption(ayuda)
    salidas = {tipo: st.text_input(f"{tipo.capitalize()}", placeholder=unir(base, tipo), key=f"salida_{tipo}")
               for tipo in SUBCARPETAS}

    if st.button("▶ Iniciar corrida", type="primary", disabled=not (elegidos and archivos)):
        try:
            corrida = Corrida.nueva(cfg.runs_directory, [(p, _limite(limites[p.slug])) for p in elegidos],
                                    [(a.name, a.getvalue()) for a in archivos], salidas)
        except ValueError as exc:
            st.error(str(exc))
            return
        corrida.iniciar()
        st.rerun()


def formulario_scraping() -> None:
    st.caption("Recorre todas las páginas de resultados de cada URL de búsqueda (discover) y extrae los datos de "
               "sus anuncios (extract), sin capturas ni cruce. Un CSV por URL, nombrado con la misma línea del "
               "archivo de nombres.")
    c1, c2 = st.columns(2)
    arch_urls = c1.file_uploader("URLs de búsqueda (.txt, una por línea)", type=["txt"], key="busq_urls",
                                 help=f"Si no subes ninguno se usa `{_ruta_visible(cfg.search_urls_file)}`.")
    arch_nombres = c2.file_uploader("Nombres (.txt, uno por línea, en el mismo orden)", type=["txt"],
                                    key="busq_nombres",
                                    help=f"Si no subes ninguno se usa `{_ruta_visible(cfg.search_names_file)}`. "
                                         "Sin nombres, cada CSV se nombra a partir de su URL.")
    texto_urls = arch_urls.getvalue().decode("utf-8-sig") if arch_urls else _leer_texto(cfg.search_urls_file)
    texto_nombres = (arch_nombres.getvalue().decode("utf-8-sig") if arch_nombres
                     else _leer_texto(cfg.search_names_file))
    origen_urls = arch_urls.name if arch_urls else _ruta_visible(cfg.search_urls_file)
    origen_nombres = (arch_nombres.name if arch_nombres else
                      _ruta_visible(cfg.search_names_file) if texto_nombres is not None else "(ninguno)")
    st.caption(f"URLs: `{origen_urls}` · Nombres: `{origen_nombres}`")
    try:
        busquedas = leer_busquedas(texto_urls or "", texto_nombres)
    except ValueError as exc:
        st.error(str(exc))
        return
    if not busquedas:
        st.warning(f"No hay URLs en `{origen_urls}` (una URL de resultados de Inmuebles24 por línea).")
        return

    elegidas: list[Portal] = st.multiselect("Búsquedas a scrapear", busquedas, default=busquedas,
                                            format_func=lambda p: p.slug, key="busq_elegidas")
    with st.expander(f"Ver URLs ({len(elegidas)})"):
        st.dataframe([{"nombre": p.slug, "url": p.url} for p in elegidas], hide_index=True)
    limite = st.number_input("Límite de anuncios por búsqueda (0 = todos los disponibles)", min_value=0, value=0,
                             step=10, key="busq_limite")

    base = unir(escritorio(), f"{PREFIJO_CARPETA}<fecha_hora>")
    ayuda = "Deja vacío para usar la carpeta por defecto; cada búsqueda tiene su subcarpeta."
    if en_docker():
        ayuda += f" Debe quedar dentro de `{os.environ['HOST_HOME']}`."
    carpeta = st.text_input("Carpeta de salida", placeholder=unir(base, "scraping"), key="busq_salida")
    st.caption(ayuda)

    if st.button("▶ Iniciar scraping", type="primary", disabled=not elegidas, key="busq_iniciar"):
        try:
            corrida = Corrida.nueva(cfg.runs_directory, [(p, _limite(limite)) for p in elegidas], [],
                                    {"scraping": carpeta}, modo=MODO_SCRAPING)
        except ValueError as exc:
            st.error(str(exc))
            return
        corrida.iniciar()
        st.rerun()


def formulario_retomar() -> None:
    corridas = Corrida.listar(cfg.runs_directory)
    if not corridas:
        st.info("Todavía no hay corridas.")
        return
    corrida = st.selectbox("Corrida", corridas, format_func=_resumen)
    params = corrida.parametros

    portales = params.get("portales", [])
    if corrida.modo == MODO_SCRAPING:
        st.caption(f"Sólo scraping · {len(portales)} búsqueda(s): " + ", ".join(p["slug"] for p in portales))
        st.caption("Puedes cambiar el límite antes de retomar (0 = todos los disponibles).")
        limite = _limite(st.number_input("Límite de anuncios por búsqueda", min_value=0,
                                         value=portales[0].get("limite") or 0 if portales else 0, step=10,
                                         key=f"ret_{corrida.id}_limite"))
        for p in portales:
            p["limite"] = limite
    else:
        st.caption("Inventarios: " + ", ".join(Path(r).name for r in params.get("inventarios", [])))
        st.caption("Puedes cambiar los límites antes de retomar (0 = todos los disponibles).")
        cols = st.columns(len(portales))
        for col, p in zip(cols, portales):
            p["limite"] = _limite(col.number_input(p["slug"], min_value=0, value=p.get("limite") or 0, step=10,
                                                   key=f"ret_{corrida.id}_{p['slug']}", help=p["url"]))

    if st.button("▶ Retomar corrida", type="primary"):
        corrida.guardar_parametros(params)
        corrida.iniciar()
        st.rerun()

    st.divider()
    mostrar_avance(corrida, activa=False)


# --- página ------------------------------------------------------------------

st.title("Inmuebles24 · Scraper + cruce de inventarios")
st.caption("Descubre los anuncios de cada portal, extrae sus datos, toma la captura y verifica si la "
           "propiedad está en los inventarios. Un CSV por portal.")

activa = next((c for c in Corrida.listar(cfg.runs_directory) if c.en_ejecucion()), None)
if activa:
    panel_activo(activa)
else:
    tab_nueva, tab_scraping, tab_retomar = st.tabs(["Nueva corrida (scraping + cruce)", "Sólo scraping",
                                                    "Retomar / ver corridas"])
    with tab_nueva:
        formulario_nueva()
    with tab_scraping:
        formulario_scraping()
    with tab_retomar:
        formulario_retomar()
