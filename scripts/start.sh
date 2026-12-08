#!/usr/bin/env bash
set -euo pipefail
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib/common.sh"

usage() {
    cat <<'HELP'
Uso: scripts/start.sh [--env-file RUTA] [--no-lab] [--wait SEGUNDOS]
                        [--dns-name NOMBRE] [--mx-name DOMINIO]

Valida la configuración, inicia el laboratorio, espera a que DNS/SNMP/FTP/SMTP
estén disponibles y ejecuta HTTP en primer plano. Ctrl+C cierra la aplicación y
el laboratorio creado por esta invocación; conserva uno que ya estaba iniciado.

  --env-file RUTA  Por defecto .env del proyecto; rutas explícitas desde tu directorio.
  --no-lab         Usar servicios externos o ya iniciados.
  --wait N         Plazo de reintentos de disponibilidad: 30 segundos por defecto.
                   La última ronda termina dentro de los plazos de cada protocolo.
  --dns-name       Nombre A/AAAA de doctor; por defecto router.monitor.test.
  --mx-name        Dominio MX de doctor; por defecto monitor.test.
  -h, --help       Mostrar esta ayuda.

Requiere scripts/setup.sh con las dependencias del laboratorio Python.
No inicia HTTP si falla la validación o un servicio. Conserva correos y archivos FTP.
Consulta registros con scripts/logs.sh; administra el laboratorio con scripts/lab.sh.
Usa scripts/run.sh si solo necesitas HTTP sin comprobar servicios externos.
Usa scripts/doctor.sh --with-http para comprobar una instancia en ejecución.
HELP
}

env_file="$DNM_ROOT/.env"
start_args=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        --env-file|--wait|--dns-name|--mx-name)
            [[ $# -ge 2 && -n "$2" && "$2" != -* ]] || usage_error "Falta el valor de $1."
            if [[ "$1" == --env-file ]]; then env_file="$2"; else start_args+=("$1" "$2"); fi
            shift 2 ;;
        --no-lab) start_args+=(--no-lab); shift ;;
        -h|--help) usage; exit 0 ;;
        *) usage_error "Argumento desconocido: $1" ;;
    esac
done
require_python
require_env "$env_file"
if [[ ${#start_args[@]} -gt 0 ]]; then
    exec "$DNM_PYTHON" -m network_monitor --env-file "$env_file" start "${start_args[@]}"
fi
exec "$DNM_PYTHON" -m network_monitor --env-file "$env_file" start
