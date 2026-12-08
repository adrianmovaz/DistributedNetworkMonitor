# Migración del laboratorio a Python

[Inicio](../README.md) · [Arquitectura actual](architecture.md) · [Requisitos](requirements.md)

## Estado y alcance

Las cinco fases están completadas: diseño, servicios Python, supervisor, aceptación y entrega.
Se retiraron los archivos Docker anteriores y se actualizaron las guías operativas.
La instalación y el arranque se verificaron desde un clon limpio con un entorno virtual nuevo.

Las secciones de diseño y resultados anteriores conservan la historia de la migración.
La operación vigente se describe en [instalación y uso](installation-and-usage.md).

El objetivo es ejecutar la plataforma y sus servicios de laboratorio con Python y sus
librerías, sin Docker, Compose, Mailpit, dnsmasq o Net-SNMP instalados. Se mantiene Python
3.11 como mínimo. La interfaz principal será Python; Bash será un acceso opcional.
El monitor seguirá admitiendo servidores y agentes externos configurados por el usuario.

## Revisión del PDF

Se revisaron las siete páginas de [PROYECTO FINAL.pdf](../PROYECTO%20FINAL.pdf).
El PDF permite servicios y agentes de laboratorio, pero no exige Docker.

| Restricción | Fuente | Decisión |
| --- | --- | --- |
| Servidor HTTP con sockets, sin framework que oculte su gestión | Páginas 2 y 6, secciones 3 y 9 | Conservar el servidor y sus dos modalidades |
| Cliente FTP con sockets, canal de control/datos, autenticación y modo pasivo | Página 2, módulo 2 | Conservar el cliente actual |
| Para HTTP y FTP no se permiten bibliotecas especializadas | Página 6, sección 9 | Aplicar el criterio conservador también al servidor FTP nuevo: sockets y biblioteca estándar; no incorporar pyftpdlib |
| Bibliotecas permitidas para SNMP, SMTP y DNS | Páginas 3 y 6 | Usar PySNMP, aiosmtpd y dnspython |
| Consultas SNMP reales e información de interfaces y tráfico | Página 3, módulo 3 | Agente local que exponga métricas del equipo, con paquetes SNMP reales |
| Operaciones mediante protocolos, sin simular sus resultados | Página 7, sección 9 | Mantener TCP/UDP real; no reemplazar entregas por escritura directa del cliente en carpetas |
| Integración, concurrencia, sincronización y diez escenarios | Páginas 3 a 6 | Mantener API, SQLite, trabajadores, primitivas y aceptación en ambas modalidades |

La autorización de servidores externos permite interpretar la restricción FTP como
referida al cliente entregado. Se elige implementar también el servidor con sockets para
evitar depender de esa interpretación. Esto ajusta la propuesta inicial de pyftpdlib.

## Inventario inicial de impacto (fase 1)

Esta tabla conserva el diagnóstico inicial y las decisiones por fase; no describe
dependencias actuales. Los archivos Docker enumerados se retiraron en fase 5.

| Ubicación | Situación actual | Cambio previsto |
| --- | --- | --- |
| `compose.yaml` | Coordina SNMP, DNS, FTP y SMTP | Retirar en fase 5 |
| `infra/network/` | Debian, Net-SNMP, dnsmasq y configuración | Sustituir por servicios Python; retirar en fase 5 |
| `infra/ftp/Dockerfile` | Ejecuta pyftpdlib y conserva reportes en volumen Docker | Sustituir por servidor con sockets y carpeta local |
| `.dockerignore` | Contexto de construcción | Retirar en fase 5 |
| `pyproject.toml` | Declara clientes y herramientas; comando `dnm` | Agregar extra `lab` con aiosmtpd y psutil; fijar rangos tras verificar compatibilidad |
| `src/network_monitor/__main__.py` | CLI de operaciones y HTTP | Agregar `lab` y `start` sin romper comandos existentes |
| `src/network_monitor/config.py`, `.env.example` | Configuración de clientes independiente de Compose | Incorporar configuración del laboratorio con validación separada |
| `scripts/lib/common.sh` | Helpers de Docker y Compose | Retirar helpers al terminar la migración |
| `scripts/lab.sh`, `logs.sh`, `start.sh` | Delegan en Docker o arrancan Compose | Convertir en envoltorios de los comandos Python |
| `scripts/check.sh` | Validación opcional de Compose | Hacer que `--with-lab-config` valide el laboratorio Python sin abrir sockets |
| `scripts/setup.sh` | Instala el extra `dev` | Preparar también `lab`; documentar instalación Python equivalente |
| `scripts/doctor.sh`, `demo.sh`, `run.sh`, `scenarios.sh` | Operaciones Python; algunas ayudas mencionan Docker | Conservar función y corregir ayudas afectadas |
| `tests/test_scripts.py` | Copia Compose y usa un Docker falso | Reemplazar esas expectativas por la CLI y ciclo de vida Python |
| `tests/conftest.py` | Servidores controlados y modos de fallo | Conservar aislamiento; extraer utilidades útiles sin importar pytest desde el laboratorio |
| `tests/acceptance/` | Diez escenarios con servicios controlados | Conservar escenarios; agregar validación explícita del laboratorio nuevo |
| `src/network_monitor/web/static/index.html` | Indica consultar mensajes en Mailpit | Dirigir a consulta de correo local |
| README y guías de instalación, scripts, arquitectura, implementación, protocolos, requisitos y resumen | Explican Docker/Mailpit y sus rutas | Actualizar a comandos Python, persistencia y evidencia nueva |
| `evidence/objective-12/` | Evidencia histórica con huella del código | Conservar intacta; generar evidencia en otro directorio |

