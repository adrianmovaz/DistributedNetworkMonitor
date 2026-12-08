# Explicación del código, integración, concurrencia y validación

Guía de estudio y exposición de **Distributed Network Monitor**, elaborada a partir del código del repositorio. Los enlaces permiten abrir los archivos mencionados. Los ejemplos usan la configuración de laboratorio de `.env.example`; una instalación puede tener otros puertos o rutas.

## 1. Qué hace el proyecto y qué significa «integración de modelos»

El sistema registra dispositivos, consulta sus datos mediante DNS y SNMP, conserva resultados en SQLite y detecta incidentes. A partir de estos incidentes genera reportes JSON, envía notificaciones SMTP y publica archivos por FTP. HTTP permite administrar todo desde una API y un panel web.

En este proyecto, los **modelos de atención concurrente** son `threaded` y `select`. Se integran con los mismos módulos de negocio. También existen modelos de datos que representan solicitudes, valores SNMP, observaciones y tareas. El proyecto no incorpora modelos de inteligencia artificial.

Hay tres distinciones que conviene explicar desde el principio:

- **Registrar** guarda la identidad del dispositivo con disponibilidad `unknown`.
- **Monitorear** ejecuta una consulta solicitada explícitamente y guarda una observación.
- **Detectar un incidente** compara esa observación con el estado anterior y, cuando corresponde, encola correo y reporte.

El refresco del panel consulta la API; no programa nuevos sondeos SNMP. El monitoreo es a petición.

## 2. Cómo se integran los módulos

```mermaid
flowchart TD
    A[Panel o cliente HTTP] --> B[web/server.py: threaded o select]
    B --> C[web/http.py: Application]
    C --> D[storage/devices.py: registro]
    C --> E[monitoring/coordinator.py: tareas]
    E --> F[monitoring/service.py: observación]
    F --> G[protocols/dns.py: resolver nombre]
    F --> H[protocols/snmp.py: consultar agente]
    F --> I[storage/monitoring.py: transacción]
    I --> J[(SQLite)]
    J --> K[notifications/delivery.py]
    K --> L[protocols/smtp.py]
    J --> M[reports/service.py]
    M --> N[JSON local y contenido en SQLite]
    M --> O[protocols/ftp.py: carga verificada]
```

### 2.1. Punto de composición: `runtime.py`

En [`create_server()`](../src/network_monitor/runtime.py) se construyen y conectan los objetos:

1. `DeviceRegistry` abre SQLite y proporciona los repositorios.
2. `Application` recibe el registro y `Server` recibe la aplicación.
3. `MonitoringCoordinator` recibe el registro, un `DeviceMonitor` y los límites de trabajadores/cola.
4. `NotificationDispatcher` ejecuta un `DeliveryService` conectado con `SMTPClient`.
5. `ReportDispatcher` ejecuta un `ReportService` conectado con almacenamiento y FTP.
6. `DNSJobs` atiende las consultas DNS independientes del panel.
7. El coordinador y las tareas DNS se asignan a `server.application`.

Esta composición permite cambiar la modalidad HTTP sin duplicar las reglas de monitoreo o almacenamiento. `Lifecycle` registra la limpieza de los recursos antes de continuar con operaciones que podrían fallar.

**Cómo decirlo en una exposición:** «`runtime.py` arma el sistema: conecta la entrada HTTP, los trabajadores, la base de datos y las entregas. Las reglas específicas viven en cada módulo».

### 2.2. Entrada y configuración

| Archivo | Partes importantes y función |
| --- | --- |
| [`__main__.py`](../src/network_monitor/__main__.py) | `main()` interpreta argumentos y selecciona el comando. Es la entrada de `python -m network_monitor` y del comando instalado `dnm`. |
| [`config.py`](../src/network_monitor/config.py) | `Settings`, `MonitoringSettings`, `SNMPSettings`, `ReportSettings` y otras clases agrupan parámetros y validan rangos, tiempos y opciones. `load_settings()` carga la configuración. |
| [`.env.example`](../.env.example) | Plantilla de puertos, rutas, credenciales de laboratorio y límites. Las variables del proceso tienen prioridad sobre el archivo. |
| [`start_command.py`](../src/network_monitor/start_command.py) | `execute_start()` coordina la preparación y el arranque integrado con el laboratorio. |
| [`server_command.py`](../src/network_monitor/server_command.py) | Ejecuta HTTP y conecta las señales de terminación con el ciclo de vida. |
| [`lifecycle.py`](../src/network_monitor/lifecycle.py) | `Lifecycle` coordina solicitud de parada y limpieza. Intenta las demás limpiezas aunque una falle. |

### 2.3. Modelos de datos: qué representa cada objeto

| Modelo | Archivo | Información y utilidad |
| --- | --- | --- |
| `Request` | [`web/http.py`](../src/network_monitor/web/http.py) | Método, ruta, cuerpo y decisión de cierre de una solicitud HTTP ya delimitada. |
| `Connection` | [`web/server.py`](../src/network_monitor/web/server.py) | Buffers de entrada/salida, cierre pendiente y última actividad de un socket. |
| `DNSResult` | [`protocols/dns.py`](../src/network_monitor/protocols/dns.py) | Nombre, tipo, valores, nombre canónico, TTL y servidor consultado. |
| `SNMPValue` | [`protocols/snmp.py`](../src/network_monitor/protocols/snmp.py) | OID, sintaxis, valor y codificación, si corresponde. Conserva el tipo del dato. |
| `SNMPResult` | [`protocols/snmp.py`](../src/network_monitor/protocols/snmp.py) | Destino, puerto, fecha, sistema, interfaces, variables y versión SNMP. |
| `Observation` | [`storage/monitoring.py`](../src/network_monitor/storage/monitoring.py) | ID, dispositivo, resultado, fecha, datos, error, dirección resuelta y puerto. `normalized()` valida y prepara su persistencia. |
| `JobHandle` y `_Task` | [`monitoring/coordinator.py`](../src/network_monitor/monitoring/coordinator.py) | Identifican el trabajo; el primero contiene un `Future` local y el segundo agrega la instantánea del dispositivo. La tarea durable vive en SQLite. |
| `TransferReceipt` | [`protocols/ftp.py`](../src/network_monitor/protocols/ftp.py) | Recibo de transferencia con ruta, tamaño, SHA-256 y verificación. |

El dispositivo se maneja como un diccionario y una fila en `devices`: `id`, `name`, `host`, `snmp_port` y `status`. No existe una clase de negocio llamada `Device` que deba buscarse en un archivo de modelos.

## 3. Qué se monitorea, cómo y dónde está implementado

### 3.1. Datos consultados

