# Migración del laboratorio a Python

[Inicio](../README.md) · [Arquitectura actual](architecture.md) · [Requisitos](requirements.md)

## Estado y alcance

Fase 1: diseño e inventario completados. Fase 2: servicios Python y ejecución en primer
plano implementados. Las fases 3 a 5 están pendientes. La interfaz administrativa objetivo
de este documento corresponde a fase 3; el acceso disponible en fase 2 se explica al final.
El arranque principal y los scripts existentes siguen utilizando el laboratorio Docker.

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

## Inventario de impacto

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

Interfaz objetivo, todavía no disponible:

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

## Ejecución disponible en fase 2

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
Se debe detener el laboratorio Docker antes de ejecutar el nuevo con los mismos puertos.
La validación no inicia servicios ni crea datos. Los servicios escuchan en IPv4 local;
el registro AAAA es consultable, pero no implica una escucha IPv6.

Los comandos `lab start/stop/status/logs/mail` y el arranque integrado siguen pendientes
de fase 3. El extra `lab` se agregó en fase 2 porque los servicios lo necesitan para
ejecutarse y probarse; la adaptación de `setup.sh` sigue pendiente de fase 3.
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
