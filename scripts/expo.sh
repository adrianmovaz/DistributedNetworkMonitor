#!/usr/bin/env bash
set -euo pipefail
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib/common.sh"

if [[ $# -eq 0 || "$1" == --help || "$1" == -h ]]; then
    cat <<'HELP'
Uso: scripts/expo.sh {listar|preparar|01..11|todos|completa|gmail} [opciones]

Escenarios de exposición con las pruebas reales del proyecto.
  --mode threaded|select|both       Por defecto both; 09/todos requieren both.
  --backend python|controlled|both  Por defecto python (supervisor operativo).
  --output DIRECTORIO               Directorio nuevo para informes y artefactos.
  --env-file ARCHIVO                Solo gmail; por defecto .env del proyecto.

01–11 crean servicios y bases temporales, no requieren el panel y no envían a Gmail.
todos ejecuta 24 casos locales por defecto. completa valida los 44 casos obligatorios.
gmail requiere servicios configurados disponibles y envía cuatro correos por modo.
Los archivos existentes no se sobrescriben. Guía: docs/escenarios-exposicion.md.
HELP
    exit 0
fi
case "$1" in
    listar|preparar|01|02|03|04|05|06|07|08|09|10|11|todos|completa|gmail) ;;
    *) usage_error "Escenario desconocido: $1. Ejecuta scripts/expo.sh --help." ;;
esac
require_python
exec "$DNM_PYTHON" "$DNM_ROOT/scripts/presentation.py" "$@"