La fuente principal es un **agente SNMPv2c**, consultado por UDP. [`protocols/snmp.py`](../src/network_monitor/protocols/snmp.py) define los OID numéricos en `SYSTEM_OIDS`, `INTERFACE_ROOT` e `INTERFACE_COLUMNS`.

| Grupo | Datos |
| --- | --- |
| Identidad del sistema | Descripción, identificador de objeto, nombre, contacto y ubicación. |
| Tiempo y estructura | Tiempo de actividad en ticks y cantidad de interfaces. |
| Identidad de interfaces | Índice, descripción, tipo, MTU, velocidad y dirección física. |
| Estado de interfaces | Estado administrativo, estado operativo y momento del último cambio. |
| Contadores de entrada | Octetos, paquetes unicast/no unicast, descartes, errores y protocolos desconocidos. |
| Contadores de salida | Octetos, paquetes, descartes, errores y longitud de cola. |

Los datos concretos dependen de lo que exponga el agente. Los contadores son acumulados: un valor de octetos no es automáticamente una tasa en bits por segundo. El monitor no calcula tasas ni aplica una alarma por CPU o memoria.

### 3.2. Partes importantes de los clientes y del monitor

| Archivo | Código importante | Qué hace |
| --- | --- | --- |
| [`protocols/dns.py`](../src/network_monitor/protocols/dns.py) | `validate_query()`, `DNSClient.query()`, `resolve()` | Valida nombre/tipo y consulta el servidor configurado con dnspython. Distingue nombre inexistente, falta de registros, timeout y fallo del resolvedor. |
| [`protocols/snmp.py`](../src/network_monitor/protocols/snmp.py) | `SNMPClient.query()` y `poll()` | Consulta OID y recolecta sistema/interfaces mediante PySNMP. Limita tiempo total y cantidad de variables. Diferencia timeout, error de protocolo, OID faltante y exceso de límites. |
| [`monitoring/service.py`](../src/network_monitor/monitoring/service.py) | `DeviceMonitor.observe()` | Usa directamente una IP literal o resuelve un nombre mediante un registro A; consulta el puerto SNMP del dispositivo y devuelve una `Observation`. No escribe en SQLite. |
| [`monitoring/service.py`](../src/network_monitor/monitoring/service.py) | `anomalies()` | Detecta una interfaz habilitada administrativamente (`admin_status=1`) cuyo estado operativo es `2`, `6` o `7`. Agrega código, índice, estados, OID y explicación. |
| [`monitoring/resolution.py`](../src/network_monitor/monitoring/resolution.py) | `DeviceResolver.query()` | Resuelve un dispositivo registrado sin cambiar su identidad ni su disponibilidad. Valida también la coherencia entre IP literal y tipo A/AAAA. |

Aunque la consulta DNS independiente permite otros tipos, el recorrido de monitoreo por nombre usa A y toma la primera dirección devuelta. No sustituye el hostname guardado por la IP resuelta.

### 3.3. Cómo se interpreta el resultado

| Resultado de observación | Significado | Disponibilidad guardada |
| --- | --- | --- |
| `up` | Consulta SNMP correcta y sin anomalía según la política implementada. | Pasa a `up` si la observación es vigente. |
| `abnormal` | Consulta correcta con una anomalía de interfaz. | Pasa a `abnormal` si es vigente. |
| `down` | El agente SNMP no respondió dentro del plazo. | Pasa a `down` si es vigente. |
| `error` | Falló DNS, el protocolo, un límite u otra validación contemplada. | Conserva la disponibilidad previa. |

Un timeout prueba falta de respuesta SNMP; puede deberse a conectividad, agente detenido o comunidad incorrecta. No demuestra por sí solo que el equipo físico esté apagado.

### 3.4. Qué hace el laboratorio

[`lab/snmp.py`](../src/network_monitor/lab/snmp.py) contiene `HostMetrics`, `HostInstrumentation` y `SNMPService`: publica datos del anfitrión mediante psutil y PySNMP. Los clientes del monitor intercambian paquetes reales con ese agente.

Los demás servicios están en `lab/dns.py`, `lab/smtp.py` y `lab/ftp.py`. El supervisor se ejecuta en otro proceso Python. Es importante distinguir **el cliente** en `protocols/`, que consume un servicio, de **su servidor de laboratorio** en `lab/`, que responde solicitudes.

## 4. Integración de los dos modelos concurrentes

Ambos se implementan en [`web/server.py`](../src/network_monitor/web/server.py). `Server.serve_forever()` consulta `settings.mode` y elige el método correspondiente.

### 4.1. Modelo `threaded`

`_serve_threaded()` acepta conexiones y trata de adquirir un cupo de `BoundedSemaphore`. Si no hay cupo, cierra la conexión excedente. Para una conexión admitida inicia un hilo que ejecuta `_handle_client()`.

Ese hilo recibe bytes con `recv()`, acumula la entrada, llama a `_dispatch()` y envía la respuesta con `sendall()`. Un timeout o una desconexión termina esa atención. El bloque `finally` elimina el socket del conjunto de clientes, lo cierra y libera el cupo.

Un cliente lento ocupa su propio hilo y un cupo, pero los demás clientes admitidos pueden continuar. El límite evita crear hilos sin control.

### 4.2. Modelo `select`

`_serve_select()` configura sockets no bloqueantes y mantiene un diccionario de conexiones. `select.select()` informa cuáles tienen datos disponibles o pueden aceptar salida.

Cada conexión conserva un `Connection`: entrada incompleta, respuesta pendiente, última actividad y cierre solicitado. El servidor usa `send()` y elimina únicamente los bytes enviados; conserva el resto para otra iteración. También cierra conexiones inactivas y limita clientes.

El bucle no necesita un hilo HTTP por cliente. Sin embargo, la aplicación sigue usando hilos para monitoreo, DNS y entregas. Las consultas breves a SQLite siguen siendo síncronas y pueden retrasar el bucle si el almacenamiento espera.

### 4.3. Código compartido y comparación

`_dispatch()` usa `parse_request()` de [`web/http.py`](../src/network_monitor/web/http.py). El analizador espera hasta tener encabezados y cuerpo completos, devuelve una solicitud y conserva los bytes restantes. `Application.handle()` procesa las mismas rutas en ambos modos.

| Aspecto | `threaded` | `select` |
| --- | --- | --- |
| Espera de red HTTP | Socket bloqueante con timeout por cliente. | Sockets no bloqueantes y multiplexación. |
| Atención HTTP | Un hilo por conexión admitida. | Un bucle administra las conexiones. |
| Envío | `sendall()`. | `send()` parcial y buffer pendiente. |
| Límite de clientes | Semáforo. | Tamaño del diccionario de conexiones. |
| Monitoreo y reglas | Coordinador, monitor y SQLite compartidos. | Los mismos componentes. |

