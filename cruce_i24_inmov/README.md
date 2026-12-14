# Cruce de ventas contra inventario

Identifica qué propiedades publicadas (extraído de inmuebles24) **no** están en uno o
más inventarios, cruzando por coordenadas y dirección.

El resultado es una copia del archivo de ventas con la columna `en_inventario` (`Sí`/`No`) justo después de
`location`, más columnas de detalle al final para revisar cada coincidencia.

## Requisitos

- Python 3.10+
- Dependencias: `pip install -r requirements.txt`

## Uso
  
```bash
python main.py --ventas ventas4_lat_long.xlsx --inventario inventario.csv
```

Varios inventarios a la vez (se concatenan y se cruza contra todos):

```bash
python main.py --ventas ventas4_lat_long.xlsx \
    --inventario inventario.csv otro_inventario.xlsx \
    --salida resultado.csv
```

| Opción | Descripción |
|---|---|
| `--ventas` | Excel/CSV de ventas. Debe tener `location`, `latitude`, `longitude`. |
| `--inventario` | Uno o más CSV/Excel de inventario (formato del inventario interno, ver abajo). |
| `--salida` | CSV de salida. Por defecto `<ventas>_cruce_inventario.csv`. |
| `--cache-dir` | Carpeta de la caché de geocodificación (por defecto `cache/`). |
| `--offline` | No consulta Nominatim; usa sólo la caché. Útil para repetir el cruce al ajustar reglas. |
| `-v` | Logs de depuración. |

El programa informa en consola el avance de cada etapa (carga, origen de las coordenadas, progreso de la
geocodificación y del cruce, conteos por regla y resumen final).

> **Tiempo:** la primera corrida geocodifica con Nominatim las direcciones sin coordenadas, a ~1 consulta/s
> (≈10 min para el inventario interno). Las respuestas se guardan en `cache/nominatim.json` (fuera de git: contiene direcciones de los inventarios), así que las
> siguientes corridas tardan segundos. Si se interrumpe, al volver a correr continúa donde se quedó.

## Columnas de salida

| Columna | Contenido |
|---|---|
| `en_inventario` | `Sí` / `No` |
| `inv_regla` | Regla que produjo la coincidencia (ver *Lógica*) |
| `inv_archivo` | Inventario donde se encontró (nombre del archivo sin extensión) |
| `inv_num`, `inv_id_prop` | `#` e `ID PROP` de la propiedad del inventario |
| `inv_direccion` | Dirección del inventario (texto de la URL \| columna `CALLE`) |
| `inv_fuente_coord` | Origen de la coordenada del inventario: `columna`, `url`, `nominatim_calle`, `nominatim_colonia`, `nominatim_municipio` |
| `inv_distancia_m` | Distancia en metros entre ambas coordenadas |

## Lógica

### 1. Coordenadas del inventario (`cruce/inventario.py`, `cruce/maps_url.py`)

1. Se busca la URL de Google Maps **en cualquier columna** de la fila, porque el CSV del inventario interno tiene filas
   desalineadas (la URL cae en `GANANCIA`, `EXPTE.`…).
2. Se extraen las coordenadas de la URL, por orden de preferencia: `!3d<lat>!4d<lon>` (pin del lugar),
   `@lat,lon` (centro del mapa) y `?q=/query=/ll=lat,lon`. Se descartan las que caen fuera de México.
3. Si la URL sólo trae una dirección (`/maps/search/?api=1&query=...`), se limpia (se quitan lote, manzana, depto,
   interior, etc.) y se geocodifica con Nominatim, de más a menos precisa: calle+colonia+municipio → calle+municipio
   → colonia → municipio (`cruce/geocoding.py`). Las coordenadas a nivel colonia/municipio son aproximadas.

### 2. Cruce (`cruce/matching.py`, umbrales en `cruce/config.py`)

Para cada propiedad de ventas se recorre el inventario de la más cercana a la más lejana (hasta 15 km) y se calcula:

- **Distancia** haversine en metros.
- **Similitud de calle**: fracción de palabras del nombre de la calle de ventas (sin tipo de vialidad, artículos ni
  números) presentes en la dirección del inventario, tolerando erratas (`Gutenberg` ≈ `Gutemberg`).
- **Mismo número**: algún número de la dirección de ventas aparece en la del inventario.
- **Conflicto de número**: ambas traen número y ninguno coincide (misma calle, otra propiedad).

Reglas (la distancia sola no basta: varias publicaciones de ventas comparten coordenada y las geocodificadas son
aproximadas):

| Regla | Condición |
|---|---|
| `coord+calle` | ≤ 150 m, sin conflicto de número y (similitud ≥ 0.5 o mismo número) |
| `calle+numero` | similitud ≥ 0.75 y mismo número, a ≤ 5 km (≤ 15 km si la coordenada del inventario es aproximada) |
| `calle_sin_numero` | ventas no trae número, similitud ≥ 0.75 y ≤ 300 m |
| `coord_exacta` | ≤ 25 m de una coordenada tomada de la URL, sin conflicto de número |

Se toma la coincidencia más cercana, salvo que más lejos aparezca una con calle **y** número iguales, que tiene
prioridad.

### Limitaciones

- Varias publicaciones de ventas pueden apuntar a la misma propiedad del inventario (mismo edificio); sin número de
  departamento no se distinguen y todas quedan como `Sí`.
- Las filas de ventas sin coordenadas quedan como `No`.
- La calidad del cruce para inventarios sin coordenadas en la URL depende de Nominatim.

## Uso desde Python

Para inventarios con otras columnas, o para ajustar los umbrales:

```python
import pandas as pd
from cruce import ColumnasInventario, Cruzador, NominatimGeocoder, ReglasCruce, cargar_ventas, preparar_inventario
from cruce.archivos import leer_tabla

geocoder = NominatimGeocoder("cache/nominatim.json")
inv_a = preparar_inventario(leer_tabla("inventario.csv", dtype=str), "inventario",
                            geocoder=geocoder)
# Otro inventario que ya trae lat/lon y otros nombres de columna
columnas_b = ColumnasInventario(num=None, id_prop="clave", calle="direccion", colonia="colonia",
                                municipio="alcaldia", estado="estado", lat="lat", lon="lng")
inv_b = preparar_inventario(leer_tabla("otro.xlsx", dtype=str), "otro", columnas_b, geocoder)

ventas = cargar_ventas("ventas4_lat_long.xlsx")
resultado = Cruzador(pd.concat([inv_a, inv_b], ignore_index=True), ReglasCruce(dist_coord_calle_m=100)).cruzar(ventas)

# Una sola propiedad (lo usa el flujo unificado del scraper, que cruza cada anuncio al extraerlo)
Cruzador(inv_a).cruzar_uno("Av. Insurgentes Sur 1234", 19.37, -99.17)  # {"en_inventario": "No", "inv_regla": None, ...}
```

## Estructura

```
main.py               CLI: orquesta el proceso y muestra el avance
cruce/
  config.py           ReglasCruce: umbrales de distancia y similitud
  archivos.py         Lectura CSV/Excel y escritura del CSV de salida
  maps_url.py         Extracción de coordenadas/direcciones de URLs de Google Maps
  geocoding.py        NominatimGeocoder con caché en disco y límite de 1 consulta/s
  texto.py            Normalización de direcciones, tokens de calle, números, similitud
  inventario.py       ColumnasInventario y normalización de inventarios con coordenadas
  ventas.py           ColumnasVentas y carga del archivo de ventas
  matching.py         Cruzador: reglas de coincidencia y armado del resultado
test.ipynb            Exploración original (misma lógica)
```
