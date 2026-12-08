# Instalación y uso

[Inicio](../README.md) · [Scripts](scripts.md) · [API](api.md) · [Resumen](resumen-ejecutivo.md)

## Preparar el entorno

Necesitas Python 3.11+ con `pip` y `venv`. Desde la raíz del repositorio:

```bash
python -m venv .venv
```

Usa `python3` si así se llama tu intérprete; en Windows también puedes crear el entorno
con `py -3 -m venv .venv`. Actívalo con `source .venv/bin/activate` en macOS/Linux o
`.\.venv\Scripts\Activate.ps1` en PowerShell. Si prefieres no activar, usa la ruta del intérprete
del entorno en lugar de `python`: `.venv/bin/python` o `.venv\Scripts\python.exe`.

```bash
python -m pip install ".[lab]"
python -c "from pathlib import Path; p=Path('.env'); p.exists() or p.write_bytes(Path('.env.example').read_bytes())"
python -m network_monitor --env-file .env lab validate
```

La copia conserva un `.env` existente. La instalación puede necesitar Internet; en
distribuciones que separan `venv`, instala primero el paquete correspondiente de Python.
Para desarrollar o ejecutar pruebas, instala `python -m pip install ".[dev,lab]"`.
El extra `lab` añade aiosmtpd y psutil. Para usar únicamente servidores remotos puedes
instalar el paquete base y ejecutar `start --no-lab`.

Bash es opcional: `scripts/setup.sh [--python EJECUTABLE]` crea/reutiliza `.venv`, instala
`.[dev,lab]` editable y prepara `.env` sin sobrescribirlo. Sus envoltorios esperan
`.venv/bin/python`; para Windows usa la CLI Python. La validación de entrega se realizó
en macOS; la ejecución específica en otros SO/versiones se describe en la guía de migración.

Los scripts ejecutan el código de este checkout mediante `PYTHONPATH`, incluso si existe
una instalación editable antigua. No necesitas activar el entorno en cada terminal.
Para usar `dnm` o `python -m network_monitor` directamente, activa `.venv` e instala el paquete.

## Configuración y rutas

Edita [`.env.example`](../.env.example) como referencia; el archivo operativo es `.env`.
Prioridad: **variables del proceso > archivo seleccionado > valores predeterminados**.
Los valores son literales: `${VARIABLE}` no se expande. Los cambios requieren reiniciar
el proceso que los consume.

```bash
python -m network_monitor --env-file .env --check-config
python -m network_monitor --env-file '/ruta con espacios/config.env' doctor --validate-only
python -m network_monitor --env-file .env lab validate
```

Por defecto, los scripts eligen `.env` de la raíz del repositorio aunque los invoques desde
otro directorio. Una ruta explícita de `--env-file` parte de tu directorio actual.
Las rutas relativas `DNM_DATABASE`, `DNM_REPORT_DIRECTORY` y `DNM_LAB_DIRECTORY` parten del
directorio del archivo de configuración; sin archivo, del directorio actual. La CLI Python busca `.env`
en su directorio actual si omites `--env-file`.