Para cambiar el modo con el script usa `DNM_MODE=select scripts/run.sh`. La CLI Python también admite `--mode`; los argumentos aceptados por cada envoltorio Bash se consultan con `--help`. La comparación de rendimiento debe usar la misma carga y entorno; una prueba local no establece capacidad productiva.

## 5. Sincronización concurrente: mecanismos y secciones críticas

**Concurrencia** significa que varias operaciones progresan durante el mismo intervalo. **Sincronización** establece quién puede modificar un recurso compartido y en qué condiciones.

### 5.1. Mecanismos concretos

| Mecanismo y ubicación | Recurso protegido y propósito |
| --- | --- |
| `DeviceRegistry._lock` en [`storage/devices.py`](../src/network_monitor/storage/devices.py) | Todos los repositorios de esa instancia comparten la misma conexión SQLite y el mismo `Lock`. Evita entrelazar su uso entre hilos. `check_same_thread=False` permite compartirla, pero no reemplaza el bloqueo. |
| `_lock` en [`monitoring/coordinator.py`](../src/network_monitor/monitoring/coordinator.py) | Protege admisión, caché de tareas, dispositivos activos y registro local de finalización. |
| `_recovery_lock` en el coordinador | Impide que varios trabajadores de la instancia recuperen simultáneamente el mismo conjunto de tareas. |
| `_slots = BoundedSemaphore(...)` en el coordinador | Limita el total admitido a `workers + queue_capacity`. Se adquiere antes de crear/admitir el trabajo y se libera al terminar su gestión local. |
| `_tasks = queue.Queue(...)` en el coordinador | Entrega tareas de forma segura entre productores y trabajadores. `get()` extrae; `task_done()` registra que terminó su manejo. |
| `_clients_lock` y `_slots` en [`web/server.py`](../src/network_monitor/web/server.py) | Protegen el conjunto de clientes y los cupos del modo con hilos. |
| `threading.Event` en servidor y trabajadores | Comunica parada y permite esperas que pueden interrumpirse al cerrar. |
| Transacciones y restricciones en [`storage/schema.py`](../src/network_monitor/storage/schema.py) | Coordinan también conexiones/procesos distintos: nombre único, un trabajo activo por dispositivo, evento único de notificación y reporte único por incidente. |
| Bloqueos del sistema operativo en [`lab/control.py`](../src/network_monitor/lab/control.py) | `FileLock` coordina operaciones y propiedad de la instancia del laboratorio. |

### 5.2. Qué hace cada parte del coordinador

En [`MonitoringCoordinator`](../src/network_monitor/monitoring/coordinator.py):

- `submit()` valida que exista el dispositivo, adquiere capacidad, crea la tarea persistente y la entrega a la cola. La restricción de SQLite evita dos tareas activas para el mismo dispositivo, incluso desde instancias distintas.
- `_work()` extrae una tarea, confirma su inicio y reserva, llama a `monitor.observe()` y persiste la observación. Un fallo de una tarea no debe terminar el trabajador.
- `_recover()` busca trabajos sin propietario o con reserva vencida que puedan reclamarse. No toma trabajo con propietario vigente.
- `_finish_local()` actualiza la caché, retira el dispositivo del conjunto activo y libera capacidad. El historial durable permanece aunque la caché descarte entradas antiguas.
- `request_stop()` y `shutdown()` comunican cierre y esperan trabajadores. En el cierre del servidor se conservan las tareas pendientes para recuperación.

Con los valores de `.env.example`, hay 4 trabajadores y 32 cupos pendientes: capacidad total de 36 tareas admitidas. Eso no significa 36 consultas SNMP simultáneas; el número de trabajadores limita las consultas activas.

### 5.3. Transacción crítica del monitoreo

[`MonitoringStore.record()`](../src/network_monitor/storage/monitoring.py) realiza el siguiente trabajo bajo el bloqueo compartido y una transacción `BEGIN IMMEDIATE`:

1. Normaliza y valida la observación antes de escribir.
2. Busca si su ID ya existe: repetir el mismo contenido es idempotente; reutilizar el ID con datos diferentes falla.
3. Lee el dispositivo y la observación vigente más reciente.
4. Determina si la nueva observación puede aplicarse por su fecha. Una atrasada se conserva con `applied=false`.
5. Inserta el resultado y, si corresponde, actualiza la disponibilidad.
6. Calcula la transición e inserta el incidente, la notificación y el trabajo de reporte cuando procede.
7. Si recibió propietario de tarea, completa ese trabajo dentro de la misma transacción.

Si falla un paso de escritura, se revierte la transacción. Así se evita guardar un dispositivo caído sin el incidente o las entregas asociadas que debían acompañarlo.

**Por qué se necesitan `Lock` y transacción:** el `Lock` protege hilos de una instancia; SQLite coordina conexiones y procesos distintos. `BEGIN IMMEDIATE` reserva escritura antes de leer el estado previo. Un bloqueo local por sí solo no resuelve el acceso entre procesos.

### 5.4. Reservas y operaciones de red

[`storage/jobs.py`](../src/network_monitor/storage/jobs.py) usa propietario y `lease_until`. Las colas SMTP/reportes usan `claim_token` y vencimiento. El trabajador reclama bajo transacción, libera el bloqueo, hace la operación de red y confirma solo si conserva su propiedad.

DNS, SNMP, SMTP y FTP se ejecutan fuera del bloqueo de almacenamiento. Mantenerlo mientras un servidor remoto tarda impediría consultar o modificar otros datos locales.

Un `Future` permite esperar una tarea en el proceso actual; la recuperación tras reinicio depende de SQLite. No se recupera un objeto `Future` desde disco.

## 6. Ejemplo completo: ingreso de un dispositivo nuevo

### 6.1. Preparación y registro

Desde la raíz del proyecto, con dependencias instaladas y `.env` configurado:

```bash
scripts/start.sh
```

En otra terminal, registra un dispositivo contra HTTP. El puerto `1161` es el del agente de laboratorio; si se omite `snmp_port`, la API usa `161`.

```bash
curl -i -X POST http://127.0.0.1:8080/devices \
  -H 'Content-Type: application/json' \
  -d '{"name":"equipo-demostracion","host":"router.monitor.test","snmp_port":1161}'
```

Recorrido: `web/server.py` recibe bytes → `parse_request()` delimita HTTP → `Application._route()` valida campos → `DeviceRegistry.add_device()` genera UUID e inserta en SQLite → HTTP devuelve `201` y `Location`.

