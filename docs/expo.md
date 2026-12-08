# Guía de exposición: Distributed Network Monitor

[Inicio](../README.md) · [Arquitectura](architecture.md) · [Protocolos](protocols.md)

Para ejecutar las pruebas durante la presentación, consulta los
[escenarios de exposición](escenarios-exposicion.md): preparación, once pasos numerados,
informes por escenario y envío Gmail opcional.

## Cómo estudiar esta guía

Las secciones 1–8 preparan el recorrido HTTP, código y semáforo. Las secciones 9–18
amplían la preparación a los otros protocolos, almacenamiento, interfaz, laboratorio,
recuperación y pruebas. Las secciones 19–21 relacionan documentos, directorios y archivos.
Cada documento técnico también contiene un apartado **Archivos y directorios relacionados**.
Los extractos de métodos omiten partes del código; no son programas independientes.

| Tema | Secciones de estudio |
| --- | --- |
| Base de la exposición | [Conexión de equipos](#2-conectar-otros-equipos-al-sistema), [arquitectura](#3-arquitectura-que-se-explicará), [HTTP](#4-intercambio-de-mensajes-de-http), [código](#5-análisis-de-un-fragmento-de-código) y [semáforo](#6-primitiva-de-sincronización-semáforo-acotado) |
| Otros protocolos | [DNS](#9-dns-resolver-nombres-antes-de-consultar-dispositivos), [SNMP](#10-snmp-consultar-estado-e-interfaces), [SMTP](#11-smtp-notificaciones-y-conexión-con-gmail) y [FTP](#12-ftp-publicar-reportes-y-comprobar-integridad) |
| Lógica y datos | [SQLite](#13-sqlite-datos-incidentes-y-transacciones), [coordinación y recuperación](#14-coordinación-colas-event-y-recuperación) y [reportes](#15-reportes-documento-inmutable-y-publicación) |
| Operación y validación | [Panel y API](#16-panel-web-y-api-qué-ejecuta-cada-lado), [arranque y laboratorio](#17-configuración-arranque-y-laboratorio-python) y [pruebas](#18-pruebas-evidencias-y-límites-que-debes-conocer) |
| Ubicar archivos | [Mapa de documentos](#19-qué-documento-leer-para-cada-parte-del-proyecto), [directorios y archivos](#20-mapa-de-directorios-y-archivos-qué-va-en-cada-lugar-y-por-qué) y [rutas rápidas ante preguntas](#21-rutas-rápidas-para-responder-preguntas-durante-la-exposición) |

## 1. Presentación del proyecto

Distributed Network Monitor permite registrar dispositivos de red, consultar su estado
mediante SNMP, guardar resultados e incidentes en SQLite, enviar notificaciones por
correo y publicar reportes mediante FTP. El usuario administra estas funciones desde
un panel web que se comunica con el servidor por HTTP.

**Guion sugerido:**

> Nuestro proyecto integra cinco protocolos de aplicación: HTTP, DNS, SNMP, SMTP y
> FTP. El usuario solicita el monitoreo desde un navegador. El sistema consulta al
> dispositivo, registra el resultado y, si detecta un incidente, prepara una
> notificación y un reporte. El monitoreo se realiza a petición; registrar un
> dispositivo no inicia consultas periódicas.

## 2. Conectar otros equipos al sistema

### Acceso al panel web

La configuración actual escucha en `127.0.0.1:8080`. Esa dirección solo permite
acceder desde el equipo que ejecuta el servidor. Para acceder desde otros equipos
de una red local:

1. Conectar la computadora del servidor y los clientes a la misma red Wi-Fi o Ethernet.
2. En `.env`, establecer:

   ```ini
   DNM_HOST=0.0.0.0
   DNM_PORT=8080
   ```

3. Detener la instancia anterior y arrancar otra con la configuración actualizada:

   ```bash
   .venv/bin/python -m network_monitor --env-file .env start
   ```

   Si se inició en una terminal, `Ctrl+C` solicita el cierre. No deben iniciarse dos
   servidores en el mismo puerto y dirección. La configuración solo se carga al iniciar.

4. Consultar la IP local del servidor. En macOS: **Configuración del Sistema → Red →
   conexión activa → Detalles → TCP/IP**.
5. Abrir desde otro equipo una dirección como:

   ```text
   http://192.168.1.50:8080
   ```

   La IP es un ejemplo: debe sustituirse por la IP real del servidor.

`0.0.0.0` es la dirección de escucha en todas las interfaces IPv4. Los clientes
utilizan la IP concreta del servidor, no `0.0.0.0`. Si un cliente usa `127.0.0.1`,
intentará conectarse a sí mismo.

Si no hay conexión, comprobar el firewall, la IP y el puerto. Algunas redes de invitados
impiden que sus clientes se comuniquen entre sí. Para comprobar HTTP puede abrirse
`http://IP_DEL_SERVIDOR:8080/health`.

El panel no tiene autenticación ni HTTPS. La exposición debe hacerse en una red de
confianza, sin publicar directamente el puerto en Internet. Los clientes acceden
mediante HTTP; no necesitan abrir ni compartir el archivo SQLite.

### Alternativa con servicios locales para la exposición

Para demostrar el sistema sin depender del correo externo, se puede preparar una
configuración separada, conservando `.env` con Gmail:

```bash
cp .env.example .env.exposicion
```

Cambiar `DNM_HOST=0.0.0.0` dentro de `.env.exposicion` y arrancar, tras detener la
instancia anterior:

```bash
.venv/bin/python -m network_monitor --env-file .env.exposicion start
```

Esta alternativa recibe correos en el buzón del laboratorio; no los envía a Gmail.
Con los valores de ejemplo usa los mismos directorios de datos del proyecto: el
archivo de configuración separado no crea una base aislada. Con `.env`, en cambio,
se utiliza el SMTP configurado para Gmail.

### Registrar un equipo para monitorearlo

Abrir el panel y ser monitoreado son funciones diferentes. Un equipo puede navegar
por el panel sin tener SNMP. Para obtener sus métricas necesita:

1. Tener un agente SNMPv2c instalado o habilitado.
2. Permitir consultas desde la computadora del monitor hacia su puerto UDP SNMP,
   habitualmente `161`.
3. Usar una comunidad que coincida con `SNMP_COMMUNITY` en la configuración del monitor.
   Actualmente la comunidad es global para las consultas, no configurable por dispositivo.
4. Registrarse desde el panel con nombre, IP y puerto SNMP.
5. Solicitar el monitoreo y consultar el resultado.

Para la exposición conviene registrar la IP directamente. Si se usa un nombre, el
DNS configurado debe resolverlo; el sistema no recurre automáticamente al DNS del
sistema operativo para resolver dispositivos.

El agente incluido en el laboratorio escucha localmente en `127.0.0.1:1161` y
permite demostrar métricas del anfitrión. Para monitorear otra computadora se necesita
un agente accesible en esa computadora. `router.monitor.test` representa el agente
local del laboratorio, no descubre automáticamente routers de la red.

## 3. Arquitectura que se explicará

El sistema utiliza una arquitectura cliente-servidor con trabajadores en segundo
plano y almacenamiento persistente.

```mermaid
flowchart LR
    A[Navegadores] -->|HTTP| B[Servidor y API]
    B --> C[Cola de monitoreo]
    C --> D[Trabajadores de monitoreo]
    D -->|DNS y SNMP| E[Dispositivos]
    D --> F[(SQLite)]
    B --> F
    F --> G[Trabajador de notificaciones]
    G -->|SMTP| H[Servidor de correo]
    F --> I[Trabajador de reportes]
    I -->|FTP| J[Servidor de archivos]
```

| Componente | Responsabilidad |
| --- | --- |
| Panel web | Permitir registrar dispositivos, solicitar monitoreo y consultar resultados |
| Servidor HTTP y API | Recibir solicitudes, validar datos y construir respuestas |
| Coordinador y trabajadores | Admitir tareas con capacidad limitada y ejecutar consultas |
| DNS | Resolver nombres de dispositivos cuando se necesitan |
| SNMP | Consultar identidad, interfaces y contadores del agente |
| SQLite | Persistir dispositivos, tareas, resultados, incidentes, notificaciones y reportes |
| Trabajador SMTP | Procesar la cola de notificaciones y entregar mensajes al servidor SMTP |
| Trabajador de reportes | Generar reportes JSON y publicarlos por FTP con verificación SHA-256 |

### Recorrido de una solicitud de monitoreo

1. El navegador envía `POST /monitoring/jobs` con el identificador del dispositivo.
2. El servidor admite una tarea y responde `202 Accepted` con su identificador.
3. Un trabajador resuelve el nombre, si corresponde, y consulta al agente SNMP.
4. SQLite guarda el resultado y actualiza la disponibilidad cuando corresponde.
5. Si existe una transición de incidente, se encolan una notificación y un reporte.
6. Los trabajadores de entrega procesan sus colas independientemente.
7. El navegador consulta el estado de la tarea y los resultados mediante HTTP.

El registro del resultado, el estado, el incidente y la creación de los trabajos
asociados se hacen en una transacción. Un error evita que se confirme solo una parte
de esa actualización. La entrega externa del correo y del archivo ocurre después,
fuera de la transacción de almacenamiento.

**Guion sugerido:**

> La atención HTTP delega las operaciones de red a trabajadores. Por eso el navegador
> recibe una confirmación de que su tarea fue aceptada y puede consultar después el
> resultado. Mientras un trabajador espera la respuesta SNMP, el servidor puede
> seguir atendiendo otras conexiones.

### Modalidades de concurrencia HTTP

| Modalidad | Funcionamiento |
| --- | --- |
| `threaded` | Crea un hilo por conexión admitida; utiliza sockets bloqueantes y un semáforo para limitar clientes |
| `select` | Un bucle consulta qué sockets pueden leer o escribir; usa sockets no bloqueantes y buffers por conexión |

Ambas comparten la API, el almacenamiento y los trabajadores de monitoreo y entregas.
`select` evita un hilo HTTP por conexión, pero no elimina los demás hilos del sistema.
La configuración actual usa `threaded`.

Referencias: [servidor HTTP](../src/network_monitor/web/server.py),
[coordinador](../src/network_monitor/monitoring/coordinator.py) y
[registro transaccional](../src/network_monitor/storage/monitoring.py).

## 4. Intercambio de mensajes de HTTP

HTTP es el protocolo de aplicación entre el navegador y el servidor. En este proyecto
viaja sobre TCP. Antes de intercambiar HTTP, TCP establece la conexión mediante
`SYN`, `SYN-ACK` y `ACK`.

### Ejemplo: consultar la salud del servidor

El cliente envía:

```http
GET /health HTTP/1.1
Host: 192.168.1.50:8080
Connection: close

```

Respuesta simplificada del servidor, omitiendo algunos encabezados:

```http
HTTP/1.1 200 OK
Content-Type: application/json
Connection: close

{"status":"ok","stage":"platform","mode":"threaded"}
```

| Elemento | Explicación |
| --- | --- |
| `GET` | Método para solicitar información |
| `/health` | Ruta del recurso consultado |
| `HTTP/1.1` | Versión del protocolo |
| `Host` | Destino lógico de la solicitud |
| Línea vacía | Separa los encabezados del cuerpo |
| `200 OK` | Indica que la solicitud fue atendida correctamente |
| `Content-Type` | Indica que el cuerpo contiene JSON |
| Cuerpo JSON | Comunica el estado del servidor y la modalidad HTTP |
| `Connection: close` | Solicita cerrar la conexión después de responder |

`/health` comprueba el servidor HTTP; no sustituye el diagnóstico de todos los
servicios. Para comprobar DNS, SNMP, FTP, SMTP y HTTP se utiliza `doctor --with-http`.

```mermaid
sequenceDiagram
    participant C as Navegador
    participant S as Servidor HTTP
    C->>S: Establecer conexión TCP
    C->>S: GET /health HTTP/1.1
    S->>S: Interpretar solicitud y consultar la ruta
    S-->>C: HTTP/1.1 200 OK y cuerpo JSON
    S-->>C: Cierre de conexión solicitado
```

Para demostrarlo desde otra computadora:

```bash
curl -i http://192.168.1.50:8080/health
```

### Diferencia entre aceptación y finalización

En `POST /monitoring/jobs`, `202 Accepted` significa que la tarea fue admitida, no
que el dispositivo ya respondió. El cliente obtiene un identificador y consulta
`GET /monitoring/jobs/ID` hasta conocer su estado final.

Una tarea `completed` puede tener resultado `down`: el sistema terminó de registrar
que el agente no respondió. El estado de ejecución de la tarea y la disponibilidad
del dispositivo son conceptos diferentes.

**Guion sugerido:**

> HTTP sigue un intercambio de solicitud y respuesta. El cliente indica qué recurso
> necesita y el servidor devuelve un código, encabezados y un cuerpo. En nuestro
> monitoreo usamos 202 para separar la aceptación de una tarea de su ejecución.

## 5. Análisis de un fragmento de código

Archivo: [src/network_monitor/web/server.py](../src/network_monitor/web/server.py).
Método: `Server._serve_threaded`.

El siguiente fragmento es parte de la admisión de una conexión, después de `accept()`:

```python
if not self._slots.acquire(blocking=False):
    client.close()
    continue

with self._clients_lock:
    self._clients.add(client)

worker = threading.Thread(target=self._handle_client, args=(client,))
```

1. **Reservar capacidad.** `acquire(blocking=False)` intenta consumir un permiso del
   semáforo sin esperar. Devuelve `False` cuando todos están ocupados.
2. **Rechazar el exceso.** Si no hay cupo, `client.close()` cierra la conexión y
   `continue` vuelve al bucle de aceptación. Este rechazo no construye una respuesta HTTP.
3. **Registrar el cliente.** El bloque `with self._clients_lock` protege la
   modificación del conjunto compartido de conexiones.
4. **Preparar el hilo.** `Thread` configura `_handle_client` como función de atención y
   le pasa el socket. La instrucción posterior `worker.start()` inicia su ejecución.

Si el hilo no puede iniciarse, el código también elimina el cliente, cierra su socket
y devuelve el permiso adquirido.

### Atención del cliente

En `_handle_client`, el servidor ejecuta este recorrido:

```python
data = client.recv(4096)
if not data:
    break
state.incoming += data
self._dispatch(state)
if state.outgoing:
    client.sendall(state.outgoing)
    state.outgoing = b""
```

- `recv(4096)` recibe hasta 4096 bytes; puede recibir menos.
- Una recepción vacía indica que el otro extremo cerró su envío.
- `incoming` acumula los bytes recibidos para interpretar solicitudes completas.
- `_dispatch` analiza la solicitud y prepara la respuesta cuando tiene información suficiente.
- `sendall` intenta transmitir todos los bytes de salida o produce una excepción.

TCP proporciona un flujo de bytes: una llamada a `recv` no equivale necesariamente a
una solicitud HTTP. Una solicitud puede llegar fragmentada y una recepción puede
contener varias solicitudes. El analizador debe respetar la delimitación HTTP.

**Guion sugerido:**

> Primero verificamos si podemos atender una conexión más. Si hay capacidad,
> registramos el socket y creamos su hilo de atención. El hilo recibe bytes, los
> acumula, interpreta HTTP y envía la respuesta. Al terminar devuelve los recursos.

## 6. Primitiva de sincronización: semáforo acotado

La primitiva elegida es `threading.BoundedSemaphore`, creada en el constructor de
`Server`:

```python
self._slots = threading.BoundedSemaphore(settings.max_clients)
```

Con `DNM_MAX_CLIENTS=64`, comienza con 64 permisos. Cada conexión admitida consume uno;
cuando termina su atención, el permiso se devuelve.

```text
64 permisos disponibles
        ↓ se admite una conexión: acquire()
63 permisos disponibles
        ↓ termina la conexión: release()
64 permisos disponibles
```

### ¿Qué sucede al llegar al límite?

Si las 64 conexiones admitidas siguen abiertas, la siguiente no obtiene permiso y
se cierra. Como la adquisición no es bloqueante, el servidor no queda esperando
un cupo dentro de esa operación.

Se cuentan conexiones simultáneas, incluidas las inactivas, no personas ni solicitudes
por segundo. Una conexión HTTP persistente puede transportar varias solicitudes y
mantiene su cupo hasta cerrarse.

### Liberación garantizada por la estructura del código

Al final de `_handle_client` aparece:

```python
finally:
    with self._clients_lock:
        self._clients.discard(client)
    client.close()
    self._slots.release()
```

El bloque `finally` realiza la limpieza tanto en la salida normal como cuando ocurre
una excepción durante la atención. Si no se devolvieran los permisos, el servidor
podría agotar su capacidad aunque los clientes ya se hubieran desconectado.

`BoundedSemaphore` detecta una liberación que exceda el valor inicial, lanzando
`ValueError`. Esto ayuda a descubrir errores de contabilidad de recursos.

### Diferencia frente al Lock

| Primitiva | Recurso protegido | Propósito |
| --- | --- | --- |
| `BoundedSemaphore(64)` | Capacidad de atención HTTP | Permitir hasta 64 conexiones admitidas simultáneamente |
| `Lock()` | Conjunto compartido `_clients` | Permitir que un solo hilo a la vez modifique o recorra ese conjunto bajo el bloqueo |

El semáforo limita concurrencia; el Lock proporciona exclusión mutua para una sección
crítica. Estos bloqueos coordinan hilos de una instancia. La coordinación entre
procesos sobre SQLite se apoya en sus transacciones y restricciones.

**Guion sugerido:**

> El semáforo representa una cantidad limitada de permisos. Cada conexión debe
> adquirir uno y devolverlo al terminar. Así evitamos crear hilos sin límite. Además
> usamos un Lock para proteger el registro compartido de clientes: una sola operación
> protegida puede acceder a ese conjunto a la vez.

## 7. Demostración sugerida

1. Mostrar la configuración de escucha y explicar `127.0.0.1`, `0.0.0.0` e IP local.
2. Abrir el panel desde otra computadora de la red.
3. Ejecutar `curl -i http://IP_DEL_SERVIDOR:8080/health` y explicar la respuesta HTTP.
4. Registrar `lab-router`, host `router.monitor.test`, puerto SNMP `1161`, usando
   otro nombre si ya existe ese registro.
5. Solicitar monitoreo y mostrar la tarea y el resultado.
6. Abrir `_serve_threaded` y explicar adquisición del semáforo, Lock e inicio del hilo.
7. Abrir `_handle_client` y mostrar recepción, respuesta y liberación en `finally`.

Para demostrar caída, recuperación, notificaciones y reportes con los servicios
configurados disponibles:

```bash
.venv/bin/python -m network_monitor --env-file .env demo \
  --output data/demo/exposicion-01 --mode threaded
```

El directorio de salida debe ser nuevo en cada ejecución. La demo usa su propio
servidor HTTP en un puerto libre, base de datos y reportes. Provoca pérdida de paquetes
en un relay SNMP local, sin apagar la computadora ni el agente real.

Con la configuración Gmail de `.env`, esta demo envía cuatro correos reales al
destinatario configurado: caída, recuperación y dos avisos de reportes. Usa
`--env-file .env.exposicion` si deseas que esos mensajes queden solo en el laboratorio.
Una respuesta SMTP exitosa acredita aceptación del servidor, no la ubicación final
en Recibidos.

## 8. Preguntas que podrían hacerte

**¿El sistema descubre automáticamente los dispositivos?**

No. Se registran explícitamente y se solicita su monitoreo.

**¿El monitoreo es periódico?**

No. Se ejecuta a petición. No hay un programador de sondeos periódicos.

**¿Un timeout SNMP prueba que el equipo está apagado?**

No. También puede deberse a una comunidad incorrecta, un firewall o pérdida de paquetes.
El sistema informa que el agente no respondió.

**¿Por qué SQLite si hay varios clientes?**

Los navegadores acceden al servidor HTTP. El servidor centraliza el almacenamiento;
las transacciones y los bloqueos coordinan el acceso a la base de datos.

**¿Cómo se conectan los resultados con las alertas?**

Una transición de incidente registra la observación y encola trabajos de notificación
y reporte en la misma transacción. Después los trabajadores intentan su entrega.
Mantener la misma condición de fallo no genera ilimitadamente el mismo incidente.

**¿El semáforo demuestra que el sistema soporta exactamente 64 usuarios?**

No. Limita conexiones admitidas en el modo con hilos. Un usuario puede abrir varias
conexiones y el rendimiento depende también del equipo y de las operaciones solicitadas.

**¿Los correos se entregan exactamente una vez?**

No se garantiza entrega exactamente una vez. El sistema mantiene un Message-ID estable
y controla los reintentos, pero un fallo después de la aceptación SMTP y antes de
registrarla puede producir un duplicado.

## 9. DNS: resolver nombres antes de consultar dispositivos

**Qué problema resuelve:** transforma un nombre como `router.monitor.test` en una IP.
El registro mantiene el nombre original, aunque el cliente SNMP necesita una dirección
para enviar sus paquetes. Si se registra una IP literal, no hace falta resolverla.

Intercambio conceptual del laboratorio:

```text
Monitor → DNS 127.0.0.1:1053: consulta A router.monitor.test.
DNS → Monitor: NOERROR, A 127.0.0.1, TTL 60
Monitor → Agente 127.0.0.1:1161: consulta SNMP
```

Los mensajes DNS son binarios; estas líneas describen su significado. Habitualmente
la consulta usa UDP. Una respuesta truncada puede requerir TCP; el servidor del
laboratorio admite ambos transportes. `A` consulta IPv4, `AAAA` IPv6 y `MX` el servidor
de correo de un dominio. Consultar MX no cambia automáticamente `SMTP_HOST`.

Extracto de `DNSClient.query`, en [protocols/dns.py](../src/network_monitor/protocols/dns.py):

```python
resolver = dns.resolver.Resolver(configure=False)
resolver.nameservers = [self.settings.host]
resolver.port = self.settings.port
resolver.timeout = self.settings.timeout
resolver.lifetime = self.settings.timeout
```

`configure=False` evita cargar el DNS del sistema operativo. Se selecciona explícitamente
el servidor y se limita la espera. Se crea un resolver por consulta para no compartir
estado mutable entre trabajadores.

| Archivo | Cómo participa |
| --- | --- |
| [protocols/dns.py](../src/network_monitor/protocols/dns.py) | Ejecuta consultas con dnspython, devuelve valores y metadatos y clasifica errores |
| [monitoring/service.py](../src/network_monitor/monitoring/service.py) | Resuelve el host antes de solicitar el sondeo SNMP |
| [monitoring/resolution.py](../src/network_monitor/monitoring/resolution.py) | Ofrece resolución de dispositivos registrados conservando su identidad |
| [web/dns_jobs.py](../src/network_monitor/web/dns_jobs.py) | Ejecuta consultas solicitadas por el panel sin bloquearlas esperando la red |
| [lab/dns.py](../src/network_monitor/lab/dns.py) | Responde las consultas del laboratorio por UDP y TCP |
| [tests/test_dns.py](../tests/test_dns.py) | Comprueba registros, errores y recuperación de respuestas truncadas |

**Para decir:** “El DNS desacopla el nombre del dispositivo de su dirección. Una falla
DNS se registra como error de consulta; no demuestra que el equipo esté apagado.”

**Pregunta probable:** ¿NXDOMAIN y una respuesta sin registros son iguales? No.
NXDOMAIN indica que el nombre no existe; NODATA indica que existe pero no hay registros
del tipo solicitado. Un timeout significa que no se obtuvo respuesta a tiempo.

## 10. SNMP: consultar estado e interfaces

**Qué problema resuelve:** obtiene variables administrables de un agente. El monitor
es el administrador o manager; el dispositivo expone un agente. Los OID identifican
variables dentro de la estructura de administración.

Intercambio conceptual, con mensajes binarios SNMPv2c sobre UDP:

```text
Monitor → Agente: GET sysDescr.0 y otros OID del sistema
Agente → Monitor: RESPONSE con OID, tipos y valores
Monitor → Agente: GETNEXT desde la raíz ifEntry
Agente → Monitor: RESPONSE con el siguiente OID y su valor
Monitor → Agente: siguientes GETNEXT hasta salir de la raíz o terminar la vista
```

`GET` solicita OID concretos; `GETNEXT` avanza por orden lexicográfico para recorrer
una tabla sin asumir índices consecutivos. El cliente valida que el recorrido avance
y limita variables y tiempo total. No utiliza SNMP traps para iniciar estos sondeos.

Extracto de [protocols/snmp.py](../src/network_monitor/protocols/snmp.py):

```python
auth = CommunityData(self.settings.community, mpModel=1)
```

En la API de PySNMP, `mpModel=1` selecciona SNMPv2c. La comunidad debe coincidir con la
del agente; no proporciona cifrado. `get_cmd` y `next_cmd` implementan los intercambios.
Cada operación utiliza un motor SNMP propio que se cierra en `finally`.

La política de anomalías está en
[monitoring/service.py](../src/network_monitor/monitoring/service.py):

```python
if admin and operational and admin.value == 1 and operational.value in {2, 6, 7}:
```

La condición detecta una interfaz habilitada administrativamente cuyo estado operativo
es `down`, `notPresent` o `lowerLayerDown`. Los objetos `admin` y `operational` contienen
valores tipados del agente; su atributo `value` contiene el dato que se compara.

| Archivo | Cómo participa |
| --- | --- |
| [protocols/snmp.py](../src/network_monitor/protocols/snmp.py) | Consulta sistema e interfaces, interpreta tipos y detecta respuestas inválidas |
| [monitoring/service.py](../src/network_monitor/monitoring/service.py) | Convierte respuestas o errores en observaciones `up`, `abnormal`, `down` o `error` |
| [monitoring/coordinator.py](../src/network_monitor/monitoring/coordinator.py) | Distribuye consultas entre trabajadores y registra los resultados |
| [lab/snmp.py](../src/network_monitor/lab/snmp.py) | Expone métricas reales del anfitrión mediante PySNMP y psutil |
| [snmp_command.py](../src/network_monitor/snmp_command.py) | Permite consultas desde la consola, con guardado opcional |
| [tests/test_snmp.py](../tests/test_snmp.py) | Comprueba valores tipados, recorridos, límites y fallos de protocolo |

**Para decir:** “El agente entrega contadores y estados; nuestro código interpreta
esa información y decide si existe una anomalía. Los contadores de tráfico son
acumulados: una sola muestra no representa una velocidad por segundo.”

**Pregunta probable:** ¿Por qué una comunidad incorrecta puede producir `down`?
Porque el agente puede descartar la solicitud sin responder. El monitor detecta un
timeout, que por sí mismo no distingue credenciales erróneas de pérdida de conectividad.

## 11. SMTP: notificaciones y conexión con Gmail

**Qué problema resuelve:** entregar una notificación cuando se registra un incidente
o se genera un reporte. Se notifican caída, recuperación, anomalía, error de monitoreo
y reporte generado.

Secuencia conceptual de SMTP externo con STARTTLS; se omiten las respuestas intermedias
de AUTH y no se muestran credenciales:

```text
Servidor → Cliente: 220 saludo
Cliente → Servidor: EHLO monitor.test
Servidor → Cliente: 250 capacidades, incluyendo STARTTLS
Cliente → Servidor: STARTTLS
Servidor → Cliente: 220 preparado para TLS
Ambos: negociación TLS y validación del certificado por el cliente
Cliente → Servidor: EHLO monitor.test dentro del canal cifrado
Cliente → Servidor: AUTH mediante un mecanismo anunciado por el servidor
Servidor → Cliente: 235 autenticación correcta
Cliente → Servidor: MAIL FROM:<cuenta-remitente>
Servidor → Cliente: 250 aceptado
Cliente → Servidor: RCPT TO:<cuenta-destinataria>
Servidor → Cliente: 250 aceptado
Cliente → Servidor: DATA
Servidor → Cliente: 354 enviar mensaje
Cliente → Servidor: encabezados, cuerpo y terminador <CRLF>.<CRLF>
Servidor → Cliente: 250 mensaje aceptado
Cliente → Servidor: QUIT
Servidor → Cliente: 221 cierre
```

Extracto de `SMTPClient._connect`, en [protocols/smtp.py](../src/network_monitor/protocols/smtp.py):

```python
client.connect(self.settings.host, self.settings.port)
client.ehlo_or_helo_if_needed()
if self.settings.security == "starttls":
    client.starttls(context=ssl.create_default_context())
    client.ehlo()
if self.settings.username:
    client.login(self.settings.username, self.settings.password)
```

El código establece la sesión, consulta capacidades, cifra la conexión cuando se
configura STARTTLS y vuelve a consultar capacidades dentro de TLS. Después autentica
al remitente. La configuración exige STARTTLS cuando se usan credenciales; un fallo
TLS no provoca un reintento sin cifrado.

| Archivo | Cómo participa |
| --- | --- |
| [storage/notifications.py](../src/network_monitor/storage/notifications.py) | Guarda eventos únicos, reserva mensajes, conserva intentos y programa reintentos |
| [notifications/delivery.py](../src/network_monitor/notifications/delivery.py) | Reclama un mensaje, ejecuta SMTP fuera del bloqueo de almacenamiento y confirma el resultado |
| [protocols/smtp.py](../src/network_monitor/protocols/smtp.py) | Construye el correo, autentica, negocia TLS y ejecuta el intercambio SMTP |
| [lab/smtp.py](../src/network_monitor/lab/smtp.py) | Recibe mensajes locales y conserva EML y sobres; no retransmite a Gmail |
| [scripts/configure_gmail.py](../scripts/configure_gmail.py) | Solicita la contraseña oculta, prueba la entrega y actualiza `.env` |
| [tests/test_smtp.py](../tests/test_smtp.py) | Comprueba mensajes, TLS, autenticación, reintentos y concurrencia |

La configuración actual usa Gmail, puerto TCP 587 y destinatario
`car.vaz.montero@gmail.com`. La contraseña de aplicación permanece en la configuración
local y no debe aparecer en diapositivas ni en capturas. El nombre de la aplicación
creada en Google identifica esa credencial; no es un parámetro del protocolo SMTP.

**Para decir:** “Primero guardamos el trabajo de notificación. Otro trabajador hace
la entrega. Si SMTP falla, el incidente sigue registrado. Un 250 después de DATA
significa que el servidor aceptó el mensaje, no que ya esté en Recibidos.”

**Pregunta probable:** ¿Por qué conservar el mismo Message-ID? Facilita correlacionar
reintentos del mismo evento, aunque no garantiza que el destinatario elimine duplicados.

## 12. FTP: publicar reportes y comprobar integridad

**Qué problema resuelve:** transferir el reporte a un servidor de archivos y verificar
que el contenido remoto coincida con el generado. El cliente se implementa con sockets.

FTP utiliza una conexión TCP de control y conexiones adicionales para datos. En modo
pasivo el servidor anuncia un puerto y el cliente inicia la conexión de datos.

```text
Servidor → Cliente: 220 saludo, por el canal de control
Cliente → Servidor: USER usuario
Servidor → Cliente: 331 requiere contraseña
Cliente → Servidor: PASS [omitida]
Servidor → Cliente: 230 sesión iniciada
Cliente → Servidor: TYPE I
Servidor → Cliente: 200 modo binario
Cliente → Servidor: PASV
Servidor → Cliente: 227 dirección y puerto pasivos
Cliente → Servidor: abre conexión TCP de datos
Cliente → Servidor: STOR reporte.json, por control
Servidor → Cliente: 150 preparado para recibir
Cliente → Servidor: bytes del archivo, por datos; después cierra ese canal
Servidor → Cliente: 226 transferencia completada, por control
Cliente: solicita otro canal pasivo y ejecuta RETR para releer el archivo
Cliente: compara longitud y SHA-256 con el contenido original
```

En una respuesta PASV, el puerto se calcula con `p1 * 256 + p2`. El cliente conecta
los datos al mismo equipo del canal de control, usando el puerto anunciado, para
evitar que una respuesta PASV lo redirija arbitrariamente a otro equipo.

Extracto de `FTPClient.upload_verified`, en [protocols/ftp.py](../src/network_monitor/protocols/ftp.py):

```python
session.store(remote_path, content)
receipt = session.receive("RETR", remote_path)
if receipt.byte_count != len(content) or receipt.sha256 != hashlib.sha256(content).hexdigest():
    raise FTPIntegrityError("El archivo almacenado no coincide con el original.")
```

El éxito de STOR no basta: se relee el archivo y se verifica el tamaño y la huella.
SHA-256 detecta diferencias de contenido; no cifra el archivo ni autentica por sí
solo al servidor. La implementación FTP actual no es FTPS ni SFTP.

| Archivo | Cómo participa |
| --- | --- |
| [protocols/ftp.py](../src/network_monitor/protocols/ftp.py) | Login, respuestas multilínea, PASV, LIST, STOR, RETR y recibos de integridad |
| [reports/service.py](../src/network_monitor/reports/service.py) | Genera el documento y exige la verificación antes de marcarlo `uploaded` |
| [storage/reports.py](../src/network_monitor/storage/reports.py) | Persiste contenido, hash, estado y recibo de transferencia |
| [lab/ftp.py](../src/network_monitor/lab/ftp.py) | Implementa el servidor FTP local, rutas permitidas y puertos pasivos |
| [ftp_command.py](../src/network_monitor/ftp_command.py) | Expone listado, subida y descarga desde la CLI |
| [tests/test_ftp.py](../tests/test_ftp.py) | Comprueba protocolo, límites, errores e integridad |

**Para decir:** “Separamos órdenes y archivos en canales distintos. Después de subir
el reporte lo descargamos para comprobar que coincide byte a byte mediante tamaño
y SHA-256 antes de confirmar su publicación.”

## 13. SQLite: datos, incidentes y transacciones

La base habitual es `data/monitor.db`. SQLite es una biblioteca embebida: no hay un
servidor SQL independiente al que se conecten los navegadores.

| Tabla | Qué guarda y con qué se relaciona |
| --- | --- |
| `devices` | Identidad, host, puerto y disponibilidad del dispositivo |
| `monitoring_jobs` | Tarea, dispositivo, propietario, reserva y estado de ejecución |
| `monitoring_results` | Observación, dispositivo, valores, errores y fecha |
| `incidents` | Transición asociada a un resultado y un dispositivo |
| `notifications` | Evento de correo asociado a un incidente, intentos y estado |
| `reports` | Documento único por incidente, contenido, hash y publicación |

Relaciones principales: un dispositivo puede tener múltiples tareas y observaciones;
un resultado puede originar un incidente; un incidente tiene un reporte y puede
originar varios correos, incluido el de reporte generado. Las claves foráneas
relacionan filas y las restricciones únicas evitan duplicaciones específicas.

Extracto de `MonitoringStore.record`, en
[storage/monitoring.py](../src/network_monitor/storage/monitoring.py):

```python
with self._lock, self._db:
    self._db.execute("BEGIN IMMEDIATE")
```

El Lock protege la conexión compartida entre hilos de esa instancia. El contexto de
SQLite confirma la transacción al salir correctamente o la revierte si ocurre una
excepción. `BEGIN IMMEDIATE` solicita la reserva de escritura antes de leer el estado
previo, coordinando también las escrituras de otras conexiones o procesos.

Dentro de esa transacción se registran resultado, disponibilidad, incidente y trabajos
asociados. Si falla una escritura, no debe quedar solo parte de la actualización.
Las llamadas a DNS, SNMP, SMTP y FTP ocurren fuera de este bloqueo de almacenamiento.

| Archivo | Responsabilidad |
| --- | --- |
| [storage/schema.py](../src/network_monitor/storage/schema.py) | Crea y migra el esquema, activa claves foráneas y verifica su versión |
| [storage/devices.py](../src/network_monitor/storage/devices.py) | Abre SQLite y comparte conexión y Lock con los repositorios especializados |
| [storage/monitoring.py](../src/network_monitor/storage/monitoring.py) | Aplica observaciones, transiciones e idempotencia en una transacción |
| [storage/jobs.py](../src/network_monitor/storage/jobs.py) | Impide trabajos activos duplicados por dispositivo y gestiona propiedad y recuperación |
| [storage/administration.py](../src/network_monitor/storage/administration.py) | Ofrece filtros, paginación y estadísticas para la API |
| [tests/test_monitoring_storage.py](../tests/test_monitoring_storage.py) | Verifica persistencia, atomicidad, duplicados y concurrencia |

**Para decir:** “La transacción une cambios que deben ser consistentes. El Lock protege
nuestros hilos; SQLite también coordina otras conexiones. Son niveles complementarios.”

**Pregunta probable:** ¿Qué ocurre con una observación atrasada? Se conserva con
`applied=false` y no revierte el estado más reciente. Repetir el mismo ID y contenido
no genera otra observación; reutilizar ese ID con contenido distinto se rechaza.

## 14. Coordinación, colas, Event y recuperación

Además del semáforo HTTP, el coordinador usa semáforo, cola y trabajadores propios.
Por defecto hay 4 trabajadores y 32 cupos pendientes: la admisión total es de 36
tareas, contando ejecución y espera. La restricción de SQLite limita a una tarea
activa por dispositivo.

| Mecanismo | Dónde aparece | Por qué se necesita |
| --- | --- | --- |
| `queue.Queue` | `monitoring/coordinator.py` | Entregar tareas entre productores y consumidores sin competir por una lista manual |
| `BoundedSemaphore` | Coordinador y servidor HTTP | Reservar capacidad antes de admitir trabajo o conexiones |
| `threading.Lock` | Coordinador y almacenamiento | Proteger cambios compartidos dentro del proceso |
| `threading.Event` | Trabajadores, servidor y relay de demo | Comunicar parada o pérdida de paquetes entre hilos |
| Reservas y tokens en SQLite | `storage/jobs.py`, `notifications.py`, `reports.py` | Identificar quién puede confirmar un trabajo y permitir recuperarlo tras una caída |

Extracto del trabajador de notificaciones, en
[notifications/delivery.py](../src/network_monitor/notifications/delivery.py):

```python
while not self._stopping.is_set():
```

Si no encuentra trabajo, utiliza:

```python
self._stopping.wait(0.25)
```

`Event` contiene una bandera compartida. `set()` la activa, `is_set()` la consulta y
`wait(timeout)` espera hasta que se active o venza el tiempo. Aquí evita revisar la
cola continuamente sin descanso y permite despertar antes cuando se pide el cierre.
`Event` no protege automáticamente estructuras de datos como lo hace un Lock.

### Reserva temporal o lease

Un trabajador reclama una tarea o entrega con propietario/token y fecha de vencimiento.
Si termina normalmente, confirma usando esa identidad. Si el proceso cae, otro puede
recuperar el trabajo al vencer su reserva; no debe apropiarse de trabajo aún vigente.
Un propietario antiguo no puede confirmar cambios después de perder su reserva.

Los errores transitorios de entrega usan espera exponencial:

```text
espera = retry_delay × 2^(intento − 1)
```

Con espera base de cinco segundos, los siguientes reintentos se programan con esperas
de cinco y diez segundos, hasta alcanzar el máximo configurado. Los fallos definitivos
requieren corregir su causa y reactivar el trabajo explícitamente.

**Para decir:** “La cola coordina el trabajo mientras el programa vive. SQLite conserva
la tarea si el proceso termina. La reserva temporal permite recuperarla sin que dos
trabajadores confirmen simultáneamente el mismo trabajo.”

## 15. Reportes: documento inmutable y publicación

El reporte se genera desde el incidente y su resultado persistidos. Su JSON incluye
identificador, fecha y datos de origen; también se guardan su contenido y SHA-256.

Recorrido de archivos:

```text
SQLite → JSON del reporte → data/reports/ → subida FTP verificada
   └────────────────────────────────────→ descarga mediante HTTP
```

La copia persistida en SQLite es la fuente autoritativa del documento ya generado.
Si falta el archivo local, se puede reconstruir. Un reintento no debe producir otro
contenido con nuevas fechas para el mismo reporte.

En [reports/service.py](../src/network_monitor/reports/service.py), `_materialize`
escribe primero un temporal en el directorio de destino, hace `flush` y `fsync`, y
después utiliza `os.replace`. Así evita publicar como definitivo un archivo escrito
solo parcialmente. Esto no convierte la escritura del disco, SQLite y FTP en una
única transacción distribuida: los estados y reintentos coordinan esas etapas.

Al confirmar la generación en [storage/reports.py](../src/network_monitor/storage/reports.py),
se encola el aviso `report_generated`. La publicación remota solo se marca `uploaded`
tras validar el recibo de integridad. Las pruebas principales son
[test_reports.py](../tests/test_reports.py) y [test_workflow.py](../tests/test_workflow.py).

**Para decir:** “Conservamos el documento que se generó y reutilizamos esos mismos
bytes al reintentar. Eso permite comparar la base, el archivo local, FTP y la descarga HTTP.”

## 16. Panel web y API: qué ejecuta cada lado

| Archivo | Función y conexión con el resto |
| --- | --- |
| [web/static/index.html](../src/network_monitor/web/static/index.html) | Estructura del panel, formularios, tablas y diálogos |
| [web/static/app.css](../src/network_monitor/web/static/app.css) | Presentación visual y adaptación de la interfaz |
| [web/static/app.js](../src/network_monitor/web/static/app.js) | Envía GET/POST con `fetch`, consulta estados y actualiza el DOM |
| [web/http.py](../src/network_monitor/web/http.py) | Analiza HTTP, valida entradas, enruta y construye respuestas |
| [web/server.py](../src/network_monitor/web/server.py) | Gestiona sockets, concurrencia, buffers y cierre |
| [storage/administration.py](../src/network_monitor/storage/administration.py) | Obtiene la información filtrada que muestra el panel |

El navegador ejecuta JavaScript; Python se ejecuta en el servidor. El panel usa rutas
relativas para consultar la misma instancia desde la que se cargó. No abre directamente
SQLite ni establece sesiones SNMP o FTP desde JavaScript.

La actualización del panel cada tres segundos consulta información disponible; no
equivale a ejecutar nuevos sondeos SNMP periódicos. El código también adapta la
representación de enteros que exceden la precisión exacta de JavaScript, conservando
el valor original en el reporte.

**Para decir:** “El servidor de sockets se encarga del transporte. Application decide
qué operación corresponde a la ruta y los repositorios consultan los datos. Separar
esas responsabilidades permite que ambos modos HTTP compartan la misma API.”

## 17. Configuración, arranque y laboratorio Python

Ruta principal de arranque:

```text
python -m network_monitor
    → __main__.py: argumentos y configuración
    → start_command.py: laboratorio y diagnóstico previo, si se usa start
    → server_command.py: señales y ejecución HTTP
    → runtime.py: almacenamiento, servidor, coordinador y trabajadores
    → lifecycle.py: propiedad y cierre de los recursos
```

La configuración tiene prioridad **variables del proceso > archivo `.env` > valores
predeterminados**. `config.py` valida direcciones, puertos y límites antes de arrancar.
`pyproject.toml` declara el paquete, dependencias y extras `lab` y `dev`.

El laboratorio está en otro proceso Python. Tiene servidores DNS, SNMP, SMTP y FTP;
el monitor utiliza sus clientes para hablar con ellos mediante TCP/UDP real.

| Archivo | Responsabilidad |
| --- | --- |
| [lab/config.py](../src/network_monitor/lab/config.py) | Separa destinos de clientes y configuración de servicios locales |
| [lab/base.py](../src/network_monitor/lab/base.py) | Reutiliza límites de conexiones, servidores con hilos y ciclos de eventos |
| [lab/runtime.py](../src/network_monitor/lab/runtime.py) | Arranca y detiene los cuatro servicios y revierte arranques parciales |
| [lab/control.py](../src/network_monitor/lab/control.py) | Bloqueos de archivos, identidad de instancia y solicitudes de control |
| [lab/supervisor.py](../src/network_monitor/lab/supervisor.py) | Ejecuta la instancia, publica estado y configura registros |
| [lab/command.py](../src/network_monitor/lab/command.py) | Ofrece `lab start/status/stop`, lectura de mensajes y logs |

El control verifica identidad de instancia y proceso; no se basa únicamente en un PID.
Los archivos de bloqueo del sistema operativo coordinan operaciones entre procesos,
algo que un `threading.Lock` por sí solo no puede hacer.

En el cierre, `Lifecycle` solicita primero detener los componentes y después ejecuta
sus limpiezas. El almacenamiento se conserva disponible mientras los trabajadores
terminan. Un fallo de limpieza se registra sin omitir las otras limpiezas.

Con SMTP externo, como Gmail, DNS/SNMP/FTP pueden seguir en el laboratorio local.
Los servicios de laboratorio escuchan en loopback; cambiar `DNM_HOST` abre la escucha
HTTP, no publica automáticamente los servidores del laboratorio en la red.

**Para decir:** “El laboratorio proporciona servicios reales para probar sin depender
de una instalación externa. Se ejecuta separado de HTTP, tiene su propia identidad
y conserva correos y archivos. El sistema también admite destinos externos.”

## 18. Pruebas, evidencias y límites que debes conocer

| Grupo | Archivos que conviene abrir | Qué demuestra |
| --- | --- | --- |
| HTTP y panel | [test_server.py](../tests/test_server.py), [test_administration_api.py](../tests/test_administration_api.py) | Conexiones reales, ambas modalidades, filtros y errores aislados |
| Protocolos | [test_dns.py](../tests/test_dns.py), [test_snmp.py](../tests/test_snmp.py), [test_smtp.py](../tests/test_smtp.py), [test_ftp.py](../tests/test_ftp.py) | Intercambios, respuestas incorrectas, tiempos y límites |
| Persistencia y coordinación | [test_monitoring_storage.py](../tests/test_monitoring_storage.py), [test_coordinator.py](../tests/test_coordinator.py) | Transacciones, concurrencia, idempotencia y recuperación |
| Integración | [test_workflow.py](../tests/test_workflow.py), [test_reports.py](../tests/test_reports.py) | Relación entre observaciones, incidentes, correo y reportes |
| Laboratorio y cierre | [test_lab.py](../tests/test_lab.py), [test_lab_control.py](../tests/test_lab_control.py), [test_lifecycle.py](../tests/test_lifecycle.py) | Servicios operativos, límites, propiedad y liberación de recursos |
| Configuración y consola | [test_config.py](../tests/test_config.py), [test_scripts.py](../tests/test_scripts.py), [test_operations.py](../tests/test_operations.py), [test_configure_gmail.py](../tests/test_configure_gmail.py) | Prioridades, argumentos, rutas, demo y configuración de Gmail |
| Aceptación | [tests/acceptance/](../tests/acceptance/) | Escenarios del proyecto y generación de evidencia completa |

Comandos desde un entorno con `.[dev,lab]` instalado:

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m pip check
```

La evidencia de fase 4 reúne diez escenarios en dos modalidades y dos entornos:
40 casos, más cuatro comprobaciones de persistencia, reinicio y límites. Los entornos
son servicios controlados y supervisor Python operativo; no equivalen a 40 equipos físicos.

Los documentos de entrega registran una suite histórica de 384 pruebas. Esa cifra
corresponde a la versión validada entonces; se añadieron pruebas para Gmail después.
El número actual debe obtenerse de una ejecución o colección actual, sin presentar
los resultados históricos como una nueva validación de todos los cambios.

Las pruebas de aceptación producen `evidence.json`, un informe HTML y un manifiesto
con hashes. Un paquete parcial o fallido no acredita la aceptación completa. El
resumen de una demo valida su propio recorrido, no sustituye toda la suite.

**Para decir:** “Mostramos resultados reproducibles con evidencia identificada por
versión y hashes. Una prueba local acredita el caso ejecutado; no prueba capacidad
de producción ni entrega final de un correo en la bandeja del destinatario.”

## 19. Qué documento leer para cada parte del proyecto

Cada Markdown técnico tiene al final un apartado con enlaces a sus archivos,
directorios y pruebas. Esta tabla indica qué pregunta responde cada uno.

| Documento | Parte del proyecto y propósito | Qué preparar para explicarlo |
| --- | --- | --- |
| [README.md](../README.md) | Entrada al proyecto y operación básica | Qué hace, cómo arranca y cómo se integran los cinco protocolos |
| [resumen-ejecutivo.md](resumen-ejecutivo.md) | Presentación general y alcance | Capacidades, límites y evidencia disponible |
| [installation-and-usage.md](installation-and-usage.md) | Entorno, configuración y operación | Prioridades de configuración, arranque, Gmail, diagnóstico y cierre |
| [architecture.md](architecture.md) | Componentes, concurrencia y persistencia | Recorrido completo, trabajadores, bloqueos y recuperación |
| [api.md](api.md) | Contrato HTTP del panel y clientes | Rutas, cuerpos JSON, códigos, paginación y estados de tareas |
| [protocols.md](protocols.md) | Intercambios de HTTP, DNS, SNMP, SMTP y FTP | Mensajes, transporte, errores y límites de cada protocolo |
| [implementation-guide.md](implementation-guide.md) | Traducción de la arquitectura a módulos concretos | Dónde se implementa cada responsabilidad y cómo pasa el control entre archivos |
| [scripts.md](scripts.md) | Automatización y consola | Qué script delega a qué comando y qué efectos produce |
| [python-lab-migration.md](python-lab-migration.md) | Diseño e historia del laboratorio Python | Separación monitor/laboratorio, supervisor y sustitución de infraestructura anterior |
| [requirements.md](requirements.md) | Correspondencia con requisitos y aceptación | Qué prueba acredita cada requisito y qué evidencia abrir |
| [expo.md](expo.md) | Guía transversal de preparación oral | Explicar un recorrido y ubicar el código cuando cambie la pregunta |
| [escenarios-exposicion.md](escenarios-exposicion.md) | Pruebas ejecutables para presentar | Elegir scripts, seguir el orden y explicar las observaciones conservadas |

`phase5-validation.json` es un informe de una validación histórica, no un Markdown
ni configuración de ejecución. `python-lab-migration.md` incluye decisiones anteriores:
para operar la versión actual conviene contrastarlo con instalación y código vigente.
En particular, el cliente SMTP ahora admite STARTTLS y autenticación; las referencias
antiguas a la ausencia de TLS no describen esa ampliación. El panel continúa sin HTTPS.

## 20. Mapa de directorios y archivos: qué va en cada lugar y por qué

Las rutas de esta sección parten de la raíz del repositorio. Los directorios de
ejecución se crean cuando se necesitan y algunos no están versionados.

| Directorio | Qué contiene | Por qué está separado y cómo se relaciona |
| --- | --- | --- |
| `src/` | Código fuente instalable | Separa la aplicación de pruebas, documentación y datos generados |
| `src/network_monitor/` | Paquete principal y comandos | Integra configuración y composición; `python -m network_monitor` entra por `__main__.py` |
| `src/network_monitor/web/` | Servidor, analizador HTTP y consultas DNS web | Separa conexiones y API del trabajo de monitoreo |
| `src/network_monitor/web/static/` | HTML, CSS y JavaScript | Contiene lo que recibe el navegador; la API entrega sus datos |
| `src/network_monitor/protocols/` | Clientes DNS, SNMP, SMTP y FTP | Encapsula los intercambios y errores de red que usan los servicios de aplicación |
| `src/network_monitor/monitoring/` | Resolución, política de observaciones y coordinador | Decide qué consultar y cómo repartir trabajo, sin mezclar sockets HTTP con consultas SNMP |
| `src/network_monitor/storage/` | Esquema y repositorios SQLite | Centraliza persistencia, transacciones, reservas y restricciones |
| `src/network_monitor/notifications/` | Entrega y trabajador de correo | Consume notificaciones persistidas y usa el cliente SMTP |
| `src/network_monitor/reports/` | Generación y entrega de reportes | Convierte datos persistidos en documentos y coordina publicación FTP |
| `src/network_monitor/lab/` | Servidores Python y supervisor | Proporciona los destinos de prueba, separados de los clientes de `protocols/` |
| `scripts/` | Envoltorios Bash y configurador Gmail | Facilita operación; la lógica principal de protocolos sigue en Python |
| `scripts/lib/` | `common.sh` | Comparte detección de raíz, intérprete y validación; evita repetirla en cada envoltorio |
| `docs/` | Guías Markdown e informe de validación | Explica operación, diseño y evaluación; no participa en las consultas de red |
| `tests/` | Pruebas automatizadas y fixtures | Verifica componentes sin añadir lógica de pruebas a la aplicación |
| `tests/acceptance/` | Escenarios, utilidades e informes de aceptación | Comprueba requisitos integrados y produce evidencia estructurada |
| `evidence/` | Paquetes de evidencia conservados | Permite revisar ejecuciones anteriores sin confundirlas con el estado actual |
| `evidence/objective-12/` | Evidencia histórica del objetivo 12 | Conserva la referencia anterior para comparación |
| `evidence/python-lab-phase4/` | Evidencia de aceptación del laboratorio Python | Incluye informes, EML, reportes y registros de sus escenarios |
| `data/` | Datos locales generados, ignorados por Git | Separa el estado de ejecución del código que se entrega |
| `data/reports/` | Copias locales de reportes JSON | `reports/service.py` los publica desde el documento persistido |
| `data/lab/` | Estado operativo del laboratorio | El supervisor y sus servicios conservan aquí sus recursos |
| `data/lab/mail/` | Mensajes EML y sobres del SMTP local | Demuestra recepción local; los correos enviados por Gmail no aparecen aquí automáticamente |
| `data/lab/ftp/` | Archivos recibidos por el FTP local | Corresponde al destino de las cargas FTP del laboratorio |
| `data/lab/logs/` | Registros del supervisor y servicios | Permite diagnosticar arranque y operaciones; no sustituye las tablas de incidentes |
| `data/lab/run/` | Estado de instancia y archivos de bloqueo | Coordina procesos y control; no debe editarse manualmente durante la ejecución |
| `data/demo/` | Bases, reportes, resúmenes y manifiestos por demo | Aísla las demostraciones de la base principal; puede compartir destinos SMTP/FTP configurados |
| `data/evidence/` | Evidencia nueva cuando se elige ese destino | Mantiene ejecuciones nuevas separadas de paquetes históricos |
| `.venv/` | Intérprete y dependencias locales | Permite instalar y ejecutar el proyecto con un entorno específico |
| `build/` | Artefactos de construcción del paquete | Es generado por herramientas de empaquetado; el código se mantiene en `src/` |
| `src/*.egg-info/` | Metadatos generados del paquete, si existen | Permite a las herramientas identificar el paquete y sus archivos; no contiene la lógica funcional |
| `.pytest_cache/`, `.ruff_cache/`, `__pycache__/` | Cachés de pruebas, análisis y Python | Aceleran herramientas; no son servicios del monitor ni datos de negocio |
| `.git/` | Historial y metadatos del repositorio | Permite identificar versiones; no interviene en los protocolos |
| `.idea/` | Preferencias del IDE | Facilita edición local; no es requisito de ejecución |
| `.codex/`, `.junie/` | Configuración local de asistentes de desarrollo | Apoya el trabajo sobre el repositorio; no es parte del servidor de monitoreo |

### Archivos de la raíz

| Archivo | Para qué sirve |
| --- | --- |
| [pyproject.toml](../pyproject.toml) | Declara nombre del paquete, versión mínima de Python, dependencias, comando `dnm`, recursos estáticos y herramientas |
| `.env` | Configuración local activa; puede contener secretos y está excluida de Git |
| [.env.example](../.env.example) | Plantilla versionada del laboratorio; documenta variables sin credenciales personales |
| [README.md](../README.md) | Instrucciones de entrada y enlaces a las guías |
| [PROYECTO FINAL.pdf](../PROYECTO%20FINAL.pdf) | Enunciado usado como referencia para los requisitos |
| [.gitignore](../.gitignore) | Excluye datos, secretos, entornos y archivos generados del versionado |
| [.gitattributes](../.gitattributes) | Reglas de tratamiento de archivos por Git |
| [LICENSE](../LICENSE) | Condiciones de licencia del proyecto |

Los archivos `__init__.py` identifican o exponen paquetes; algunos además exportan
clases. Por ejemplo, `storage/__init__.py` facilita importar `DeviceRegistry` y
`Observation`. `protocols/__init__.py` declara contratos de tipos con `typing.Protocol`;
las implementaciones reales están en los módulos `dns.py`, `snmp.py`, `smtp.py` y `ftp.py`.
`Protocol` aquí es una interfaz de Python, no un sexto protocolo de red.

### Puentes de consola: archivos `*_command.py`

| Entrada | Archivo que adapta la operación | Destino funcional |
| --- | --- | --- |
| `start` | [start_command.py](../src/network_monitor/start_command.py) | Laboratorio, diagnóstico y ejecución HTTP |
| Sin subcomando: solo HTTP | [server_command.py](../src/network_monitor/server_command.py) | `runtime.create_server` y señales |
| `dns` | [dns_command.py](../src/network_monitor/dns_command.py) | Cliente DNS y resolución de dispositivos |
| `snmp` | [snmp_command.py](../src/network_monitor/snmp_command.py) | Consulta SNMP y guardado opcional |
| `monitor` | [monitor_command.py](../src/network_monitor/monitor_command.py) | Coordinador y trabajadores de entrega |
| `history` | [history_command.py](../src/network_monitor/history_command.py) | Consulta de historial y estados persistidos |
| `notifications` | [notification_command.py](../src/network_monitor/notification_command.py) | Cola y entrega SMTP |
| `reports` | [report_command.py](../src/network_monitor/report_command.py) | Cola y procesamiento de reportes |
| `ftp` | [ftp_command.py](../src/network_monitor/ftp_command.py) | Cliente FTP |
| `doctor` | [doctor_command.py](../src/network_monitor/doctor_command.py) | Diagnóstico de los destinos configurados sin enviar correo |
| `demo` | [demo_command.py](../src/network_monitor/demo_command.py) | Servidor aislado, relay SNMP y comprobación integral |
| `lab` | [lab/command.py](../src/network_monitor/lab/command.py) | Control del supervisor, logs y mensajes locales |

Estos adaptadores validan argumentos y presentan resultados/códigos de salida. La
operación de red no se reimplementa en cada comando: se delega a los módulos comunes.

## 21. Rutas rápidas para responder preguntas durante la exposición

| Si te preguntan… | Abre estos archivos, en este orden | Idea que debes conectar |
| --- | --- | --- |
| ¿Cómo se inicia todo? | `__main__.py` → `start_command.py` → `runtime.py` | Argumentos → laboratorio y diagnóstico → composición |
| ¿Qué ocurre al hacer clic en Monitorear? | `web/static/app.js` → `web/http.py` → `monitoring/coordinator.py` → `monitoring/service.py` | Petición → admisión → trabajador → observación |
| ¿Dónde se detecta una anomalía? | `protocols/snmp.py` → `monitoring/service.py` | Valores tipados → política de interpretación |
| ¿Dónde nace un correo? | `storage/monitoring.py` → `storage/notifications.py` → `notifications/delivery.py` → `protocols/smtp.py` | Incidente → cola → reclamación → SMTP |
| ¿Dónde se genera el archivo? | `storage/reports.py` → `reports/service.py` → `protocols/ftp.py` | Trabajo → JSON persistido y copia local → verificación remota |
| ¿Cómo evita duplicar cambios? | `storage/schema.py` → `storage/monitoring.py` → `storage/jobs.py` | Restricciones → idempotencia → propiedad de tareas |
| ¿Cómo limita clientes? | `web/server.py` | Semáforo en `threaded`; tamaño del mapa de clientes en `select` |
| ¿Qué pasa si se cierra el programa? | `server_command.py` → `lifecycle.py` → métodos `request_stop` y `shutdown` | Señales → parada → espera → liberación |
| ¿El servicio consultado es parte del monitor? | `protocols/` frente a `lab/` | Cliente de aplicación frente a servidor local de laboratorio |
| ¿Cómo lo demostrarías? | `demo_command.py` → `tests/acceptance/` → `evidence/` | Recorrido demostrativo → aceptación → resultados conservados |

Para preparar cualquier sección utiliza cuatro preguntas: **qué problema resuelve,
qué recibe, qué produce y qué otro componente lo utiliza**. Después muestra un
extracto concreto, explica un error posible y señala la prueba que verifica ese caso.
