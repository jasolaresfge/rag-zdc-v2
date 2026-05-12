#!/usr/bin/env bash
set -euo pipefail
IFS=$'\n\t'

WORKDIR="/home/usrinnofg-pmp/projects/python/zdc-ragv2"
SERVICE="zdc-ragv2.service"
PYTHON_BIN="${PYTHON_BIN:-python3}"
VENV_DIR="$WORKDIR/.venv"
REQUIREMENTS="$WORKDIR/requirements.txt"

log()  { echo "[deploy] $*"; }
err()  { echo "[deploy] ERROR: $*" >&2; }

trap 'err "Falló el despliegue en la línea $LINENO (comando: $BASH_COMMAND)"' ERR

log "Iniciando despliegue de $SERVICE"

# 1. Validar working directory
if [ ! -d "$WORKDIR" ]; then
    err "El directorio $WORKDIR no existe."
    exit 1
fi
cd "$WORKDIR"
log "Working directory OK ($WORKDIR)"

# 2. Validar binario de Python
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
    err "No se encontró el ejecutable $PYTHON_BIN en el PATH."
    exit 1
fi

# 3. Crear entorno virtual si no existe
if [ ! -d "$VENV_DIR" ]; then
    "$PYTHON_BIN" -m venv "$VENV_DIR"
    log "Entorno virtual creado en $VENV_DIR"
else
    log "Entorno virtual ya existe, omitiendo creación"
fi

# 4. Activar entorno virtual
# shellcheck source=/dev/null
source "$VENV_DIR/bin/activate"
log "Entorno virtual activado"

# 5. Actualizar pip/setuptools/wheel
pip install --upgrade pip setuptools wheel
log "pip/setuptools/wheel actualizados"

# 6. Validar e instalar dependencias
if [ ! -f "$REQUIREMENTS" ]; then
    err "No se encontró requirements.txt en $WORKDIR"
    exit 1
fi
pip install -r "$REQUIREMENTS"
log "Dependencias instaladas"

# 7. Instalar servidores ASGI/WSGI
pip install gunicorn uvicorn
log "gunicorn y uvicorn instalados"

# 8. Validar que el servicio existe en systemd
if ! systemctl list-unit-files | grep -q "^${SERVICE}"; then
    err "El servicio $SERVICE no está registrado en systemd."
    exit 1
fi

# 9. Reiniciar servicio systemd
sudo systemctl daemon-reload
sudo systemctl restart "$SERVICE"
log "Servicio $SERVICE reiniciado"

# 10. Validar estado del servicio
sleep 2
if systemctl is-active --quiet "$SERVICE"; then
    log "OK: $SERVICE está activo"
    exit 0
else
    err "$SERVICE no está activo después del reinicio"
    sudo systemctl status "$SERVICE" --no-pager >&2
    exit 1
fi