El nombre y el host deben ser texto no vacío, sin caracteres de control y dentro del máximo permitido. El puerto debe ser un entero entre 1 y 65535. El nombre tiene restricción única. Registrar el host no exige que DNS/SNMP respondan en ese momento.

Conserva el `id` devuelto como `ID_DISPOSITIVO`. Todavía no hay observación; el estado es `unknown`.

### 6.2. Solicitar el monitoreo

Sustituye los identificadores de ejemplo por los reales:

```bash
curl -i -X POST http://127.0.0.1:8080/monitoring/jobs \
  -H 'Content-Type: application/json' \
  -d '{"device_id":"ID_DISPOSITIVO"}'

curl http://127.0.0.1:8080/monitoring/jobs/ID_TAREA
curl http://127.0.0.1:8080/devices/ID_DISPOSITIVO
curl 'http://127.0.0.1:8080/results?device_id=ID_DISPOSITIVO'
```

El POST devuelve `202` con ID de tarea y estado de admisión `queued`. El trabajador puede empezar enseguida. Consulta la tarea hasta que termine: `completed` significa que se guardó una observación, incluso si su resultado fue `down` o `error`.

Recorrido interno: `coordinator.submit()` → `JobStore.create()` → cola → `_work()` → `DeviceMonitor.observe()` → DNS si hace falta → `SNMPClient.poll()` → `MonitoringStore.record()`.

### 6.3. Resultados que deben esperarse

| Situación | Respuesta o efecto esperado |
| --- | --- |
| Registro válido | `201`, ID nuevo y disponibilidad `unknown`. |
| Mismo nombre registrado otra vez | `409`; no se crea otro dispositivo con ese nombre. |
| Puerto inválido o campos no admitidos | `400`. |
| Monitorear un ID inexistente | `404`; no se admite una tarea para ese ID. |
| Capacidad agotada o tarea activa del dispositivo | `429`, con `Retry-After`; el cliente debe esperar antes de reintentar. |
| Primera consulta correcta | Observación `up`, dispositivo `up`; no crea incidente por la transición inicial `unknown → up`. |
| Falta de respuesta después de estar disponible | Observación `down`, incidente y trabajos de correo/reporte. |
| Otra consulta con el mismo estado `down` | Nuevo resultado, sin repetir el incidente de esa misma transición. |
| Nueva consulta correcta tras la caída | Incidente `recovered`, disponibilidad `up`, nuevo correo y reporte. |
| Error DNS | Resultado `error` y posible incidente `monitoring_error`; conserva la disponibilidad anterior. |

`_incident()` en [`storage/monitoring.py`](../src/network_monitor/storage/monitoring.py) decide esos eventos. Un error de monitoreo repetido con el mismo código se deduplica; un código diferente puede producir otro incidente. La política también registra recuperación después de un error de consulta.

### 6.4. Cómo validar el caso sin afectar dispositivos reales

[`test_five_protocol_incident_email_report_ftp_and_http()`](../tests/test_workflow.py) ejecuta un recorrido completo en ambos modos, con servicios controlados y tráfico real:

1. Registra por HTTP y comprueba `201`.
2. Consulta normalmente, provoca pérdida de respuestas SNMP y restablece la respuesta.
3. Comprueba que las tres tareas terminaron y sus observaciones se aplicaron.
4. Espera dos incidentes: `down` y `recovered`.
5. Comprueba dos reportes subidos y cuatro correos: uno por incidente y otro por cada reporte generado.
6. Compara bytes locales y FTP, SHA-256, recibo y documento HTTP.
7. Comprueba disponibilidad final `up` y vuelve a abrir SQLite para verificar persistencia.

Para mostrar una demostración operativa usa `scripts/demo.sh`: simula la pérdida de paquetes mediante un relay local y conserva datos propios en `data/demo/`. Esta demo sí envía mensajes y archivos a los destinos SMTP/FTP configurados.

## 7. Reportes: contenido, generación, almacenamiento y consulta

### 7.1. Cuándo se generan

Cuando se crea un incidente, `MonitoringStore.record()` llama a `enqueue_report()`. Cada incidente tiene como máximo un reporte por la restricción única de `incident_id`. También se puede solicitar mediante `POST /reports` con un `incident_id` existente; reutiliza el reporte si ya está encolado.

Los reportes automáticos representan incidentes; no se produce uno por cada alta de dispositivo o por cada lectura exitosa.

### 7.2. Información del documento y metadatos

[`ReportService.deliver_one()`](../src/network_monitor/reports/service.py) combina los identificadores del reporte con `ReportStore.source()` de [`storage/reports.py`](../src/network_monitor/storage/reports.py).

| Parte del JSON | Campos y significado |
| --- | --- |
| Encabezado | `report_schema`, `report_id`, `generated_at`. Identifican formato, documento y fecha de generación. |
| `incident` | ID, resultado y dispositivo asociados, tipo de evento, fecha, estado anterior/nuevo, descripción, nombre/host del dispositivo y dirección resuelta. |
| `monitoring_result` | ID, dispositivo, resultado, fecha de observación, IP, puerto, datos SNMP/anomalías o error, `applied` y disponibilidad resultante. |

El tipo de incidente puede ser `down`, `abnormal`, `recovered` o `monitoring_error`. Una consulta fallida puede llevar datos vacíos y detalles de error; no se inventan métricas que el agente no devolvió.

SQLite conserva además **metadatos de entrega**, separados del documento: nombre del archivo, SHA-256, bytes, estado, fechas, intentos, próxima ejecución, último error, ruta remota, destino FTP y recibo. El hash no es un campo insertado en el JSON que él mismo verifica.

### 7.3. Cómo se construye y publica

1. `ReportStore.claim()` reclama un trabajo con token y reserva temporal.
2. `ReportService.deliver_one()` valida UUID/nombre y obtiene la instantánea del incidente y su resultado.
3. Serializa JSON UTF-8 con claves ordenadas, sangría y rechazo de valores numéricos inválidos; comprueba el tamaño máximo.
4. `_materialize()` escribe un temporal, hace `flush()`/`fsync()` y reemplaza atómicamente el archivo final.
5. `ReportStore.generated()` guarda contenido, hash, tamaño y ruta, y encola el correo `report_generated` dentro de una transacción.
6. `FTPClient.upload_verified()` sube el contenido en modo binario, lo recupera y verifica su integridad.
7. Solo un recibo consistente permite marcar `uploaded`.

La primera generación puede pasar directamente de `generating` a `uploading`. Si la subida tiene un fallo transitorio, el documento queda disponible para reintento desde `ready`. Si se pierde el archivo local, se reconstruye desde el contenido persistido, que es la fuente autorizada.

