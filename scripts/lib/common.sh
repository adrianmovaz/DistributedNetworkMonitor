#!/usr/bin/env bash
# Funciones compartidas; los scripts públicos activan el modo estricto.
DNM_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
DNM_PYTHON="$DNM_ROOT/.venv/bin/python"

fail() {
    printf 'Error: %s\n' "$*" >&2
    exit 1
}

usage_error() {
    printf 'Error: %s\nConsulta --help para ver el uso.\n' "$*" >&2
    exit 2
}

require_command() {
    command -v "$1" >/dev/null 2>&1 || fail "No se encuentra '$1' en PATH."
}

require_python() {
    [[ -x "$DNM_PYTHON" ]] || fail "Falta .venv. Ejecuta $DNM_ROOT/scripts/setup.sh."
    "$DNM_PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 11))' ||
        fail 'Se requiere Python 3.11 o posterior. Ejecuta scripts/setup.sh.'
    # Ejecutar siempre el código de este checkout, incluso con una instalación
    # editable obsoleta o un archivo .pth oculto en macOS.
    export PYTHONPATH="$DNM_ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
}

require_env() {
    [[ -f "$1" && -r "$1" ]] || fail "No se puede leer la configuración: $1. Ejecuta scripts/setup.sh o usa --env-file."
}

compose() {
    # El .env de la aplicación no configura el laboratorio.
    docker compose --project-directory "$DNM_ROOT" --env-file /dev/null \
        -f "$DNM_ROOT/compose.yaml" "$@"
}

require_compose() {
    require_command docker
    compose version >/dev/null 2>&1 || fail 'Se requiere Docker Compose v2.'
}

require_docker() {
    require_compose
    docker info >/dev/null 2>&1 ||
        fail 'Docker no está disponible. Inicia Docker Desktop/Engine y comprueba sus permisos.'
}

validate_service() {
    case "$1" in
        snmp|dns|ftp|smtp) ;;
        *) usage_error "Servicio desconocido: $1. Usa snmp, dns, ftp o smtp." ;;
    esac
}