| Variables | Valores predeterminados y función |
| --- | --- |
| `DNM_HOST`, `DNM_PORT`, `DNM_MODE` | `127.0.0.1`, `8080`, `threaded`; escucha HTTP y modalidad |
| `DNM_DATABASE` | `data/monitor.db`; SQLite persistente. `:memory:` es temporal y no sirve para los comandos de historial/entrega sobre una base existente |
| `DNM_MAX_CLIENTS`, `DNM_SOCKET_TIMEOUT` | `64`, `10` segundos; admisión y espera/inactividad HTTP |
| `DNM_MONITOR_WORKERS`, `DNM_MONITOR_QUEUE` | `4`, `32`; operaciones simultáneas y cupos adicionales |
| `DNM_JOB_HISTORY` | `128`; caché local de tareas completadas e historial de consultas DNS. Las tareas de monitoreo siguen persistidas en SQLite |
| `DNM_REPORT_DIRECTORY`, `DNM_REPORT_FTP_DIRECTORY` | `data/reports`, vacío; copias locales y directorio FTP existente, relativo a la raíz del usuario |
| `DNM_REPORT_MAX_BYTES`, `DNM_REPORT_MAX_ATTEMPTS`, `DNM_REPORT_RETRY_DELAY` | `4194304`, `3`, `5` segundos; tamaño, intentos por fase y espera inicial de reintento |
| `FTP_HOST`, `FTP_PORT`, `FTP_USER`, `FTP_PASSWORD` | `127.0.0.1`, `2121`, `lab`, `lab-only`; destino y credenciales locales |
| `FTP_TIMEOUT`, `FTP_TRANSFER_TIMEOUT`, `FTP_MAX_BYTES` | `10`, `60` segundos, `67108864` bytes; espera por socket, plazo total y límite de transferencia/listado |
| `SNMP_HOST`, `SNMP_PORT`, `SNMP_COMMUNITY` | `127.0.0.1`, `1161`, `monitorlab`; agente predeterminado para consultas y demo |
| `SNMP_TIMEOUT`, `SNMP_RETRIES`, `SNMP_POLL_TIMEOUT`, `SNMP_MAX_VARIABLES` | `3` segundos, `1`, `30` segundos, `4096`; espera, reintentos, plazo total y límite de recorrido |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, `SMTP_TO` | `127.0.0.1`, `1025`, `monitor@monitor.test`, `admin@monitor.test` |
| `SMTP_SECURITY`, `SMTP_USERNAME`, `SMTP_PASSWORD` | `none`, vacíos; usa `starttls` y credenciales para SMTP autenticado externo |
| `DNM_LAB_SMTP_PORT` | `1025`; puerto del buzón local cuando `SMTP_HOST` apunta a un servidor externo |
| `SMTP_TIMEOUT`, `SMTP_MAX_ATTEMPTS`, `SMTP_RETRY_DELAY` | `10` segundos, `3`, `5` segundos; espera por socket, intentos y espera inicial. La conversación SMTP tiene un plazo total de `SMTP_TIMEOUT × 10` |
| `DNS_HOST`, `DNS_PORT`, `DNS_TIMEOUT` | `127.0.0.1`, `1053`, `3` segundos; servidor explícito y plazo de resolución |
| `DNM_LAB_DIRECTORY` | `data/lab`; correo, FTP, registros y estado del supervisor |
| `DNM_LAB_FTP_PASSIVE_START`, `DNM_LAB_FTP_PASSIVE_END` | `30000`, `30009`; rango de datos FTP pasivos |

`DNS_HOST` debe ser una IP. Los nombres de dispositivos SNMP y del servidor FTP usan este
DNS sin recurrir al del sistema. SMTP utiliza la conexión de `smtplib`; conserva una IP
accesible en `SMTP_HOST` para el laboratorio, pues ese cliente no inyecta el resolvedor propio.
Las direcciones de correo deben ser direcciones ASCII individuales, sin saltos de línea.

`SNMP_PORT` configura el destino predeterminado, no los dispositivos registrados: cada
registro conserva su propio `snmp_port`, que vale **161 si se omite**.

### Enviar alertas a Gmail