El verbo inglés «Compose» en el docstring de `runtime.py` describe composición de
componentes; no es una dependencia de Docker y no requiere sustitución automática.

## Servicios y dependencias

| Servicio | Implementación objetivo | Escucha predeterminada |
| --- | --- | --- |
| HTTP | Servidor actual con `socket`, hilos y `select` | `127.0.0.1:8080/tcp` |
| DNS | `socketserver` y dnspython para mensajes y registros | `127.0.0.1:1053/udp` y TCP |
| SNMP | Respondedores GET/GETNEXT de PySNMP; psutil para métricas | `127.0.0.1:1161/udp` |
| SMTP | aiosmtpd y manejador de almacenamiento de mensajes | `127.0.0.1:1025/tcp` |
| FTP | `socket`/`socketserver`, autenticación y canales pasivos | `127.0.0.1:2121/tcp`; datos `30000–30009/tcp` |

dnspython y PySNMP ya están declarados. Las dependencias nuevas del extra `lab` serán
aiosmtpd y psutil. Usar el monitor contra servicios externos no exigirá instalar ese
extra. Se comprobará instalación en Python 3.11 y en la versión del entorno de desarrollo
antes de cerrar la compatibilidad. En fase 2 se incorporan rangos aiosmtpd>=1.4.6,<2 y
psutil>=7,<8, con ejecución verificada en Python 3.14; la ejecución en 3.11 sigue pendiente.