Los reintentos conservan los bytes del documento generado. La espera aumenta exponencialmente y existe un máximo de intentos por fase. Los fallos definitivos o agotados requieren corregir la causa y solicitar reintento.

### 7.4. Dónde se encuentran y cómo se consultan

| Lugar o recurso | Qué contiene |
| --- | --- |
| `data/reports/incident-<ID_REPORTE>.json` | Copia local por defecto; configurable con `DNM_REPORT_DIRECTORY`. El UUID del nombre es el del reporte. |
| Tabla `reports` en `data/monitor.db` | Contenido canónico y metadatos; la ruta de la base se configura con `DNM_DATABASE`. |
| Servidor FTP configurado | Copia remota bajo `DNM_REPORT_FTP_DIRECTORY`; en el laboratorio se almacena bajo `data/lab/ftp/`. |
| `GET /reports` | Lista de reportes y estados. |
| `GET /reports/ID_REPORTE` | Metadatos y documento si ya está generado. |
| `GET /reports/ID_REPORTE/download` | Bytes JSON originales de SQLite, previa comprobación SHA-256. |
| `POST /reports/ID_REPORTE/retry` con `{}` | Solicita reactivar un fallo elegible. |

La descarga HTTP no depende de que FTP responda. Los objetos JSON de la API convierten enteros mayores que la precisión exacta de JavaScript a texto; la descarga conserva los bytes originales del reporte.

### 7.5. Qué llevan los correos

[`notification_message()`](../src/network_monitor/protocols/smtp.py) crea asunto, remitente, destinatario, fecha y `Message-ID` estable. El cuerpo incluye dispositivo, host, IP, fecha UTC, tipo de incidente, descripción e ID del incidente; agrega anomalías cuando existen. Para `report_generated` incorpora ID y nombre del reporte. El mensaje no adjunta automáticamente el archivo JSON.

[`DeliveryService.deliver_one()`](../src/network_monitor/notifications/delivery.py) reclama una notificación, realiza SMTP fuera del bloqueo y confirma o programa el reintento. Los estados principales son `pending → sending → sent`, o `failed`.

SMTP y reportes tienen trabajadores independientes. No hay garantía de orden de recepción de ambos correos. Una confirmación SMTP ambigua puede producir duplicados en reintentos; el ID estable no equivale a entrega exactamente una vez de extremo a extremo.

## 8. Cómo se realizan las pruebas y la validación

### 8.1. Niveles de comprobación

| Nivel | Qué valida | Código principal |
| --- | --- | --- |
| Configuración y entrada | Rangos, campos, errores, entorno y argumentos. | [`test_config.py`](../tests/test_config.py), [`test_server.py`](../tests/test_server.py), [`test_scripts.py`](../tests/test_scripts.py). |
| Protocolos | Solicitudes/respuestas reales, timeouts, datos inválidos, límites y precisión. | [`test_dns.py`](../tests/test_dns.py), [`test_snmp.py`](../tests/test_snmp.py), [`test_smtp.py`](../tests/test_smtp.py), [`test_ftp.py`](../tests/test_ftp.py). |
| Persistencia y sincronización | Atomicidad, idempotencia, orden temporal, múltiples conexiones y recuperación. | [`test_monitoring_storage.py`](../tests/test_monitoring_storage.py), [`test_coordinator.py`](../tests/test_coordinator.py). |
| API y panel | Recursos, filtros, estadísticas, registro, tareas, descargas y reintentos. | [`test_administration_api.py`](../tests/test_administration_api.py). |
| Reportes e integración | Documento inmutable, transacciones, SMTP/FTP y flujo de cinco protocolos. | [`test_reports.py`](../tests/test_reports.py), [`test_workflow.py`](../tests/test_workflow.py). |
| Ciclo de vida y laboratorio | Arranque parcial, parada, identidad, límites, reinicio y limpieza. | [`test_lifecycle.py`](../tests/test_lifecycle.py), [`test_lab.py`](../tests/test_lab.py), [`test_lab_control.py`](../tests/test_lab_control.py). |
| Aceptación | Escenarios completos con ambos modelos y dos entornos. | [`tests/acceptance/`](../tests/acceptance/). |

[`tests/conftest.py`](../tests/conftest.py) proporciona servicios controlados: reciben tráfico TCP/UDP local y pueden provocar errores o pérdidas. `tmp_path` aísla bases y archivos. Las pruebas no requieren utilizar el registro ni los servicios activos del usuario.

### 8.2. Pruebas clave que conviene saber explicar

| Prueba | Qué demuestra |
| --- | --- |
| `test_workers_capacity_per_device_admission_and_independent_state` en `test_coordinator.py` | Respeta capacidad, exclusión por dispositivo e independencia de trabajos. |
| `test_lost_job_ownership_rolls_back_observation_and_state` en `test_coordinator.py` | Un trabajador que pierde propiedad no puede confirmar cambios parciales. |
| `test_independent_connections_serialize_same_device_transitions` en `test_monitoring_storage.py` | Las garantías de SQLite funcionan entre conexiones distintas. |
| `test_out_of_order_results_are_saved_without_reverting_state` en `test_monitoring_storage.py` | Conserva muestras antiguas sin revertir la disponibilidad vigente. |
| `test_retry_is_idempotent_but_conflicting_id_reuse_is_rejected` en `test_monitoring_storage.py` | Distingue una repetición válida de una reutilización conflictiva del ID. |
| `test_incident_transaction_rolls_back_if_report_queue_insert_fails` en `test_reports.py` | Si falla la creación del trabajo de reporte, revierte el conjunto del incidente. |
| `test_missing_or_corrupt_local_file_is_rebuilt_from_committed_content` en `test_reports.py` | SQLite permite reconstruir la copia local. |
| `test_generated_json_file_database_and_ftp_bytes_match` en `test_reports.py` | Base, archivo y FTP conservan el mismo documento. |
| `test_monitoring_submission_is_nonblocking_bounded_and_queryable` en `test_administration_api.py` | La solicitud HTTP encola y responde sin esperar la consulta SNMP. |

### 8.3. Comandos para ejecutarlas

Requiere el entorno virtual y los extras de desarrollo/laboratorio. Si aún no están instalados:

```bash
.venv/bin/python -m pip install '.[dev,lab]'
```

Comprobación integral del repositorio:

```bash
scripts/check.sh --with-lab-config
```

[`check.sh`](../scripts/check.sh) ejecuta sintaxis Bash, Ruff, comprobación de formato, `pip check` y pytest. La opción adicional valida la configuración del laboratorio sin iniciar sus servicios. Su código de salida debe ser cero para considerar completa esa ejecución.