El SMTP local conserva EML y no retransmite a Internet. Para enviar a Gmail puedes
usar `smtp.gmail.com:587` con STARTTLS y una cuenta remitente autenticada.
En esa cuenta activa la verificación en dos pasos y crea una
[contraseña de aplicación](https://support.google.com/accounts/answer/185833?hl=es).
No uses la contraseña habitual de Google.

Desde la raíz del proyecto ejecuta:

```bash
.venv/bin/python scripts/configure_gmail.py
```

El configurador pregunta la cuenta remitente (por defecto
`car.vaz.montero@gmail.com`) y pide la contraseña de aplicación con
entrada oculta. Autentica mediante STARTTLS y envía un correo de prueba a
`car.vaz.montero@gmail.com`. Solo tras la aceptación SMTP guarda la
configuración en `.env`, excluido de Git y con permisos de lectura/escritura para
su propietario. La contraseña se guarda localmente en ese archivo; también es
posible proporcionar `SMTP_PASSWORD` mediante una variable del proceso.

Reinicia la aplicación con el comando habitual para que las nuevas alertas usen
esa configuración:

```bash
.venv/bin/python -m network_monitor --env-file .env start
```

DNS, SNMP y FTP pueden seguir usando el laboratorio local aunque el SMTP sea externo.
El comando `doctor` comprueba también STARTTLS y autenticación sin enviar mensajes.
Las notificaciones ya intentadas conservan su remitente y destinatario originales;
las nuevas toman los valores actualizados. La aceptación SMTP no garantiza la
ubicación en Recibidos: revisa también Spam.

Para otro proveedor configura `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, `SMTP_TO`,
`SMTP_SECURITY=starttls`, `SMTP_USERNAME` y `SMTP_PASSWORD`. Se verifican los
certificados TLS con las autoridades de confianza del sistema. Si STARTTLS falla,
no se envían credenciales ni mensajes sin cifrar.

## Arranque y comprobación

```bash
python -m network_monitor --env-file .env start
```

`start` valida argumentos/configuración, inicia o reutiliza el supervisor Python, comprueba
los cuatro servicios y ejecuta HTTP en primer plano. Ctrl+C cierra HTTP y un laboratorio
creado por esa invocación; conserva uno que ya existía. Para usar destinos externos:

```bash
python -m network_monitor --env-file .env start --no-lab --wait 30
```

Desde otra terminal:

```bash
python -m network_monitor --env-file .env doctor --with-http
python -m network_monitor --env-file .env lab status
python -m network_monitor --env-file .env lab logs --tail 50
```

`doctor` consulta A/AAAA/MX, lee el agente SNMP, autentica y lista FTP, y realiza
saludo/EHLO/NOOP SMTP. No crea la base, sube archivos ni envía correo. `--wait` permite
reintentos; la última ronda puede extenderse hasta completar los plazos de protocolo.
Para dominios distintos usa `--dns-name NOMBRE_CON_A_Y_AAAA --mx-name DOMINIO_CON_MX`.

`GET /health` comprueba solo HTTP; una respuesta correcta no demuestra disponibilidad
SNMP, SMTP o FTP. Con `DNM_PORT=0`, el registro muestra el puerto asignado; configura ese
puerto en la comprobación externa si deseas usar `doctor.sh --with-http`.

Para trabajar únicamente con HTTP, sin comprobar dependencias externas:

```bash
python -m network_monitor --env-file .env
```

## Laboratorio

El supervisor ejecuta los servicios en otro proceso Python, separado de HTTP.
Para mantenerlos iniciados independientemente del panel, usa `lab start` o `lab serve`
en primer plano. Repetir `lab start` con la misma configuración reutiliza la instancia.

| Servicio | Dirección desde el anfitrión | Configuración |
| --- | --- | --- |
| SNMP | `127.0.0.1:1161/udp` | PySNMP v2c; comunidad `monitorlab`; métricas reales mediante psutil |
| DNS | `127.0.0.1:1053/udp` y TCP | dnspython y sockets; zona local `monitor.test` |
| FTP, control | `127.0.0.1:2121/tcp` | `lab` / `lab-only` |
| FTP, datos pasivos | `127.0.0.1:30000-30009/tcp` | Dirección anunciada `127.0.0.1` |
| SMTP | `127.0.0.1:1025/tcp` | aiosmtpd; mensajes EML y sobres JSON persistentes |

El DNS devuelve `router.monitor.test` A=`127.0.0.1`, AAAA=`::1` y `monitor.test`
MX=`10 mail.monitor.test`. El agente del laboratorio escucha en IPv4. La zona no modifica
el resolvedor del equipo ni proporciona resolución general de Internet.

Los servicios reutilizan puertos y credenciales de `.env`; escuchan en `127.0.0.1`.
Para cambiar la configuración de una instancia, detenla y vuelve a iniciarla. El laboratorio
rechaza destinos remotos; conserva esos destinos para `start --no-lab`. Si falta un puerto
o el arranque falla parcialmente, se cierran los servicios creados por ese intento.

```bash
python -m network_monitor --env-file .env lab mail list
python -m network_monitor --env-file .env lab mail show ID
python -m network_monitor --env-file .env lab logs smtp --follow
```

Los mensajes quedan en `data/lab/mail/ID/message.eml`, junto con `envelope.json`.
El FTP conserva archivos en `data/lab/ftp/`; los subdirectorios remotos deben existir.
`lab status` verifica identidad y respuesta del supervisor, sin enviar correo.

## Operar desde el panel y la consola

Abre <http://127.0.0.1:8080>. Registra nombre, host y puerto SNMP. Para el laboratorio,
usa `router.monitor.test` y **1161**. El registro devuelve un UUID y estado `unknown`.
Solicita monitoreo desde el panel; después revisa resultados, incidentes y estadísticas.
No existe sondeo periódico automático.

También puedes registrar mediante HTTP:

```bash
curl -i -X POST http://127.0.0.1:8080/devices \
  -H 'Content-Type: application/json' \
  -d '{"name":"lab-router","host":"router.monitor.test","snmp_port":1161}'
```

Copia el `id` de la respuesta para las siguientes operaciones, o usa `monitor.sh --all`:

```bash
python -m network_monitor --env-file .env monitor --all
python -m network_monitor --env-file .env history results --limit 20
python -m network_monitor --env-file .env history incidents --limit 20
python -m network_monitor --env-file .env notifications list
python -m network_monitor --env-file .env reports list
```

`monitor.sh` ejecuta un lote, guarda observaciones y procesa entregas en segundo plano.
Devuelve 1 si un dispositivo está caído, tiene anomalías o la tarea falla; una observación
`down` puede estar correctamente guardada aunque el lote termine con ese código.
El éxito del lote no garantiza por sí solo que todos los correos y reportes se entregaran:
consulta sus estados y errores.

Para inspección sin guardar:

```bash
python -m network_monitor --env-file .env dns router.monitor.test --type A
python -m network_monitor --env-file .env dns router.monitor.test --type AAAA
python -m network_monitor --env-file .env dns monitor.test --type MX
python -m network_monitor --env-file .env snmp --host router.monitor.test --port 1161
python -m network_monitor --env-file .env ftp list
```

Un resultado `error` conserva la disponibilidad previa. `down` significa que no hubo
respuesta SNMP; revisa también comunidad y conectividad. `abnormal` se aplica cuando una
interfaz administrativamente habilitada tiene estado operativo 2, 6 o 7. Los contadores
acumulados no se interpretan como tasas ni como errores recientes.

## Entregas y recuperación

HTTP y `monitor.sh` tienen trabajadores de entrega. `snmp.sh --device ID --save` guarda
resultado, incidentes y trabajo pendiente, pero no inicia esos trabajadores.
Si HTTP está detenido, puedes procesar las colas explícitamente:

```bash
python -m network_monitor --env-file .env reports process --limit 20
python -m network_monitor --env-file .env notifications send --limit 20
```

Generar un reporte también encola su notificación, por eso conviene procesar reportes
antes de correos. Estos comandos recorren trabajo actualmente elegible; no esperan a
que venzan todos los reintentos futuros. Corrige la causa antes de reactivar una entrega
`failed` con `reports.sh retry --id ID` o `notifications.sh retry --id ID`.
No se reenvían notificaciones ya marcadas `sent`.

Los reportes contienen una instantánea JSON inmutable, un hash y el recibo de transferencia.
La copia guardada en SQLite permite reconstruir archivos locales ausentes al volver a
procesar una entrega pendiente. Una entrega ya terminada no se reprocesa automáticamente
solo porque alguien borre su archivo local; la descarga HTTP usa la copia persistida.

## Demo y validación

```bash
python -m network_monitor --env-file .env lab start
python -m network_monitor --env-file .env demo
# Para presentar el panel de una modalidad y mantenerlo abierto:
python -m network_monitor --env-file .env demo --mode select --serve
```

La demo usa un puerto HTTP libre y datos nuevos en `data/demo/FECHA-PID/`, separados del
registro habitual. Retransmite las consultas al agente real por un relay IPv4 local;
durante la etapa de caída descarta paquetes, sin detener el agente. Reduce la espera SNMP
a un máximo de 0.5 segundos y desactiva sus reintentos para esa ejecución.

Con un agente inicialmente disponible sin anomalías, cada modalidad de la demo verifica
tres observaciones (`up`, `down`, `up`), dos incidentes, cuatro
correos aceptados y dos reportes idénticos por archivo local, descarga FTP y descarga HTTP.
Envía a `SMTP_TO` y conserva archivos remotos con nombres únicos. Guarda `summary.json`,
`manifest.json`, bases SQLite y copias descargadas. Un directorio de salida existente se rechaza.

```bash
scripts/check.sh --with-lab-config
scripts/scenarios.sh --output './data/evidence/ejecucion-nueva'
```

La aceptación usa tanto servicios controlados como el supervisor operativo: 40 escenarios
y cuatro comprobaciones adicionales. Para ejecutarla sin Bash:

```bash
python -m ruff check .
python -m ruff format --check .
python -m pip check
python -m pytest -q
python -m pytest -q tests/acceptance --evidence-dir data/evidence/entrega-nueva
```

La [matriz de requisitos](requirements.md) explica el alcance de la evidencia y los tiempos.
La suite completa incluye pruebas de envoltorios que usan `/bin/bash`; la validación de
entrega distingue esas pruebas de la ejecución nativa de la aplicación mediante Python.

## Cierre, datos y diagnóstico

Ctrl+C o SIGTERM detienen la aplicación y la demo ordenadamente. El servidor deja de
aceptar trabajo, cierra clientes, termina operaciones activas y conserva tareas de
monitoreo en espera para recuperarlas. Tras una terminación abrupta, la recuperación
requiere que venza la reserva temporal de la tarea. Las consultas DNS web pendientes
se cancelan al cerrar y no son persistentes.

```bash
python -m network_monitor --env-file .env lab stop
```

Este comando conserva archivos FTP, mensajes y registros. `.env`, `.venv` y `data/` se ignoran en Git.
Para respaldar SQLite y reportes locales, detén los procesos que usan esos datos y copia
la base, su directorio de reportes y `DNM_LAB_DIRECTORY`. No hay
borrado automático del historial ni comando de reinicialización destructiva.

| Síntoma | Comprobación |
| --- | --- |
| Falta `.venv` o una dependencia | Ejecuta `scripts/setup.sh`; no copies un entorno virtual entre equipos |
| El laboratorio no inicia | Consulta `lab logs` y `data/lab/logs/bootstrap.log`; revisa puertos, permisos y el extra `lab` |
| La instancia usa otra configuración | Usa `lab stop` antes de cambiar puertos o credenciales y vuelve a iniciar |
| No aparece el correo recibido | Consulta `lab mail list` y `lab mail show ID`; verifica que la notificación esté `sent` |
| HTTP no inicia | Revisa puerto ocupado, permisos de SQLite y configuración; usa `run.sh --check-config` |
| `doctor` falla en DNS | Verifica IP/puerto, registros A/AAAA/MX y nombres de comprobación |
| SNMP no responde | Comprueba puerto del registro, comunidad y registros de `scripts/logs.sh snmp` |
| Un dispositivo sigue en `unknown` | Regístralo y solicita monitoreo; consultar DNS no cambia su estado |
| Registro duplicado devuelve 409 | El nombre ya existe; consulta `/devices` y usa su UUID |
| Monitoreo devuelve 429 | Ya hay trabajo para ese dispositivo o se agotaron los cupos; consulta la tarea y reintenta después |
| No llega correo o FTP falla | Revisa las colas, `last_error`, servicio/credenciales y fechas de reintento |
| Un archivo FTP no puede subirse | El directorio remoto debe existir; la verificación necesita permiso de lectura además de escritura |
| Un contador grande aparece como texto en HTTP | La API preserva su precisión para JavaScript; el reporte descargado conserva su JSON original |
| `demo` rechaza `--serve` | Selecciona `--mode threaded` o `--mode select`; no se combina con `both` |
| Una tarea tarda en reaparecer tras un fallo abrupto | Su reserva puede seguir vigente; no borres el registro para forzar una segunda ejecución |

## Archivos y directorios relacionados

Este mapa conecta el documento con la implementación. Los directorios de ejecución
como `data/` se explican en el [mapa de exposición](expo.md#20-mapa-de-directorios-y-archivos-qué-va-en-cada-lugar-y-por-qué).

| Archivo o directorio | Relación y funcionamiento |
| --- | --- |
| [pyproject.toml](../pyproject.toml) | Declara Python mínimo y extras dev/lab que deben instalarse. |
| [.env.example](../.env.example) | Proporciona la plantilla de configuración de servicios locales. |
| [src/network_monitor/config.py](../src/network_monitor/config.py) | Carga el archivo seleccionado, aplica prioridades y valida valores. |
| [src/network_monitor/__main__.py](../src/network_monitor/__main__.py) | Interpreta los comandos y opciones de operación documentados. |
| [src/network_monitor/start_command.py](../src/network_monitor/start_command.py) | Ejecuta laboratorio y diagnóstico antes de servir HTTP. |
| [src/network_monitor/lab/config.py](../src/network_monitor/lab/config.py) | Determina listeners del laboratorio y permite SMTP externo con servicios locales. |
| [src/network_monitor/lab/control.py](../src/network_monitor/lab/control.py) | Inicia, consulta y detiene una instancia del laboratorio. |
| [scripts/configure_gmail.py](../scripts/configure_gmail.py) | Pide la credencial oculta, prueba el envío Gmail y guarda la configuración local. |
| [src/network_monitor/doctor_command.py](../src/network_monitor/doctor_command.py) | Comprueba servicios configurados sin crear incidentes ni enviar correos. |
| [tests/test_config.py](../tests/test_config.py) | Verifica prioridades, rutas y rechazo de configuración inválida. |
| [tests/test_configure_gmail.py](../tests/test_configure_gmail.py) | Verifica que el configurador guarde datos solo tras la prueba exitosa. |
| [scripts](../scripts) | Automatiza preparación, arranque y diagnóstico con envoltorios opcionales. |

**Cómo explicarlo:** sigue el recorrido desde la entrada hasta el resultado: identifica
qué archivo recibe la petición, cuál ejecuta la operación, dónde se persiste y qué
prueba comprueba su comportamiento. La documentación no se ejecuta: describe esos componentes.
