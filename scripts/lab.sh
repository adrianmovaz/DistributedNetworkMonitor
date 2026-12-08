#!/usr/bin/env bash
set -euo pipefail
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/lib/common.sh"

usage() {
    cat <<'HELP'
Uso: scripts/lab.sh {start|stop|status|validate|serve} [--env-file RUTA]

  start     Iniciar los cuatro servicios Python en segundo plano; repetible.
  serve     Ejecutar el supervisor en primer plano hasta Ctrl+C.
  stop      Detener los servicios; conservar correos, archivos FTP y registros.
  status    Consultar la instancia verificada; código 1 si está detenida.
  validate  Validar configuración sin abrir sockets ni crear carpetas.
  -h, --help  Mostrar esta ayuda.

Requiere scripts/setup.sh. Lee .env o, si no existe, .env.example.
No inicia HTTP. Usa scripts/logs.sh para consultar registros.
La configuración se comparte con los clientes mediante .env.
HELP
}

env_file="$DNM_ROOT/.env"
[[ -f "$env_file" ]] || env_file="$DNM_ROOT/.env.example"
action=
while [[ $# -gt 0 ]]; do
    case "$1" in
        -h|--help) usage; exit 0 ;;
        --env-file)
            [[ $# -ge 2 && -n "$2" && "$2" != -* ]] || usage_error 'Falta --env-file RUTA.'
            env_file="$2"; shift 2 ;;
        start|stop|status|validate|serve)
            [[ -z "$action" ]] || usage_error 'Indica una sola acción.'
            action="$1"; shift ;;
        *) usage_error "Argumento desconocido: $1" ;;
    esac
done
[[ -n "$action" ]] || usage_error 'Indica una acción: start, stop, status, validate o serve.'
require_python
require_env "$env_file"
exec "$DNM_PYTHON" -m network_monitor --env-file "$env_file" lab "$action"
