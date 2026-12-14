# Inmuebles24 Real Estate Scraper (Nuevo León, Mexico)

Fully automated Python pipeline that collects property listings from [Inmuebles24.com](https://www.inmuebles24.com) for **Nuevo León** — both **sale** and **rent** — and exports structured data to Excel/CSV.

Built as a production-style alternative to a manual Octoparse workflow: **no manual browsing, no copy-paste, no clicking through pages by hand.** You run one command; the scraper handles pagination, detail pages, Cloudflare, checkpoints, and deduplication.

---

## What it does

| Phase | What happens automatically | Output |
|-------|---------------------------|--------|
| **1. URL discovery** | Walks search result pages (`pagina-1`, `pagina-2`, …) for sale & rent | `property_urls.jsonl` |
| **2. Detail extraction** | Visits each listing URL and parses structured fields | `properties.xlsx` + `properties.csv` |

You never need to open the website yourself, scroll listings manually, or export data by hand.

---

## Key features

- **End-to-end automation** — discover hundreds of URLs, then scrape thousands of detail pages unattended
- **Cloudflare-aware** — uses [DrissionPage](https://github.com/g1879/DrissionPage) with real Chrome (not brittle HTTP-only requests)
- **Rich field extraction** — parses embedded `avisoInfo` JavaScript on detail pages (price, coords, WhatsApp, advertiser, m², images, etc.)
- **Resume & checkpoint** — interrupted runs continue from the last page/index
- **Deduplication** — by property URL and `listing_id`
- **Configurable** — search URLs, page limits, session rotation via `config.yaml`
- **No secrets in code** — proxies and tuning via `.env` only (never committed)

---

## Architecture

```mermaid
flowchart LR
    A[config.yaml] --> B[main.py CLI]
    B --> C[Phase 1: discover]
    B --> D[Phase 2: extract]
    C --> E[DrissionPage / Chrome]
    D --> E
    E --> F[Inmuebles24.com]
    C --> G[property_urls.jsonl]
    D --> H[parsers.py]
    H --> I[properties.csv / .xlsx]
    B --> J[checkpoint.json]
```

---

## Tech stack

- **Python 3.10+**
- **DrissionPage** — browser automation that passes Cloudflare on Inmuebles24
- **BeautifulSoup + regex** — HTML/JSON-LD/`avisoInfo` parsing
- **pandas / openpyxl** — export
- **PyYAML / python-dotenv** — config

---

## Extracted fields (30+)

`url`, `listing_id`, `listing_code`, `listing_type`, `title`, `description`, `price`, `currency`, `operation`, `property_type`, `location`, `neighborhood`, `city`, `state`, `latitude`, `longitude`, `bedrooms`, `bathrooms`, `built_m2`, `land_m2`, `parking`, `maintenance_expenses`, `whatsapp`, `phone`, `advertiser_name`, `advertiser_id`, `advertiser_url`, `published_date`, `image_urls`, `scraped_at`

See [`docs/sample_output_columns.json`](docs/sample_output_columns.json) for an example row shape (synthetic data only).

---

## Quick start

```bash
git clone https://github.com/Haseeb536/inmuebles24-scraper.git
cd inmuebles24-scraper
pip install -r requirements.txt
copy .env.example .env   # Windows — use cp on macOS/Linux
python main.py proof-test
```

**Requirements:** Google Chrome installed locally.

---

## Commands

```bash
python main.py discover          # Phase 1 — collect listing URLs
python main.py extract           # Phase 2 — scrape property details
python main.py run               # Both phases
python main.py resume            # Continue after interruption
python main.py status            # Checkpoint progress
python main.py proof-test        # Small validation run (7 pages × 2 types, 25 details)

# Re-scrape with improved parser (replaces export)
python main.py extract --force --output-dir output/proof_test
```

---

## Configuration

**`config.yaml`** — search URLs, pagination, session rotation, output paths.

**`.env`** (local only, gitignored):

```env
HEADLESS=false
REQUEST_DELAY_MIN=2
REQUEST_DELAY_MAX=5
CF_MANUAL_WAIT_SEC=120
# PROXY_SERVER=http://user:pass@host:port
```

---

## How automation works (no manual steps)

1. **Listing pages** — the scraper opens each search URL, waits for Cloudflare if needed, and reads listing URLs from JSON-LD `mainEntity` (no manual scrolling).
2. **Detail pages** — each property URL is opened in sequence with random delays and periodic browser restarts to reduce blocks.
3. **Parsing** — fields are read from the page's embedded `avisoInfo` object (primary source), not from copy-pasted visible text.
4. **Persistence** — URLs and details append to disk; duplicates are skipped; checkpoints allow multi-hour runs.

---

## Project structure

```
├── main.py              # CLI entry point
├── config.yaml          # Search URLs & scraping settings
├── requirements.txt
├── .env.example         # Template (safe to commit)
├── scraper/
│   ├── browser.py       # DrissionPage session + Cloudflare handling
│   ├── discover.py      # Phase 1 — URL collection
│   ├── extract.py       # Phase 2 — detail scraping
│   ├── parsers.py       # Field extraction from page source
│   └── storage.py       # Checkpoint, dedup, export
└── docs/
    └── sample_output_columns.json
```

---

## Security & privacy

This repository intentionally **does not** include:

- `.env` files or proxy credentials
- Browser cookies / Chrome profiles
- Scraped listing exports (`output/`, `.csv`, `.xlsx`)
- Real phone numbers or client data

All sensitive/runtime artifacts are listed in [`.gitignore`](.gitignore).

---

## Disclaimer

This tool is for educational and portfolio purposes. Respect [Inmuebles24](https://www.inmuebles24.com) terms of service, robots policies, and applicable data laws. Use reasonable request rates; do not overload the site.

---

## License

[MIT](LICENSE)

---

## Flujo unificado: scraper + cruce de inventarios (app local)

Une este scraper con el proyecto de cruce ([`cruce_i24_inmov/`](cruce_i24_inmov/README.md)) para
encontrar **propiedades publicadas en portales de Inmuebles24 que no están en los inventarios internos**, sin
mover archivos a mano. Se usa desde una app local de Streamlit que corre dentro de Docker y se abre con un `.exe`.

### Qué hace

Para cada portal (página de inmobiliaria) de `urls_publicaciones.txt`:

| Paso | Qué ocurre | Código reutilizado |
|------|-----------|--------------------|
| **1. Descubrimiento** | Recorre las páginas del portal y junta los enlaces de todos sus anuncios (o hasta el límite). Termina en la última página: el sitio redirige las páginas que no existen a la última, y eso se detecta. | `scraper/discover.py` |
| **2. Por anuncio** | Abre el anuncio **una sola vez** y: extrae sus datos, toma la captura y lo cruza contra los inventarios. Guarda una fila en el CSV del portal. | `scraper/parsers.py`, `scraper/screenshots.py`, `cruce` (`Cruzador`) |
| **3. Repite** | Sigue con el siguiente anuncio hasta terminar la lista. | |

Antes del paso 1 se preparan los inventarios (detección de columnas y geocodificación con Nominatim, como en el
proyecto de cruce). Todo se puede **detener en cualquier momento y retomar** desde donde se quedó.

La pestaña **Sólo scraping** hace los pasos 1 y 2 sin capturas ni cruce (el equivalente a `main.py discover` +
`extract`, como en `run2.sh`) sobre una lista de URLs de búsqueda: por defecto
[`search_urls.txt`](search_urls.txt), y cada CSV se nombra con la misma línea de [`search_list.txt`](search_list.txt).

### Ejecutar en otra máquina (Windows)

**Requisitos:** [Docker Desktop](https://www.docker.com/products/docker-desktop/) instalado (con WSL 2, la opción
por defecto del instalador). No hace falta Python ni Chrome: van dentro del contenedor.

1. Copia la carpeta del proyecto (con `Inmuebles24Cruce.exe` en la raíz, junto a `docker-compose.yml`) **sin la
   carpeta `.git`** (si la copias, bórrala en la copia: con `.git` no hay actualización automática). Así la máquina
   empieza con tus listas (`urls_publicaciones.txt`, `search_urls.txt`, `search_list.txt`).
2. Doble clic en **`Inmuebles24Cruce.exe`**. El lanzador:
   - verifica Docker y abre Docker Desktop si no está corriendo (lo encuentra aunque se haya instalado sólo para
     el usuario actual o el PATH aún no se haya actualizado);
   - **actualiza el código desde GitHub** si hay una versión nueva en `main` (ver abajo);
   - construye y levanta el contenedor (`docker compose up -d --build`; **la primera vez tarda varios minutos**,
     las siguientes segundos);
   - abre la app en el navegador: <http://localhost:8501>.
3. Para apagar la app, presiona **Enter** en la ventana del lanzador. Si cierras la ventana, la app sigue
   corriendo en segundo plano (se vuelve a abrir en <http://localhost:8501> o con el `.exe`).

**Actualización automática** ([`launcher/actualizador.py`](launcher/actualizador.py)): al abrirse, el `.exe` pregunta
a GitHub el último commit de `main` de `epsilondenso/inmuebles24-scraper` (repositorio público: no hace falta token
ni git). Si es distinto del instalado, lo descarga y lo copia sobre la carpeta; después `docker compose up --build`
reconstruye la imagen con el código nuevo. Para publicar un cambio en todas las máquinas basta con hacer push a
`main`.

- **No se tocan**: las listas de cada máquina (`urls_publicaciones.txt`, `search_urls.txt`, `search_list.txt`;
  sólo se crean si faltan), las corridas, la caché, `.env` ni los inventarios.
- Se borran los archivos que se quitaron del repo. La versión instalada queda en `.actualizacion.json`.
- Si hay una corrida en curso, pregunta antes de actualizar (reconstruir el contenedor la interrumpe; se puede
  retomar).
- Sin internet o si GitHub falla, sigue con la versión instalada y lo reintenta la próxima vez.
- **El propio `.exe` también se actualiza** si en `main` hay uno nuevo (se aparta el que está corriendo como
  `.old`); el nuevo se usa a partir de la siguiente vez. Por eso, si cambias `launcher/`, recompila el `.exe` y
  súbelo junto con el código.
- En la carpeta de desarrollo (con `.git`) no se actualiza: ahí se usa `git pull`. Para probar otra rama sin
  fusionarla, define la variable de entorno `INMUEBLES24_RAMA` antes de abrir el `.exe`.

**Generar el `.exe`** (en una máquina con Python; queda en la raíz del proyecto):

```powershell
powershell -ExecutionPolicy Bypass -File launcher\build_exe.ps1
```

**Sin `.exe`** (cualquier sistema con Docker):

```bash
docker compose up -d --build     # abre http://localhost:8501
docker compose stop              # apagar
```

**Sin Docker** (desarrollo; requiere Python 3.10+ y Chrome):

```bash
pip install -r requirements-unificado.txt
streamlit run unificado/app.py
```

### Uso de la app

- **Nueva corrida**
  - *Portales a scrapear*: uno o ambos (salen de `urls_publicaciones.txt`; para agregar un portal, agrega su URL en
    una línea nueva — no hace falta reconstruir la imagen). Este archivo **no está en git**: cada máquina tiene el
    suyo (se copia con la carpeta del proyecto). Si no existe, el `.exe` lo crea vacío.
  - *Límite de anuncios por portal*: `0` = todos los disponibles.
  - *Inventarios*: uno o más CSV/Excel. Las columnas `#`, `ID PROP`/`Folio`, `Calle`, `Colonia`, `Municipio`,
    `Estado` (y `lat`/`lon` si existen) se detectan sin importar mayúsculas ni acentos; la URL de Google Maps se
    busca en cualquier columna, igual que en el cruce original. Se guarda una copia en la corrida.
  - *Carpetas de salida*: `scraping`, `capturas` y `cruce`; vacías = en el Escritorio (ver *Resultados*).
- **Sólo scraping**
  - *URLs de búsqueda* y *Nombres*: dos `.txt` que se corresponden línea por línea (la línea 7 de las URLs se
    guarda con el nombre de la línea 7). Si no subes archivos se usan `search_urls.txt` y `search_list.txt` del
    proyecto (se pueden editar sin reconstruir la imagen). Sin nombres, cada CSV se nombra a partir de su URL; si
    las cantidades no coinciden, la app lo indica y no inicia.
  - *Búsquedas a scrapear*: todas por defecto; quita las que no quieras.
  - *Límite de anuncios por búsqueda*: el mismo para todas; `0` = todos los disponibles.
  - *Carpeta de salida*: vacía = `<Escritorio>/outputs_cruce_corrida_<AAAAMMDD_HHMMSS>/scraping` (ver *Resultados*).
- **Avance**: barra total y una por portal o búsqueda (enlaces descubiertos, procesados, en inventario, fallidos) y el log
  en vivo. La página se actualiza sola cada 2 s.
- **⏹ Detener**: termina el anuncio en curso, guarda y se detiene. **Forzar detención** cierra el proceso y el
  navegador de inmediato (el anuncio en curso se repite al retomar).
- **Retomar / ver corridas**: lista las corridas de ambos tipos. Elige una, ajusta los límites si quieres (p. ej.
  pasar de una prueba de 10 a todos) y pulsa *Retomar*. Se saltan los anuncios que ya están en el CSV y se reintentan
  los fallidos. Aquí también se ve el resultado, el log y se descargan los CSV.

Sólo corre una corrida a la vez (comparten el navegador).

### Resultados

Por defecto, en el **Escritorio**, en una carpeta por corrida con tres subcarpetas:

```
<Escritorio>/outputs_cruce_corrida_<AAAAMMDD_HHMMSS>/
├── scraping/<portal>/           p. ej. inmobiliaria-ejemplo_123456789
│   ├── datos_<portal>.csv       Datos extraídos de cada anuncio (columnas del scraper)
│   └── urls.jsonl, checkpoint.json   Enlaces descubiertos y avance (para retomar)
├── capturas/<portal>/
│   └── 0001_<listing_id>.png, 0002_...
└── cruce/
    └── cruce_<portal>.csv       Datos + resultado del cruce + nombre de la captura
```

En una corrida de **Sólo scraping** sólo existe `scraping/`, con una subcarpeta por búsqueda nombrada como en
`search_list.txt` (espacios → `_`): p. ej. `scraping/Nuevo_León/datos_Nuevo_León.csv`.

En *Nueva corrida → Carpetas de salida* se puede elegir otra carpeta para cada una (vacío = la de arriba).
**Con Docker deben quedar dentro de la carpeta del usuario** (`C:\Users\<usuario>`), porque es lo único del disco
que ve el contenedor (ver [`unificado/rutas.py`](unificado/rutas.py)); la app rechaza otras rutas al iniciar.

El control de cada corrida queda en la carpeta del proyecto, `output/unificado/corridas/<AAAAMMDD_HHMMSS>/`, para
poder listarla y retomarla sin importar dónde estén los resultados:

```
corrida.json      Parámetros: modo (cruce / scraping), portales o búsquedas, límites, inventarios, carpetas
estado.json       Avance (lo lee la app)
corrida.log       Log completo, incluidos los errores que detienen el proceso
inventarios/      Copia de los inventarios subidos
```

Columnas de `cruce_<portal>.csv` (UTF-8 con BOM, se abre bien en Excel):

| Columnas | Origen |
|---|---|
| `fila` | Número del anuncio en el portal (orden de descubrimiento). Las capturas empiezan con este número: la fila `12` es `0012_<listing_id>.png`. También está en `datos_<portal>.csv`. |
| `url` … `source_page` | Datos del anuncio, mismas columnas que el scraper (`OUTPUT_COLUMNS`). |
| `en_inventario` | `Sí`/`No`, justo después de `location`, como en el cruce original. |
| `inv_regla` … `inv_distancia_m` | Detalle de la coincidencia (ver [README del cruce](cruce_i24_inmov/README.md#columnas-de-salida)). |
| `captura` | Nombre del archivo de la captura en `capturas/<portal>/`. |
| `captura_recortada` | `Sí` si se recortó en "Cód. Inmuebles24 / Cómo evitar fraudes"; `No` si se guardó la página completa porque no se encontró la marca. |

> **No dejes el CSV abierto en Excel mientras corre**: Windows bloquea el archivo. El proceso reintenta durante un
> minuto y, si sigue bloqueado, se detiene con un error en el log (se puede retomar).

### Log y errores

- Cada corrida escribe `corrida.log` (visible en la app y descargable).
- Un anuncio que falla se registra con su traza y se salta; se reintenta al retomar.
- La corrida **se detiene con error** (fase *Detenida por un error*, mensaje en la app y traza en el log) si:
  Cloudflare bloquea `max_consecutive_blocks` veces seguidas (espera 60 s entre intentos), fallan
  `max_consecutive_errors` anuncios seguidos, no se puede escribir el CSV, o hay un error inesperado
  (p. ej. un inventario sin el formato esperado). En todos los casos se puede retomar.

### Configuración

Sección `unificado` de [`config.yaml`](config.yaml) (no la tocan `run2.sh` ni `main.py`):

| Clave | Uso |
|---|---|
| `portals_file` | Archivo con las URLs de los portales (`urls_publicaciones.txt`). |
| `search_urls_file`, `search_names_file` | Archivos por defecto de *Sólo scraping*: URLs de búsqueda (`search_urls.txt`) y sus nombres, misma línea (`search_list.txt`). |
| `runs_directory` | Control de las corridas (parámetros, estado, log). Con Docker debe quedar dentro de `output/unificado/` (volumen montado). Los resultados van a las carpetas elegidas en la app. |
| `cache_directory` | Caché de Nominatim. La primera vez se copia `cruce_i24_inmov/cache/nominatim.json` si existe (no está en git porque contiene direcciones de los inventarios; sin ella, la primera preparación de cada inventario geocodifica de cero). |
| `max_listing_pages` | Páginas máximas por portal (`null` = todas). |
| `listing_pages_per_session`, `details_per_session` | Reinicio del navegador (anti-bot), como en el scraper. |
| `max_consecutive_blocks`, `max_consecutive_errors` | Cuándo detener la corrida (ver *Log y errores*). |

El ritmo de las peticiones (`REQUEST_DELAY_MIN/MAX`, `CF_MANUAL_WAIT_SEC`) se toma de `.env` sin Docker, y de las
variables `ENV` del [`Dockerfile`](Dockerfile) con Docker. En Docker, Chromium corre con ventana dentro de una
pantalla virtual (Xvfb, arrancada por [`docker/entrypoint.sh`](docker/entrypoint.sh)), porque Cloudflare bloquea más
a los navegadores headless. El perfil del navegador vive dentro del contenedor y se reinicia al reconstruir la
imagen; por eso las capturas aceptan el aviso de cookies si aparece (si no, tapa el precio).

### Estructura

```
├── Inmuebles24Cruce.exe     # Lanzador (se genera con launcher/build_exe.ps1)
├── Dockerfile, docker-compose.yml, .dockerignore
├── docker/entrypoint.sh     # Arranque del contenedor: Xvfb + Streamlit
├── requirements-unificado.txt
├── urls_publicaciones.txt   # Portales (una URL por línea; local, fuera de git)
├── search_urls.txt, search_list.txt   # Búsquedas de "Sólo scraping" y sus nombres (también los usa run2.sh)
├── launcher/
│   ├── lanzador.py          # Docker → actualización → contenedor → abre la app
│   ├── actualizador.py      # Descarga la última versión de main desde GitHub
│   └── build_exe.ps1        # Compila el lanzador con PyInstaller
├── unificado/
│   ├── app.py               # App de Streamlit
│   ├── config.py            # Sección `unificado` de config.yaml, lista de portales y de búsquedas
│   ├── corrida.py           # Corrida: parámetros, estado, bandera DETENER, proceso, carpetas de salida
│   ├── rutas.py             # Carpetas de salida por defecto (Escritorio) y traducción de rutas en Docker
│   ├── inventarios.py       # Detección de columnas y armado del Cruzador
│   ├── pipeline.py          # Descubrimiento + extracción/captura/cruce por anuncio (o sólo extracción), reanudable
│   └── worker.py            # Proceso en segundo plano: python -m unificado.worker <corrida>
├── scraper/screenshots.py   # Lógica de capturas (antes en scripts/screenshot_listings.py)
└── cruce_i24_inmov/  # Proyecto de cruce (se importa desde src/)
```

Cambios a código existente para reutilizarlo: `Storage` acepta nombres de archivo propios (un almacenamiento por
portal); `discover_urls` acepta `should_stop` y marca `discover_done` al terminar; `BrowserSession` lee
`CHROME_PATH`/`CHROME_EXTRA_ARGS`; las capturas se movieron a `scraper/screenshots.py` (el script sigue igual); y
`Cruzador.cruzar_uno` cruza un solo anuncio. Los comandos de `main.py`, `run2.sh` y `scripts/` funcionan como antes.

### Limitaciones

- Al retomar, un portal cuyo descubrimiento ya terminó no se vuelve a recorrer: para incluir anuncios nuevos,
  inicia una **nueva corrida**.
- La primera preparación de un inventario nuevo geocodifica con Nominatim a ~1 consulta/s (minutos); las
  siguientes usan la caché.
- Con Docker no hay una persona que resuelva un reto de Cloudflare a mano: si el sitio bloquea, la corrida espera,
  reintenta y, si persiste, se detiene para retomarla más tarde.