Para revisar específicamente el caso de dispositivo, concurrencia y reportes:

```bash
.venv/bin/python -m pytest -q --tb=short \
  tests/test_server.py tests/test_administration_api.py \
  tests/test_monitoring_storage.py tests/test_coordinator.py \
  tests/test_reports.py tests/test_workflow.py
```

Para generar evidencia nueva de aceptación, elige una ruta que todavía no exista:

```bash
scripts/scenarios.sh --output data/evidence/validacion-exposicion
```

O ejecuta directamente:

```bash
.venv/bin/python -m pytest -q tests/acceptance \
  --evidence-dir data/evidence/validacion-exposicion
```

Son alternativas: no ejecutes la segunda sobre el directorio que acaba de crear la primera. Las pruebas abren sockets locales y necesitan permiso del entorno para hacerlo.

### 8.4. Escenarios y evidencia verificable

`acceptance/test_scenarios.py` y `acceptance/test_python_lab.py` cubren conexiones simultáneas, conexión persistente, monitoreo simultáneo, incidentes concurrentes, SMTP, integridad FTP, DNS, desconexión durante monitoreo, consistencia y comparación de modalidades.

La matriz principal es **10 escenarios × 2 modalidades × 2 entornos = 40 casos**. Se agregan **4 casos** de persistencia/reinicio y límites/limpieza. Esto describe los escenarios operativos; no es el número total de pruebas de todo el repositorio.

`acceptance/reporting.py`, `presentation.py` y `conftest.py` organizan resultados y artefactos. La evidencia incluye `evidence.json`, `index.html`, `manifest.json`, mensajes EML, sobres SMTP, reportes y registros. El manifiesto permite revisar hashes de los artefactos.

Una carpeta de evidencia por sí sola no acredita éxito: hay que comprobar estado completo, resultados de escenarios y limpieza. La evidencia histórica está en [`evidence/python-lab-phase4/`](../evidence/python-lab-phase4/) y [`evidence/objective-12/`](../evidence/objective-12/). La documentación histórica de la entrega registra 384 pruebas. Al preparar esta guía, el 8 de diciembre de 2026, `.venv/bin/python -m pytest --collect-only -q` recolectó **405 pruebas** en el checkout actual. Recolectar no equivale a ejecutarlas y aprobarlas; esta comprobación documental no ejecutó la suite.

## 9. Directorios y archivos: mapa detallado

### 9.1. Raíz del repositorio y directorios auxiliares

| Ruta | Contenido y responsabilidad |
| --- | --- |
| [`README.md`](../README.md) | Entrada a instalación, capacidades, comandos y guías. |
| [`pyproject.toml`](../pyproject.toml) | Paquete, Python mínimo, dependencias, extras, ejecutable `dnm`, archivos estáticos y configuración pytest/Ruff. |
| `.env` y [`.env.example`](../.env.example) | Configuración local y plantilla. `.env` puede contener credenciales; no debe copiarse en evidencias públicas. |
| [`PROYECTO FINAL.pdf`](../PROYECTO%20FINAL.pdf) | Enunciado académico al que se vinculan requisitos y escenarios. |
| [`LICENSE`](../LICENSE) | Licencia del repositorio. |
| [`src/`](../src/) | Código instalable. El paquete principal es `network_monitor`. Puede contener metadatos de instalación generados. |
| [`scripts/`](../scripts/) | Accesos Bash y utilidades operativas Python. |
| [`tests/`](../tests/) | Pruebas automatizadas. |
| [`docs/`](./) | Arquitectura, API, protocolos, instalación, implementación y exposición. |
| [`evidence/`](../evidence/) | Evidencias históricas conservadas. |
| `data/` | Datos de ejecución: base, reportes, laboratorio, demos y evidencia nueva. |
| `build/` | Productos de construcción del paquete; no es la fuente principal que se edita. |
| `.venv/` | Intérprete y dependencias instaladas del entorno virtual. |
| `.pytest_cache/`, `.ruff_cache/`, `__pycache__/` | Cachés de herramientas e intérprete, regenerables. |
| `.git/`, `.idea/`, `.codex/`, `.junie/` | Control de versiones y configuración de herramientas presentes en el checkout; no ejecutan el monitoreo. |

### 9.2. `src/network_monitor/`: comandos

Todos estos adaptadores conectan argumentos de consola con los servicios del sistema; no son copias de la lógica de cada protocolo.

| Archivo | Función |
| --- | --- |
| [`monitor_command.py`](../src/network_monitor/monitor_command.py) | Monitorea dispositivos seleccionados o todos, coordina trabajos y expresa resultados en consola. |
| [`dns_command.py`](../src/network_monitor/dns_command.py) | Consulta un nombre o dispositivo y presenta el resultado DNS. |
| [`snmp_command.py`](../src/network_monitor/snmp_command.py) | Consulta SNMP; con guardado persiste la observación y sus efectos. |
| [`ftp_command.py`](../src/network_monitor/ftp_command.py) | Lista, descarga o sube archivos mediante el cliente FTP. |
| [`history_command.py`](../src/network_monitor/history_command.py) | Consulta resultados e incidentes almacenados. |
| [`notification_command.py`](../src/network_monitor/notification_command.py) | Lista, envía o reactiva notificaciones. |
| [`report_command.py`](../src/network_monitor/report_command.py) | Lista, consulta, encola, procesa o reactiva reportes. |
| [`doctor_command.py`](../src/network_monitor/doctor_command.py) | Diagnostica configuración y servicios sin crear registros ni enviar mensajes. |
| [`demo_command.py`](../src/network_monitor/demo_command.py) | Orquesta disponibilidad, pérdida de respuestas y recuperación; conserva resumen y artefactos. |
| `__init__.py` | Identifica el paquete. Los `__init__.py` de subdirectorios pueden exponer importaciones públicas; no deben confundirse con los coordinadores operativos. |

`start_command.py`, `server_command.py`, `runtime.py`, `lifecycle.py`, `config.py` y `__main__.py` se explican en la sección de composición.

### 9.3. `web/`, `monitoring/` y `protocols/`

