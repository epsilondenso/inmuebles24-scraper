#!/bin/sh
# Arranque del contenedor: pantalla virtual (Xvfb) para Chromium con ventana, luego la app de Streamlit.
# (xvfb-run se queda colgado cuando es el proceso principal del contenedor, por eso se arranca a mano.)
set -e

export DISPLAY="${DISPLAY:-:99}"
rm -f /tmp/.X99-lock
Xvfb :99 -screen 0 1920x1080x24 -nolisten tcp &

# Espera a que la pantalla esté lista
for _ in $(seq 1 50); do
    [ -e /tmp/.X11-unix/X99 ] && break
    sleep 0.1
done

exec streamlit run unificado/app.py \
    --server.port=8501 --server.address=0.0.0.0 --server.headless=true \
    --server.maxUploadSize=200 --browser.gatherUsageStats=false