aiosmtpd ofrece controladores de ejecución y un hook `handle_DATA` que recibe el contenido
del correo. Se utilizará para confirmar recepción después de persistir el mensaje.
Véanse su [controlador](https://aiosmtpd.aio-libs.org/en/stable/controller.html) y
[manejadores](https://aiosmtpd.aio-libs.org/en/stable/handlers.html).
dnspython permite convertir mensajes DNS entre bytes y objetos mediante
[su API de mensajes](https://dnspython.readthedocs.io/en/stable/message-class.html).
psutil proporciona contadores por interfaz, direcciones y estado de enlaces en su
[API de red](https://psutil.io/). Puede incluir extensiones nativas instaladas mediante
pip; «Python con librerías» aquí no exige que todas las dependencias sean código Python puro.

Se comprobó localmente que PySNMP 7.1.32 contiene `GetCommandResponder` y
`NextCommandResponder`. La existencia de esas clases no sustituye las pruebas de
interoperabilidad del agente que se harán en fase 2.

### Contrato DNS

Zona local `monitor.test`, sin modificar DNS del sistema ni consultar Internet.
`router.monitor.test` tendrá A `127.0.0.1` y AAAA `::1` para consultas;
el agente SNMP predeterminado escuchará en IPv4. `mail.monitor.test` y
`ftp.monitor.test` tendrán A `127.0.0.1`; `monitor.test` tendrá MX con prioridad 10 a
`mail.monitor.test`. Un nombre inexistente devolverá NXDOMAIN y un tipo ausente en un
nombre existente devolverá NOERROR sin respuestas. Se soportarán UDP y TCP con
delimitación y límites de tamaño. Los fallos deliberados seguirán en las pruebas.

### Contrato SNMP

SNMPv2c de lectura con comunidad `monitorlab`, GET y GETNEXT con orden numérico de OID,
tipos ASN.1 correctos, `noSuchObject` y `endOfMibView`. Se atenderán los siete OID de
`SYSTEM_OIDS` y las columnas de interfaces que necesita el monitor.

El agente representará el equipo anfitrión, identificado explícitamente como laboratorio.
Descripción mediante `platform`; tiempo de actividad del agente mediante reloj monótono;
contacto/nombre/ubicación como metadatos configurados; conteo y métricas de interfaces
mediante psutil. Los índices se mantendrán estables durante la vida del agente. Se tomará
una instantánea coherente por petición y se documentarán las limitaciones de cada SO.
Los octetos y errores procederán del sistema; Counter32 aplicará módulo 2**32. Los datos
no disponibles se omitirán o expresarán con el valor desconocido definido para su OID,
sin inventar mediciones. No se usarán identificadores empresariales ajenos para aparentar
un dispositivo real. La fase 2 definirá el mapeo exacto y probará sus tipos y semántica.

Una consulta al agente seguirá siendo SNMP real aunque cliente y agente estén en el
mismo equipo. Para representar una caída, la demo conservará su relay que descarta
paquetes, sin desconectar interfaces del usuario. Los valores prefijados de las pruebas
no se presentarán como mediciones del laboratorio operativo.

### Contrato SMTP

Recibir comandos SMTP reales y guardar bytes EML y metadatos del sobre con identificador
único en `data/lab/mail/`. Escribir de forma atómica y responder aceptación solo después
de completar la persistencia. Los fallos de escritura producirán error SMTP, no éxito.
Aplicar límite de mensaje y conexiones; no reenviar a destinatarios externos.
La consulta local `lab mail list/show` reemplazará Mailpit sin añadir otro servidor web.
El correo persistirá al detener y reiniciar el laboratorio.

### Contrato FTP

Servidor acotado con credenciales `lab` / `lab-only`, sin acceso anónimo; comandos USER,
PASS, TYPE I, PASV, LIST, SIZE, STOR, RETR y QUIT compatibles con el cliente existente.
Mantener respuestas y delimitación CRLF, canal de datos independiente, tiempos de espera
y límites de conexiones/tamaño. Raíz `data/lab/ftp/`; soportar subdirectorios previamente
creados para `DNM_REPORT_FTP_DIRECTORY`. Rechazar escapes de raíz, incluidos enlaces
simbólicos; ocultar contraseñas en registros. Cerrar escuchas y conexiones pasivas
al terminar o fallar una operación. No declarar completa una carga interrumpida.
El cliente conservará su verificación mediante descarga y SHA-256.

## Arquitectura y ciclo de vida

```mermaid
flowchart LR
    CLI[CLI Python: start y lab] --> SUP[Supervisor del laboratorio]
    SUP --> DNS[DNS Python: UDP y TCP]
    SUP --> SNMP[SNMP Python: UDP]
    SUP --> SMTP[SMTP Python: TCP]
    SUP --> FTP[FTP Python: control y datos TCP]
    SNMP --> HOST[Interfaces y contadores del equipo]
    SMTP --> MAIL[Correos EML locales]
    FTP --> FILES[Reportes recibidos locales]
    CLI --> HTTP[HTTP actual: threaded o select]
    HTTP --> WORK[Clientes y trabajadores actuales]
    WORK --> DNS
    WORK --> SNMP
    WORK --> SMTP
    WORK --> FTP
    WORK --> DB[SQLite y reportes del monitor]
```

Un proceso supervisor poseerá los cuatro servicios. Cada servicio tendrá su propio
adaptador de arranque/cierre y, donde corresponda, hilo y bucle de eventos; el laboratorio
no se ejecutará dentro del bucle HTTP. La concurrencia de HTTP seguirá implementada por
el proyecto, independientemente de cómo atiendan conexiones sus servicios auxiliares.

`lab serve` mantendrá el supervisor en primer plano. `lab start` lo iniciará con el mismo
intérprete Python y esperará disponibilidad real antes de devolver éxito. `lab stop/status`
usarán un canal de control local autenticado con token de instancia y plazo acotado.
El estado en disco identificará proceso, fecha de creación, configuración y token; un
PID aislado no será suficiente para detener un proceso. Los secretos no aparecerán en
la salida pública ni en registros. El detalle del transporte de control se implementará
en fase 3 con la misma interfaz en Windows, Linux y macOS, sin depender de señales POSIX.

Reglas de propiedad y cierre:

- Un bloqueo de instancia impedirá dos supervisores para el mismo directorio de datos.
- Un arranque repetido con configuración coincidente será idempotente; configuración
  distinta requerirá detener la instancia anterior y producirá un diagnóstico explícito.
- Un fallo parcial cerrará todos los servicios abiertos por ese intento, conservando datos.
- La caída inesperada de un servicio pondrá el laboratorio en fallo y cerrará los demás;
  no se anunciará una instancia parcialmente disponible como saludable.
- `start` validará argumentos antes de iniciar servicios y comprobará protocolos antes
  de abrir HTTP. `--no-lab` comprobará los destinos externos sin crear un supervisor.
- Ctrl+C de `start` cerrará HTTP y el laboratorio creado por esa invocación; conservará
  un laboratorio que ya existía. Si falla el arranque de HTTP, aplicará la misma propiedad.
- `lab stop` será repetible y conservará correos, FTP y registros. No habrá borrado
  automático ni importación automática del volumen Docker anterior.
- Límites de cierre impedirán esperas indefinidas; solo se actuará sobre procesos propios
  cuya identidad se haya verificado. Las pruebas comprobarán limpieza de sockets e hilos.

Los registros por servicio quedarán en `data/lab/logs/`, con rotación y consulta mediante
`lab logs [SERVICIO] --tail N --follow`. Los datos de ejecución quedarán en
`data/lab/run/`, con acceso restringido al usuario. Los límites y permisos deberán
funcionar también en Windows. Las carpetas pertenecen a `data/`, ya ignorada por Git.

## Configuración e interfaz previstas

La prioridad será valores predeterminados < archivo seleccionado < variables del proceso,
igual que el monitor. Las rutas relativas se resolverán respecto del archivo de configuración.

Se reutilizarán `DNS_PORT`, `SNMP_PORT`, `SNMP_COMMUNITY`, `SMTP_PORT`, `FTP_PORT`,
`FTP_USER` y `FTP_PASSWORD` para que los clientes y el laboratorio coincidan. Se agregarán
`DNM_LAB_DIRECTORY`, `DNM_LAB_FTP_PASSIVE_START` y `DNM_LAB_FTP_PASSIVE_END`, con
valores `data/lab`, `30000` y `30009`. Los servidores escucharán solo en `127.0.0.1`;
los comandos de laboratorio rechazarán destinos remotos o incompatibles y explicarán
que deben usarse con `start --no-lab`. No se reinterpretarán nombres externos como
direcciones de escucha. La configuración del laboratorio se validará por separado para
no restringir el uso del monitor contra otros equipos.

Se detectarán conflictos de puertos según protocolo: DNS TCP y UDP deben compartir puerto;
SNMP es UDP; SMTP, FTP y datos pasivos son TCP. Las colisiones TCP internas, el puerto
HTTP y el rango pasivo se validarán. Un puerto externo ocupado producirá un error claro
y limpieza parcial, sin elegir silenciosamente otro puerto que los clientes desconozcan.

Interfaz disponible desde fase 3:

```text
python -m venv .venv
python -m pip install -e ".[dev,lab]"    # Usar el Python del entorno activado.
python -m network_monitor --env-file .env lab validate
python -m network_monitor --env-file .env lab serve
python -m network_monitor --env-file .env lab start
python -m network_monitor --env-file .env lab status
python -m network_monitor --env-file .env lab logs smtp --tail 50
python -m network_monitor --env-file .env lab mail list
python -m network_monitor --env-file .env lab mail show ID
python -m network_monitor --env-file .env lab stop
python -m network_monitor --env-file .env start
python -m network_monitor --env-file .env start --no-lab
```

`lab validate` no abrirá sockets ni creará carpetas. Salidas: 0 éxito, 1 fallo operativo
o servicio no disponible, 2 argumentos/configuración inválidos. El diagnóstico conservará
la CLI `doctor`. La ejecución sin subcomando conservará el arranque HTTP actual.
La instalación desde clon limpio incluirá crear `.env` desde `.env.example` mediante
Python, además del envoltorio opcional `setup.sh`. Windows usará el intérprete del venv
correspondiente, sin requerir WSL para la ruta principal.

## Entregables y criterios por fase

| Fase | Entregable | Condición de cierre |
| --- | --- | --- |
| 1 | Este diseño, revisión del PDF e inventario | Requisitos, contratos, dependencias y pruebas futuras definidos; comportamiento actual intacto |
| 2 | Paquete `src/network_monitor/lab/` con adaptadores de servicios, configuración y ejecución en primer plano | Clientes existentes interoperan con los cuatro servicios por TCP/UDP; métricas SNMP reales, EML persistente y FTP íntegro; sin imports de pytest |
| 3 | Supervisor, comandos `lab`/`start`, envoltorios y extra instalable | Inicio y parada repetibles, limpieza ante errores, propiedad de procesos, destinos externos y uso desde otro directorio probados |
| 4 | Integración y evidencia nueva | Flujo completo y diez escenarios en ambas modalidades; reinicio/persistencia, límites y cierre verificados |
| 5 | Eliminación de Docker y documentación final | Instalación desde clon limpio sin Docker ni Bash obligatorio; referencias operativas actualizadas y datos históricos intactos |

Se cerrará cada fase con un commit separado y un informe de validación. Las fases
posteriores comenzarán cuando el usuario las indique.

## Validación requerida durante la implementación

1. DNS: A/AAAA/MX, NXDOMAIN, NODATA, paquetes malformados y TCP; conservar pruebas
   de timeout, SERVFAIL y truncamiento con servicios controlados.
2. SNMP: comunidad, GET/GETNEXT, orden y tipos, límites de datagrama, OID ausente,
   instantáneas concurrentes e interoperabilidad con `SNMPClient.poll`.
3. SMTP: aceptación y lectura del EML, sobre, persistencia al reiniciar, escritura fallida,
   límites y desconexión; diagnóstico sin enviar correo.
4. FTP: credenciales, LIST/SIZE/STOR/RETR binarios, SHA-256, concurrencia, desconexión,
   límites, rutas y enlaces que escapen de la raíz, liberación de canales pasivos.
5. Supervisor: puerto ocupado durante arranque, fallo de un servicio, dos arranques,
   configuración distinta, estado obsoleto, identidad de proceso y stop repetido.
6. Integración: registro → DNS/SNMP → incidente → SQLite → SMTP/reporte → FTP → HTTP,
   incluida recuperación; probar laboratorio real, además de los servicios de pruebas.
7. Aceptación: diez escenarios existentes en `threaded` y `select`. Mantener la distinción
   entre agentes controlados de esos escenarios y métricas reales del laboratorio nuevo.
8. Entrega: instalación en entorno limpio, comandos desde una ruta con espacios y otro
   directorio, Ruff, dependencias, pytest y sintaxis de los envoltorios conservados.

Para la ruta Python se comprobará Linux, macOS y Windows; si no se dispone de un SO,
se registrará como pendiente de validación y no se afirmará soporte probado. Las pruebas
deberán abrir sockets locales; la validación estática no demostrará servicios disponibles.

## Evidencia de la fase 1

Se inspeccionaron Compose, Dockerfiles, configuración de zona/agente, `.env.example`,
CLI, configuración, diagnóstico, scripts, fixtures y referencias de documentación/panel.
Se extrajo y leyó el texto de las siete páginas del PDF. Se consultaron las APIs oficiales
citadas y se verificaron las clases respondedoras en PySNMP instalado.
No se arrancaron servicios, instalaron dependencias ni ejecutaron escenarios nuevos.
El cierre de esta fase acredita el diseño, no la implementación o portabilidad futura.

## Ejecución en primer plano incorporada en fase 2

Desde un entorno virtual activado, instala el extra y prepara `.env` desde la plantilla
si todavía no existe. Conserva un `.env` existente:

```bash
python -m pip install -e ".[lab]"
python -m network_monitor.lab --env-file .env --validate-only
python -m network_monitor.lab --env-file .env
```

El último comando ejecuta los cuatro servicios en primer plano y muestra sus direcciones.
Ctrl+C solicita el cierre de todos ellos. No inicia HTTP. En otra terminal se pueden usar
los comandos existentes `doctor`, `dns`, `snmp`, `ftp`, la demo y el servidor HTTP.
Durante la transición de fase 2 se debía detener el laboratorio anterior para reutilizar sus puertos.
La validación no inicia servicios ni crea datos. Los servicios escuchan en IPv4 local;
el registro AAAA es consultable, pero no implica una escucha IPv6.

Los comandos `lab start/stop/status/logs/mail` y el arranque integrado se agregaron en
fase 3. El extra `lab` se agregó en fase 2 para ejecutar y probar los servicios;
`setup.sh` instala ahora los extras `dev,lab`.
Los adaptadores también permiten puertos efímeros para pruebas aisladas; las variables
de destino de clientes siguen exigiendo puertos explícitos distintos de cero.

Los correos aceptados quedan en `data/lab/mail/ID/message.eml` y su sobre en
`envelope.json`, publicados juntos mediante renombrado de una carpeta temporal. Los
reportes recibidos quedan en `data/lab/ftp/`. Ambos sobreviven al cierre. Los subdirectorios
FTP deben existir previamente; no se implementan comandos de administración de carpetas.

El agente publica los siete OID de sistema y estas columnas de ifTable: índice (1),
nombre (2), tipo «other» sin clasificación portátil (3), MTU (4), velocidad (5), dirección
física cuando está disponible (6), estado administrativo cuando el SO entrega flags (7),
estado operativo (8), octetos recibidos (10), descartes/errores de entrada (13/14), octetos
enviados (16), descartes/errores de salida (19/20). También expone octetos de 64 bits por
GET en ifXTable (columnas 6/10). Los índices son propios del agente y estables durante
su ejecución; no se afirma que coincidan con los índices del sistema operativo.
La velocidad cero significa desconocida; las limitaciones de psutil y del SO se conservan
(por ejemplo, contadores no disponibles que el proveedor devuelve como cero). No se
publican totales de paquetes como si fueran contadores específicos de tráfico unicast.
El tiempo de actividad corresponde al agente, no al arranque del equipo.

## Validación de fase 2

`tests/test_lab.py` verifica los cuatro servicios reales: diagnóstico con los clientes
actuales, DNS UDP/TCP y errores, GET/GETNEXT y comunidad SNMP, métricas reales y mapeo de
contadores, transferencia FTP binaria concurrente con SHA-256, autenticación, rutas y
enlaces simbólicos, cargas excesivas/interrumpidas, EML y sobre persistentes, fallos de
escritura, límites SMTP, cierre de conexiones y limpieza ante fallos parciales.
El test del proceso en primer plano comprueba validación sin efectos y cierre por señal.
Para ejecutarlos instala `.[dev,lab]`; sin las dependencias opcionales el módulo se omite.

Se verificó ejecución local con Python 3.14.6, aiosmtpd 1.4.6, psutil 7.2.2 y PySNMP
7.1.32 en macOS. La ejecución en Python 3.11, Linux y Windows permanece pendiente;
no se afirma que esas combinaciones hayan sido probadas. Esta fase no acredita todavía
el supervisor de fase 3 ni la aceptación integrada del nuevo laboratorio de fase 4.

Resultado: 28 pruebas nuevas aprobadas y 340 pruebas aprobadas en la suite completa.
La suite completa se ejecutó en una copia temporal con los servicios y pruebas de esta
fase y la CLI principal del último commit, preservando una edición concurrente de esa
CLI en el checkout original. También aprobaron Ruff, formato, dependencias y validación
del comando instalado. La instalación editable en este equipo requirió quitar la marca
de archivo oculto de su `.pth`, como ya contempla `scripts/setup.sh` para macOS.

## Operación incorporada en fase 3

Con Python del entorno activado, instala `python -m pip install ".[lab]"` y conserva
un archivo `.env` basado en `.env.example`. La instalación normal no depende de archivos
`.pth` editables. `scripts/setup.sh` es una alternativa Bash que instala `.[dev,lab]`
en modo editable y aplica su corrección existente de archivos ocultos en macOS.

```bash
python -m network_monitor --env-file .env start
python -m network_monitor --env-file .env start --no-lab
python -m network_monitor --env-file .env lab validate
python -m network_monitor --env-file .env lab serve
python -m network_monitor --env-file .env lab start
python -m network_monitor --env-file .env lab status
python -m network_monitor --env-file .env lab logs smtp --tail 50 --follow
python -m network_monitor --env-file .env lab mail list --limit 100
python -m network_monitor --env-file .env lab mail show ID
python -m network_monitor --env-file .env lab stop
```

`start` valida argumentos y configuración antes de iniciar servicios. Comprueba DNS,
SNMP, SMTP y FTP mediante los clientes reales y abre HTTP solamente si responden.
`--wait` controla los reintentos del diagnóstico; el arranque del supervisor tiene un
plazo separado de 30 segundos. Un timeout de protocolo conserva su propio límite.
Al salir o fallar HTTP, se cierra el laboratorio creado por esa invocación. Una instancia
que ya existía se conserva. Si el laboratorio deja de estar disponible mientras HTTP
está activo, un vigilante detiene HTTP y devuelve fallo.

`lab start` inicia un proceso con el mismo intérprete Python, separado de la sesión de
terminal en POSIX y en un grupo nuevo en Windows. Repetirlo con configuración idéntica
reutiliza la instancia. Cambiar puertos, credenciales u otros parámetros del laboratorio
exige detenerla primero. `lab serve` ofrece el mismo supervisor en primer plano.
La entrada `python -m network_monitor.lab` sigue disponible y ahora comparte ese supervisor.

Los clientes administrativos se serializan con `run/operations.lock`; el supervisor posee
`run/instance.lock` durante su vida. Los bloqueos son del sistema operativo y no se borran
para evitar carreras entre inodos. Se usan `flock` en POSIX y `msvcrt.locking` en Windows.
La fecha de creación del proceso acompaña al PID para detectar estados obsoletos.
El control usa un socket TCP local con token aleatorio e ID de instancia, tramas limitadas
y plazos totales. `stop` solicita cierre por ese canal; no envía señales a un PID leído
del archivo. La cancelación de un arranque puede terminar el objeto `Popen` que creó esa
invocación, esperándolo después. Una instancia nueva no puede ser detenida por la limpieza
de un arranque que poseía una anterior.

`run/state.json` contiene endpoint de control, token, identidad y una huella HMAC de
configuración; no contiene contraseñas ni comunidad en texto. Las credenciales de arranque
viajan al proceso hijo por stdin, sin incluirse en argumentos o archivos de configuración
generados. En POSIX, `run/` y `logs/` tienen modo 0700 y el estado se publica con modo 0600.
La ruta Windows está implementada pero sigue pendiente de validación y revisión de ACL.

`lab status` devuelve JSON y código 0 cuando está disponible; si está detenido devuelve
`{"status":"stopped"}` y código 1. `stop` repetido devuelve éxito. `status`, `stop`,
`logs` y `mail` leen solamente la ubicación del laboratorio, de modo que siguen siendo
utilizables después de cambiar destinos remotos o dejar un puerto de cliente inválido.
`lab validate` comprueba la configuración completa sin sockets ni carpetas nuevas.

Los registros `dns.log`, `snmp.log`, `smtp.log`, `ftp.log` y `supervisor.log` rotan con
límite de 1 MiB y tres copias. `lab logs` consulta el final y sigue anexos o un archivo
reemplazado por rotación. Los errores tempranos del proceso se capturan en `bootstrap.log`,
que se rota al siguiente arranque si supera 1 MiB. No se registran contraseñas ni comunidad.
Los correos se consultan aunque el laboratorio esté detenido; los ID de `show` deben ser
los identificadores hexadecimales devueltos por `list`.

Los envoltorios `lab.sh`, `logs.sh` y `start.sh` delegan en la CLI Python y admiten
`--env-file RUTA`. Para laboratorio/registros usan `.env.example` si no hay `.env`.
`check.sh --with-lab-config` valida el laboratorio Python; no invoca Compose.
Se retiraron los helpers Docker de `scripts/lib/common.sh`. La retirada de los archivos
anteriores y la revisión completa de las guías se documentan en fase 5.

## Validación de fase 3

`tests/test_lab_control.py` prueba procesos reales: idempotencia y reinicio, persistencia,
arranques concurrentes, cambio de configuración, autenticación, plazos del control,
identidad obsoleta, cancelación, fallos parciales, CLI desde otra carpeta, correos/registros,
propiedad del laboratorio al cerrar HTTP, fallo de bind HTTP y pérdida del supervisor.
También comprueba recuperación tras terminación abrupta y seguimiento de rotación.
Las pruebas de scripts ahora verifican los comandos Python y conservan un Docker falso
como detector de invocaciones accidentales; no copian ni necesitan Compose.

Se corrigió `dest="ycommand"` a `dest="command"` en la CLI principal al integrar los nuevos
comandos. La validación de esta fase se ejecuta sobre el checkout actual. La validación
en Python 3.11, Linux y Windows continúa pendiente; la evidencia de integración posterior
se presenta en la sección de fase 4.

Resultado de fase 3: 357 pruebas aprobadas en el checkout actual, incluidas 17 pruebas
nuevas de control y supervisión. Ruff, formato, comprobación de dependencias y sintaxis
de los 17 archivos Bash aprobaron. Se construyó e instaló el paquete con `.[lab]` y,
desde una carpeta externa al repositorio sin `PYTHONPATH`, se verificó inicio, estado
disponible y cierre de los cuatro servicios mediante el supervisor instalado.

## Integración y evidencia de fase 4

El [informe de fase 4](../evidence/python-lab-phase4/index.html) reúne los diez escenarios
del PDF en `threaded` y `select` contra dos entornos: fixtures controladas y el supervisor
Python real. Son 40 casos, más cuatro comprobaciones operativas de reinicio/persistencia
y límites/cierre. Tres pruebas adicionales comprueban que el informe no pueda declarar
completa una ejecución con un entorno ausente, un caso duplicado o un teardown pendiente.

Los servicios operativos se ejecutan en procesos temporales con puertos propios y datos
aislados, sin usar `.env` ni la base del usuario. DNS y FTP usan los nombres del laboratorio;
SNMP consulta las interfaces y contadores reales del equipo. Un relay descarta datagramas
para provocar caídas reales de consultas, sin modificar interfaces ni generar resultados
SNMP artificiales. Si el equipo presenta una condición `abnormal`, se conserva en la
evidencia; una respuesta SNMP válida no fuerza el estado `up`.

El flujo comprueba registro HTTP → resolución DNS → SNMP → observación/SQLite → incidente
→ correo y reporte → FTP → descarga HTTP. Los correos se leen de los archivos EML aceptados
por SMTP y se contrastan con sus sobres persistidos. El reporte debe coincidir byte por
byte en cuatro ubicaciones: archivo local, almacenamiento FTP, descarga FTP y respuesta
HTTP; se verifica también SHA-256. Diez escrituras concurrentes de una misma observación
real conservan un resultado, un incidente y sus entregas asociadas.

El reinicio cierra HTTP/SQLite, detiene el supervisor, libera puertos y vuelve a iniciar
los servicios en los mismos destinos. Se comprueban dispositivos, resultados, incidentes,
reportes, notificaciones, correos y archivos, y se vuelve a monitorear el dispositivo
persistido. Los casos de límites comprueban rechazo de archivo FTP y correo excesivos,
rechazo de conexiones SMTP excedentes, conservación del archivo FTP anterior, recuperación
del servicio y cierre de un canal pasivo abierto. Cada caso comprueba al terminar que
DNS/SMTP/FTP ya no acepten TCP y que DNS/SNMP liberen sus puertos UDP.

Esta validación detectó y corrigió el reinicio SMTP después de sesiones aceptadas: en
POSIX el listener usa reutilización de dirección para poder reiniciar tras `TIME_WAIT`,
como los listeners TCP del laboratorio. Se corrigió también el nombre del logger del
supervisor ejecutado mediante `-m`, para que sus eventos lleguen a `supervisor.log`.

El paquete conserva 185 archivos en su manifiesto, incluidos EML, sobres JSON, reportes
y registros, y huellas de 100 archivos de código/configuración. `evidence/.gitattributes`
preserva los bytes exactos al versionar, incluidos los CRLF de SMTP; el `.gitignore` del
paquete permite incluir sus registros. El paquete histórico `objective-12` conserva sus
hashes originales. Las huellas del paquete nuevo identifican el código probado antes
del commit de esta fase, con el commit de base y `working_tree_dirty` registrados.

Para reproducir, instala `.[dev,lab]` y elige un directorio nuevo:

```bash
python -m pytest -q tests/acceptance --evidence-dir data/evidence/otra-entrega
# En Bash también está disponible:
scripts/scenarios.sh --output data/evidence/otra-entrega-bash
```

La aceptación registró 47 pruebas aprobadas: 44 casos de integración y tres del generador.
El informe exige 40/40 escenarios y 4/4 comprobaciones con setup, ejecución y teardown
aprobados. Ejecutar solamente una parte devuelve código no cero aunque pytest no haya
encontrado fallos en los casos seleccionados; la evidencia queda `incomplete_or_failed`.

Las comparaciones contienen tres repeticiones para uno y diez clientes, con veinte
solicitudes por conexión. Se separan por entorno, porque los servicios supervisados están
en otro proceso y los controlados comparten el proceso de medición con HTTP/clientes.
Estas mediciones locales no permiten extrapolar capacidad productiva ni comparar varios
equipos físicos. La plataforma y dependencias exactas están en `evidence.json`;
Python 3.11, Linux y Windows siguen pendientes de validación específica.

Resultado de cierre: 384 pruebas aprobadas en la suite completa, además de Ruff, formato,
dependencias, enlaces locales y sintaxis de los 17 archivos Bash. Se actualizó el paquete
instalado y se verificaron recepción SMTP, reinicio inmediato en los mismos puertos,
persistencia del correo y registros del supervisor desde una carpeta externa sin
`PYTHONPATH`. La retirada de la infraestructura y la comprobación de entrega se documentan
en la fase 5.

## Cierre de entrega: fase 5

Se retiraron `compose.yaml`, `.dockerignore`, los dos Dockerfiles y las configuraciones
de dnsmasq/Net-SNMP. La carpeta `infra/` ya no forma parte del repositorio. Se actualizaron
README, instalación, arquitectura, implementación, protocolos, resumen y referencia de
scripts para describir los servicios Python, el correo EML y la CLI. Los envoltorios Bash
permanecen opcionales; el detector de invocaciones Docker de las pruebas es un ejecutable
simulado y no utiliza el motor ni su CLI reales.

El [informe de validación](phase5-validation.json) registra 34 comprobaciones realizadas
desde un clon Git limpio de un snapshot temporal de los cambios finales. Se creó un
entorno virtual nuevo y se instaló `.[dev,lab]` normalmente, con el sitio de usuario
deshabilitado. La aplicación importada procede del paquete del nuevo venv. El informe
y este resumen se añadieron después de probar el código; las huellas de sus 100 archivos
de código/configuración identifican exactamente la versión validada.

La ejecución nativa se realizó desde una carpeta externa, con el clon y el intérprete
en una ruta larga con espacios. `PYTHONPATH` estaba ausente y el `PATH` contenía solo el
directorio del venv, sin ejecutables Bash ni Docker. Pasaron validación de configuración,
inicio y reutilización del laboratorio, diagnóstico de servicios, registro/monitoreo HTTP
en `threaded` y `select`, consulta de mensajes y registros, parada y reinicio.

La demo instalada confirmó `up → down → up` en ambos modos: ocho correos y cuatro reportes
verificados por FTP/HTTP en total. Doce archivos de correo/FTP conservaron su contenido
tras reiniciar. Los 14 archivos del manifiesto histórico y los 185 de fase 4 conservaron
sus hashes después del clon. Se confirmó que `scripts/lib/common.sh` está versionado.

El clon limpio pasó las 384 pruebas, Ruff, formato y `pip check`; su árbol Git quedó limpio
al terminar, con el entorno y los datos de ejecución ignorados. La suite completa usa Bash
para probar los envoltorios opcionales; esa comprobación se hizo separada de la ejecución
nativa de la aplicación. La preparación de esos tests se corrigió para lanzar un intérprete
en rutas largas o con espacios, sin depender de un shebang con la ruta completa de Python.

Se validó macOS con Python 3.14.6, dnspython 2.9.2, PySNMP 7.1.35, aiosmtpd 1.4.6,
psutil 7.2.2, pytest 9.2.0 y Ruff 0.17.6. Python 3.11, Linux y Windows siguen pendientes
de ejecución específica. Las dependencias conservan los rangos declarados; el informe
registra las versiones efectivamente resueltas para esta entrega.

## Archivos y directorios relacionados

Este mapa conecta el documento con la implementación. Los directorios de ejecución
como `data/` se explican en el [mapa de exposición](expo.md#20-mapa-de-directorios-y-archivos-qué-va-en-cada-lugar-y-por-qué).

| Archivo o directorio | Relación y funcionamiento |
| --- | --- |
| [src/network_monitor/lab/config.py](../src/network_monitor/lab/config.py) | Distingue configuración de servicios locales y destinos de los clientes. |
| [src/network_monitor/lab/base.py](../src/network_monitor/lab/base.py) | Proporciona utilidades compartidas de concurrencia y ciclo de vida. |
| [src/network_monitor/lab/runtime.py](../src/network_monitor/lab/runtime.py) | Compone y revierte el arranque de DNS, SNMP, SMTP y FTP. |
| [src/network_monitor/lab/control.py](../src/network_monitor/lab/control.py) | Coordina procesos mediante bloqueos, identidad y canal de control. |
| [src/network_monitor/lab/supervisor.py](../src/network_monitor/lab/supervisor.py) | Ejecuta el laboratorio como proceso independiente y conserva su estado. |
| [src/network_monitor/lab/dns.py](../src/network_monitor/lab/dns.py) | Implementa respuestas DNS del laboratorio por UDP/TCP. |
| [src/network_monitor/lab/snmp.py](../src/network_monitor/lab/snmp.py) | Expone métricas reales del anfitrión en un agente SNMP de lectura. |
| [src/network_monitor/lab/smtp.py](../src/network_monitor/lab/smtp.py) | Persiste correos locales y sobres SMTP recibidos. |
| [src/network_monitor/lab/ftp.py](../src/network_monitor/lab/ftp.py) | Implementa el servidor FTP con sockets, rutas limitadas y puertos pasivos. |
| [tests/test_lab.py](../tests/test_lab.py) | Verifica interoperabilidad de los cuatro servicios. |
| [tests/test_lab_control.py](../tests/test_lab_control.py) | Verifica supervisor, propiedad, parada, reinicio y arranque integrado. |
| [tests/acceptance/test_python_lab.py](../tests/acceptance/test_python_lab.py) | Ejecuta aceptación contra el supervisor operativo. |
| [docs/phase5-validation.json](phase5-validation.json) | Registra la validación histórica de entrega, no la ejecución actual con los cambios posteriores. |

**Cómo explicarlo:** sigue el recorrido desde la entrada hasta el resultado: identifica
qué archivo recibe la petición, cuál ejecuta la operación, dónde se persiste y qué
prueba comprueba su comportamiento. La documentación no se ejecuta: describe esos componentes.