| Directorio/archivo | Responsabilidad |
| --- | --- |
| `web/server.py` | Sockets y modelos `threaded`/`select`. |
| `web/http.py` | Parser, límites, respuestas, validación, rutas y descarga verificada. |
| [`web/dns_jobs.py`](../src/network_monitor/web/dns_jobs.py) | `DNSJobs`: cola acotada e historial temporal de consultas DNS del panel. No es la cola persistente de monitoreo. |
| [`web/static/index.html`](../src/network_monitor/web/static/index.html) | Estructura del panel, formularios, tablas y diálogos. |
| [`web/static/app.js`](../src/network_monitor/web/static/app.js) | `api()` hace peticiones; `render*()` presenta datos; eventos registran dispositivos, solicitan operaciones y reintentos. El refresco periódico consulta estado cada tres segundos cuando la página está visible. |
| [`web/static/app.css`](../src/network_monitor/web/static/app.css) | Apariencia y adaptación visual del panel. |
| `monitoring/service.py` | Recolección y política de anomalías. |
| `monitoring/coordinator.py` | Admisión, trabajadores y recuperación. |
| `monitoring/resolution.py` | Resolución asociada a la identidad registrada. |
| `protocols/dns.py`, `snmp.py` | Clientes de resolución y métricas. |
| [`protocols/smtp.py`](../src/network_monitor/protocols/smtp.py) | Construcción y envío de mensajes; plazos, errores, autenticación y STARTTLS configurables. |
| [`protocols/ftp.py`](../src/network_monitor/protocols/ftp.py) | `_Session` maneja conexión, respuestas y canal pasivo; `FTPClient` expone operaciones y transferencia verificada. Implementa control y datos con sockets directos. |
| [`protocols/__init__.py`](../src/network_monitor/protocols/__init__.py) | Declara contratos mediante `typing.Protocol`; las implementaciones concretas están en los archivos de cada protocolo. |

### 9.4. `storage/`, `notifications/` y `reports/`

| Archivo | Partes importantes y función |
| --- | --- |
| [`storage/schema.py`](../src/network_monitor/storage/schema.py) | `initialize_schema()` activa integridad referencial, crea/migra tablas e índices y controla versión de esquema. La versión implementada es 4; una posterior desconocida se rechaza. |
| [`storage/devices.py`](../src/network_monitor/storage/devices.py) | `DeviceRegistry`: conexión, bloqueo compartido, altas, lecturas y construcción de repositorios. |
| [`storage/jobs.py`](../src/network_monitor/storage/jobs.py) | `JobStore.create/recover/start/finish/release()` administra trabajos, propietarios y reservas; `complete_job()` integra el cierre con la transacción de observación. |
| [`storage/monitoring.py`](../src/network_monitor/storage/monitoring.py) | `Observation`, `_incident()` y `MonitoringStore.record()` implementan validación, historial, disponibilidad y transición atómica. |
| [`storage/notifications.py`](../src/network_monitor/storage/notifications.py) | `enqueue_incident()` crea eventos deduplicados; `NotificationStore.claim/finish/retry()` gestiona entrega, reservas y reintentos. |
| [`storage/reports.py`](../src/network_monitor/storage/reports.py) | `enqueue_report()` y `ReportStore` administran documento único, fuente, reserva, generación, subida, fallo, reintento y consulta. |
| [`storage/administration.py`](../src/network_monitor/storage/administration.py) | `AdministrationStore.page/result/statistics()` reúne consultas paginadas, detalle y estadísticas. |
| [`notifications/delivery.py`](../src/network_monitor/notifications/delivery.py) | Servicio de entrega SMTP y trabajador continuo `NotificationDispatcher`. |
| [`reports/service.py`](../src/network_monitor/reports/service.py) | Generación, materialización atómica, hash, subida y trabajador `ReportDispatcher`. |

Las seis tablas principales son `devices`, `monitoring_jobs`, `monitoring_results`, `incidents`, `notifications` y `reports`. Resultados describen observaciones; incidentes describen transiciones o errores relevantes; tareas describen ejecución. Sus estados tienen significados distintos.

### 9.5. `lab/`: servicios y supervisión

| Archivo | Función |
| --- | --- |
| [`config.py`](../src/network_monitor/lab/config.py) | `LabSettings` y funciones de carga validan listeners, puertos, rutas y configuración de clientes del laboratorio. |
| [`base.py`](../src/network_monitor/lab/base.py) | Base para servicios con ciclo de vida asíncrono. |
| [`runtime.py`](../src/network_monitor/lab/runtime.py) | `Laboratory` compone servicios, inicia, comprueba y cierra. |
| [`dns.py`](../src/network_monitor/lab/dns.py) | Servidor DNS por UDP/TCP con respuestas del dominio de laboratorio. |
| [`snmp.py`](../src/network_monitor/lab/snmp.py) | Agente de solo lectura con métricas del anfitrión. |
| [`smtp.py`](../src/network_monitor/lab/smtp.py) | Servidor aiosmtpd; `MailStore.save()` publica mensaje y sobre de forma atómica antes de confirmar aceptación. |
| [`ftp.py`](../src/network_monitor/lab/ftp.py) | Servidor FTP pasivo con límites de clientes, transferencias, rutas y puertos. |
| [`control.py`](../src/network_monitor/lab/control.py) | `LabController` y `FileLock`: operaciones, identidad, estado, canal local autenticado y control de instancia. |
| [`supervisor.py`](../src/network_monitor/lab/supervisor.py) | Proceso supervisor: configura registros, inicia/verifica servicios, publica estado y responde al control local. |
| [`command.py`](../src/network_monitor/lab/command.py) | Operaciones `lab start/status/stop/validate/logs/mail`. |
| [`__main__.py`](../src/network_monitor/lab/__main__.py) | Entrada ejecutable del subpaquete. |

### 9.6. `scripts/`, pruebas y datos generados

En [`scripts/`](../scripts/), `setup.sh` prepara el entorno; `start.sh` inicia el conjunto; `run.sh` inicia HTTP; `lab.sh` administra servicios; `doctor.sh` diagnostica. `dns.sh`, `snmp.sh`, `ftp.sh`, `monitor.sh`, `history.sh`, `notifications.sh` y `reports.sh` delegan a comandos Python. `logs.sh` facilita consultar registros; `demo.sh` muestra el flujo; `check.sh` valida el repositorio; `scenarios.sh` genera aceptación y evidencia.

[`scripts/lib/common.sh`](../scripts/lib/common.sh) centraliza raíz, intérprete y validaciones. [`configure_gmail.py`](../scripts/configure_gmail.py) configura SMTP Gmail con prueba de envío; [`presentation.py`](../scripts/presentation.py) apoya las demostraciones. [`expo.sh`](../scripts/expo.sh) y [`expo/`](../scripts/expo/) reúnen demostraciones numeradas desde preparación hasta Gmail opcional, incluyendo HTTP, DNS, SNMP, incidentes, correo, FTP, desconexión, consistencia, modalidades, reinicio y límites.

