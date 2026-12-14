# Flujo unificado scraper + cruce: app de Streamlit en http://localhost:8501
#
# Chromium corre con ventana (HEADLESS=false) dentro de una pantalla virtual (Xvfb):
# Cloudflare deja pasar con más facilidad a un navegador con ventana que a uno headless.

FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=America/Mexico_City

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        chromium xvfb xauth fonts-liberation fonts-noto-color-emoji tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt requirements-unificado.txt ./
COPY cruce_i24_inmov/requirements.txt cruce_i24_inmov/requirements.txt
RUN pip install -r requirements-unificado.txt

COPY . .

# Navegador (ver scraper/browser.py) y ritmo de las peticiones (ver .env.example)
ENV HEADLESS=false \
    DISPLAY=:99 \
    CHROME_PATH=/usr/bin/chromium \
    CHROME_EXTRA_ARGS="--no-sandbox --disable-dev-shm-usage --disable-gpu --window-size=1366,900" \
    CF_MANUAL_WAIT_SEC=30 \
    REQUEST_DELAY_MIN=2 \
    REQUEST_DELAY_MAX=5

EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"

# sed: el script puede llegar con finales de línea CRLF si se clonó en Windows
RUN sed -i 's/\r$//' docker/entrypoint.sh && chmod +x docker/entrypoint.sh
CMD ["docker/entrypoint.sh"]
