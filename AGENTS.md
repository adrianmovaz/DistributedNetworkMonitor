# Guía para agentes

## Proyecto

Distributed Network Monitor es un proyecto de laboratorio de redes para HTTP, DNS,
SNMP, SMTP y FTP. Requiere Python 3.11 o posterior y utiliza SQLite. El servidor
ofrece modalidades `threaded` y `select`, que comparten API, almacenamiento y
trabajadores. Mantén el comportamiento compatible entre ambas modalidades.

La interfaz y la documentación están en español. Sigue el estilo y las convenciones
de los archivos cercanos; el código Python utiliza identificadores en inglés.

## Mapa del repositorio

- `src/network_monitor/__main__.py`: entrada de la CLI.
- `src/network_monitor/config.py`: configuración y validación.
- `src/network_monitor/runtime.py` y `lifecycle.py`: composición y cierre de recursos.
- `src/network_monitor/web/`: HTTP, API y panel estático HTML/CSS/JavaScript.
- `src/network_monitor/protocols/`: clientes DNS, SNMP, SMTP y FTP.
- `src/network_monitor/monitoring/`: resolución, sondeos y coordinación.
- `src/network_monitor/storage/`: SQLite, migraciones y colas persistentes.
- `src/network_monitor/notifications/` y `reports/`: entregas y reportes.
- `src/network_monitor/lab/`: servicios Python y supervisor del laboratorio.
- `scripts/`: herramientas operativas y envoltorios de la CLI.
- `tests/`: pruebas unitarias e integración; `tests/acceptance/`: escenarios completos.
- `docs/`: arquitectura, API, protocolos, instalación y guías de exposición.
- `data/`: datos operativos y resultados locales; los informes nuevos van en `data/evidence/`.

## Preparación y ejecución

Usa el entorno `.venv` existente cuando esté disponible. Para preparar uno nuevo:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install '.[dev,lab]'
```

Consulta `README.md` y `docs/installation-and-usage.md` para la operación. El arranque
integrado es `.venv/bin/python -m network_monitor --env-file .env start`; inicia
servicios locales y HTTP en el puerto configurado (8080 por defecto).

No sobrescribas un `.env` existente. Usa `.env.example` como referencia de opciones
y evita mostrar o incorporar credenciales en código, documentación o registros.

## Validación

Ejecuta las pruebas pertinentes a los módulos modificados:

```bash
.venv/bin/python -m pytest -q tests/test_dns.py
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
```

La comprobación completa disponible es:

```bash
scripts/check.sh --with-lab-config
```

Ese script comprueba sintaxis Bash, Ruff, dependencias, toda la suite y configuración
del laboratorio. Las pruebas usan bases temporales y sockets TCP/UDP locales; no
requieren un servidor previamente iniciado. Ruff usa longitud de línea 100 y reglas
`E`, `F` e `I`, según `pyproject.toml`.

Las demos y algunos comandos operativos pueden enviar correos o subir archivos a
los servicios configurados. Revisa su destino antes de utilizarlos como validación.

## Criterios de cambio

- Conserva los cambios locales ajenos a la tarea y limita el alcance de las ediciones.
- Mantén HTTP y FTP implementados con sockets directos de Python.
- Respeta los límites de concurrencia, las transacciones y el cierre de recursos.
- El monitoreo se ejecuta a petición; registrar un dispositivo comienza en `unknown`.
  Los errores DNS o de protocolo conservan la disponibilidad anterior.
- Actualiza la documentación pertinente cuando cambien comandos, configuración o API.
- No edites evidencia histórica para representar resultados nuevos. Genera evidencia
  nueva en un directorio distinto mediante las herramientas documentadas.
- No incorpores bases de ejecución, correos, reportes ni secretos al control de versiones.