En `tests/`, además de las pruebas de la sección 8, `test_operations.py` cubre operación/diagnóstico/demo, `test_presentation.py` presentación y `test_configure_gmail.py` configuración Gmail. `acceptance/helpers.py` y sus fixtures preparan servicios y acciones; `acceptance/test_reporting.py` comprueba que la evidencia no declare éxito completo si faltan cobertura o limpieza.

Con las rutas por defecto, los datos se distribuyen así; algunos directorios solo aparecen cuando se ejecuta la operación correspondiente:

```text
data/
  monitor.db                   Registro, historial y colas persistentes SQLite
  reports/                     JSON de incidentes generados
  lab/
    ftp/                       Archivos recibidos por el servidor FTP local
    mail/<id>/message.eml      Correo completo recibido
    mail/<id>/envelope.json    Remitente, destinatarios, fecha, origen y tamaño
    logs/                     Registros de servicios, supervisor y arranque
    run/state.json            Identidad y datos de control de instancia
    run/instance.lock         Bloqueo de propiedad del supervisor
    run/operations.lock       Bloqueo de operaciones administrativas
  demo/                        Ejecuciones de demostración y sus artefactos
  evidence/                    Evidencia nueva de escenarios de aceptación
```

Los logs explican eventos operativos; la base conserva estado estructurado; los reportes son documentos de incidentes; la evidencia reúne artefactos para demostrar una prueba. No deben tratarse como archivos equivalentes.

## 10. Preguntas que podrían hacerte y respuestas

| Pregunta | Respuesta para la exposición |
| --- | --- |
| ¿Dónde comienza la ejecución? | En `__main__.py:main()`. La operación elegida llega a los comandos; `runtime.py:create_server()` compone el servidor y sus dependencias. |
| ¿Dónde se integran los modelos? | `Server.serve_forever()` elige entre `_serve_threaded()` y `_serve_select()`; ambos usan `Application`, coordinador, monitor y almacenamiento. |
| ¿Registrar un equipo comprueba que exista? | Guarda y valida su identidad/configuración; la conectividad se comprueba al solicitar monitoreo. |
| ¿El panel monitorea cada tres segundos? | Refresca datos cada tres segundos mientras está visible. El sondeo SNMP se solicita aparte. |
| ¿Qué pasa si cierro el navegador? | Una tarea ya admitida es independiente de la conexión HTTP y queda persistida. El cliente puede consultar después su ID. |
| ¿Por qué responde `202`? | La operación fue aceptada para ejecución; todavía debe consultarse la tarea para conocer su resultado. |
| ¿Una tarea `completed` indica dispositivo sano? | Indica observación guardada. Hay que revisar `outcome`, error y disponibilidad. |
| ¿Cómo evitan dos consultas activas del mismo dispositivo? | Mediante admisión y un índice único parcial de SQLite para tareas `queued`/`running`. |
| ¿Por qué hay hilos cuando usan `select`? | `select` cambia la atención HTTP. Los trabajadores de monitoreo, DNS y entregas siguen ejecutando operaciones separadas. |
| ¿El GIL elimina las carreras? | No protege por sí solo operaciones compuestas ni transacciones; se usan bloqueos, colas y restricciones explícitas. |
| ¿Un `Lock` coordina dos procesos? | No. Para estado persistente se usan transacciones/restricciones SQLite; el supervisor usa bloqueos del sistema operativo. |
| ¿Qué pasa si una muestra llega tarde? | Se guarda con `applied=false` y no revierte el estado actual. |
| ¿Dónde se decide si hay incidente? | En `_incident()` de `storage/monitoring.py`, al comparar resultado y estado previo dentro de la transacción. |
| ¿Por qué no hay reporte al dar de alta un dispositivo? | El alta no es un incidente. El reporte se asocia a un incidente existente. |
| ¿Cómo evitan reportes duplicados? | Un reporte por `incident_id`, más reservas y tokens para coordinar procesamiento. |
| ¿Qué pasa si FTP falla después de generar el JSON? | El contenido queda persistido; un fallo elegible reintenta la subida sin regenerar el documento. |
| ¿Basta una respuesta FTP de transferencia completa? | El cliente recupera y verifica el contenido; solo entonces registra una carga verificada. |
| ¿SHA-256 cifra o autentica el reporte? | Es un resumen para comprobar integridad; no es cifrado ni firma de identidad. |
| ¿Si SMTP falla se pierde el incidente? | El incidente y la notificación ya están en SQLite. El trabajador conserva el fallo y aplica la política de reintento. |
| ¿Cada reporte envía un adjunto? | El correo de generación incluye ID y nombre; el JSON se consulta/descarga por HTTP o se publica por FTP. |
| ¿Qué ocurre al reiniciar? | Persisten registro, historial y trabajos. Se recupera trabajo liberado o con reserva vencida; no se roba una reserva vigente. |
| ¿Qué información depende del laboratorio? | Los servidores locales de DNS/SNMP/SMTP/FTP. Los clientes pueden usar destinos externos configurados. |
| ¿Cómo prueban una caída sin apagar un router? | Los servicios de prueba omiten respuestas y la demo usa un relay que descarta paquetes reales. |
| ¿Qué limita el crecimiento de trabajo concurrente? | Clientes máximos, semáforos, cola, trabajadores, plazos y límites de datos. El historial durable no tiene retención automática. |
| ¿Esto ya está listo para producción? | Su alcance actual es laboratorio: falta autenticación HTTP, HTTPS, programación periódica y retención automática, entre otras necesidades operativas. |
| ¿Cómo demostrarías que funciona? | Mostraría alta, tarea, resultado, caída/recuperación, incidentes, correos y reportes; después las pruebas y la igualdad de bytes/hashes. |

## 11. Orden sugerido para explicar el código en vivo

1. Abrir `runtime.py` para mostrar cómo se conectan los componentes.
2. Abrir `web/server.py` y comparar los dos métodos de atención.
3. Seguir registro y creación de tarea en `web/http.py`.
4. Mostrar `submit()` y `_work()` en el coordinador.
5. Explicar `observe()`, los OID y `anomalies()`.
6. Mostrar `record()` y `_incident()` para demostrar la transacción y la política de eventos.
7. Abrir `reports/service.py`, `storage/reports.py` y `notifications/delivery.py` para seguir las entregas.
8. Cerrar con `tests/test_workflow.py` y la evidencia de aceptación: qué se ejecutó, qué se afirmó y qué artefacto lo demuestra.

Para detalles adicionales consulta [arquitectura](architecture.md), [API](api.md), [protocolos](protocols.md), [instalación](installation-and-usage.md) y [escenarios de exposición](escenarios-exposicion.md).
