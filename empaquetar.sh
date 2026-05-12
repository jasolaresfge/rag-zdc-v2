#!/usr/bin/env bash
# =============================================================================
# empaquetar.sh — Genera el comprimido de Colivara v2 para despliegue
#
# Uso:
#   chmod +x empaquetar.sh
#   ./empaquetar.sh
#
# El archivo resultante se crea en el directorio padre del proyecto:
#   ../colivara-v2_YYYYMMDD_HHMMSS.zip
# =============================================================================

set -euo pipefail

PROYECTO="colivara-v2"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
DIR_RAIZ="$(pwd)"
# Ruta absoluta para que no cambie al hacer cd al directorio padre
DESTINO="$(dirname "$DIR_RAIZ")/${PROYECTO}_${TIMESTAMP}.zip"

echo "Empaquetando ${PROYECTO} → ${DESTINO} ..."

# zip no tiene --exclude-from nativo para patrones glob recursivos,
# por lo que construimos la lista de exclusiones con -x
cd "$(dirname "$DIR_RAIZ")"

zip -r "$DESTINO" "$(basename "$DIR_RAIZ")" \
  -x "$(basename "$DIR_RAIZ")/.git/*" \
  -x "$(basename "$DIR_RAIZ")/.claude/*" \
  -x "$(basename "$DIR_RAIZ")/.pytest_cache/*" \
  -x "$(basename "$DIR_RAIZ")/.venv/*" \
  -x "$(basename "$DIR_RAIZ")/.DS_Store" \
  -x "$(basename "$DIR_RAIZ")/chroma_data/*" \
  -x "$(basename "$DIR_RAIZ")/tests/*" \
  -x "$(basename "$DIR_RAIZ")/__pycache__/*" \
  -x "$(basename "$DIR_RAIZ")/api/venv/*" \
  -x "$(basename "$DIR_RAIZ")/api/.venv/*" \
  -x "$(basename "$DIR_RAIZ")/*.xlsx" \
  -x "$(basename "$DIR_RAIZ")/*.xls" \
  -x "*/.DS_Store" \
  -x "*/__pycache__/*" \
  -x "*.pyc" \
  -x "*.pyo" \
  -x "*.pyd" \
  -x "*/.pytest_cache/*" \
  -x "*/node_modules/*"

cd "$DIR_RAIZ"

echo ""
echo "Archivo generado : ${DESTINO}"
echo "Tamaño           : $(du -sh "$DESTINO" | cut -f1)"
echo ""
echo "Contenido incluido (resumen):"
unzip -l "$DESTINO" | tail -1
