#!/usr/bin/env bash
set -euo pipefail
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib/common.sh"

usage() {
    cat <<'HELP'
Uso: scripts/preparar_usb.sh [--python 3.X] [--platform ETIQUETA ...] [--output DIR]

Descarga las dependencias del nodo para una USB; requiere Internet en este equipo.
  --python VERSION    Python de los nodos (3.10 por defecto).
  --platform ETIQUETA  Repetible; por defecto manylinux2014_x86_64 y win_amd64.
  --output DIR        Destino de wheels (wheels/ del proyecto por defecto).
  -h, --help          Mostrar esta ayuda.

Ejemplo: scripts/preparar_usb.sh --python 3.12 --platform manylinux2014_aarch64
Copia el proyecto completo, incluido wheels/, a la USB y después al home de cada PC.
HELP
}

python_version=3.10
platforms=()
output="$DNM_ROOT/wheels"
while [[ $# -gt 0 ]]; do
    case "$1" in
        --python|--platform|--output)
            [[ $# -ge 2 && -n "$2" && "$2" != -* ]] || usage_error "Falta el valor de $1."
            case "$1" in
                --python) python_version="$2" ;;
                --platform) platforms+=("$2") ;;
                --output) output="$2" ;;
            esac
            shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) usage_error "Argumento desconocido: $1" ;;
    esac
done
[[ "$python_version" =~ ^3\.[0-9]+$ ]] || usage_error 'Usa --python 3.X.'
[[ "${python_version#3.}" -ge 10 ]] || usage_error 'Se requiere Python 3.10 o posterior.'
if [[ ${#platforms[@]} -eq 0 ]]; then
    platforms=(manylinux2014_x86_64 win_amd64)
fi
if [[ ! -x "$DNM_PYTHON" ]]; then
    require_command python3
    DNM_PYTHON=python3
fi
mkdir -p -- "$output"
for target_platform in "${platforms[@]}"; do
    "$DNM_PYTHON" -m pip download --only-binary=:all: --platform "$target_platform" \
        --python-version "$python_version" --implementation cp --dest "$output" \
        'pysnmp>=7.1,<8' 'psutil>=7,<8' 'python-dotenv>=1.0,<2'
done
printf '\nWheels preparados:\n'
for wheel in "$output"/*.whl; do
    printf '%s\n' "$wheel"
done
printf '\nEn cada nodo: python3 scripts/nodo.py --server IP_DEL_SERVIDOR --name pc01\n'
