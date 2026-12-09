# Escenarios de prueba para la exposición

[Inicio](../README.md) · [Guía oral y código](expo.md) · [Requisitos](requirements.md)

Para el recorrido desde que llegas al salón, copias los archivos y conectas los nodos,
sigue el [flujo paso a paso del laboratorio](flujo-exposicion-laboratorio.md).

## 1. Qué ejecutar y qué demuestra

La propuesta sigue los diez escenarios exigidos en el proyecto y agrega reinicio y
límites de recursos. Los accesos numerados reutilizan las pruebas de aceptación del
repositorio: no implementan una segunda versión de los protocolos ni dan por correcto
un resultado solo porque un comando termine sin excepción.

**Recorrido recomendado:** preparación → HTTP → DNS → SNMP → incidentes → SMTP local
→ FTP → desconexión → consistencia → comparación de modalidades → reinicio → límites.
Gmail es una demostración adicional opcional.

Los pasos 01–11 arrancan sus propios servicios locales, servidores HTTP en puertos
libres y bases temporales. Pueden ejecutarse con el panel habitual encendido y no
usan `.env`, su base ni su cuenta Gmail. Cada paso se puede repetir de manera
independiente; el orden es didáctico, no una dependencia de datos entre scripts.

Por defecto utilizan el **supervisor Python operativo** y ejecutan ambos modos HTTP:
`threaded` y `select`. El agente devuelve métricas del anfitrión y las caídas se
provocan descartando paquetes en un relay local. No es necesario desconectar la red,
apagar el equipo ni cambiar una interfaz real.

## 2. Preparación previa

Desde la raíz del proyecto, con Bash disponible:

```bash
scripts/expo/00_preparar.sh
```

Comprueba dependencias y configuración del laboratorio sin abrir sus puertos.
Si faltan paquetes, antes de la exposición ejecuta:

```bash
scripts/setup.sh
```

La preparación puede descargar dependencias. Los escenarios locales no requieren
Internet una vez instalado el entorno. Reserva acceso a Internet solo si vas a
mostrar Gmail.

Antes del día de la exposición conviene ejecutar el recorrido automático completo:

```bash
scripts/expo.sh todos
```

Son **24 casos**: diez escenarios por dos modalidades y dos comprobaciones adicionales
por dos modalidades. Una ejecución de preparación en este equipo tardó aproximadamente
46 segundos; no es una garantía de duración. Durante la exposición, reserva tiempo
adicional para explicar y abrir los informes.

Cada comando imprime un directorio nuevo bajo `data/expo/`. Los pasos generan
`presentation.json`, `index.html`, `manifest.json` y los artefactos conservados por
el escenario. Abre el `index.html` indicado con el navegador; se puede abrir desde
el explorador de archivos sin publicar un servidor adicional.

## 3. Orden de ejecución y correspondencia con el enunciado

| Orden | Comando | Escenario del proyecto | Qué mostrar |
| --- | --- | --- | --- |
| 00 | `scripts/expo/00_preparar.sh` | Preparación | Dependencias y configuración válidas |
| 01 | `scripts/expo/01_http.sh` | 1 y 2 | Diez conexiones concurrentes y veinte peticiones en una sola conexión |
| 02 | `scripts/expo/02_dns.sh` | 7 | A, AAAA, MX y errores DNS controlados |
| 03 | `scripts/expo/03_snmp.sh` | 3 | Cuatro consultas SNMP con ejecución solapada |
| 04 | `scripts/expo/04_incidentes.sh` | 4 | Cuatro incidentes únicos por cuatro agentes lógicos sin respuesta |
| 05 | `scripts/expo/05_correo_local.sh` | 5 | Cuatro mensajes SMTP: caída, recuperación y dos reportes |
| 06 | `scripts/expo/06_ftp.sh` | 6 | Reporte idéntico en copia local, FTP y descarga HTTP |
| 07 | `scripts/expo/07_desconexion.sh` | 8 | El trabajo continúa y otros clientes obtienen HTTP 200 |
| 08 | `scripts/expo/08_consistencia.sh` | 9 | Diez escrituras del mismo resultado producen un único registro nuevo |
| 09 | `scripts/expo/09_modalidades.sh` | 10 | Tres mediciones por modalidad con uno y diez clientes |
| 10 | `scripts/expo/10_reinicio.sh` | Adicional | Persistencia de base, correos y archivos tras reiniciar |
| 11 | `scripts/expo/11_limites.sh` | Adicional | Rechazos por límites, conservación de archivos y liberación de puertos |
| 12, opcional | `scripts/expo/12_gmail_opcional.sh --mode threaded` | Ampliación SMTP real | Correos aceptados por Gmail y consulta manual de la bandeja |

Los comandos se ejecutan uno por uno, en ese orden, dejando espacio para la explicación.
No uses un comodín como `scripts/expo/*.sh`: no expresa la secuencia de ejecución y
puede pasar nombres de archivos como argumentos al primer script.

## 4. Escenario 01: clientes simultáneos y conexiones persistentes

```bash
scripts/expo/01_http.sh
```

**Objetivo:** demostrar atención concurrente y reutilización de conexiones HTTP.

**Qué hace automáticamente:** primero establece diez conexiones diferentes, sincroniza
sus clientes con una barrera y solicita `/health`. Después usa una sola conexión para
veinte solicitudes consecutivas, comprobando que conserva el mismo objeto socket.
Repite ambos casos en `threaded` y `select`: cuatro casos en total.

**Resultado esperado:** diez respuestas correctas en la primera prueba y veinte en
la segunda; `same_socket=true` en las conexiones medidas. El script termina con código 0.

**Qué enseñar:** las líneas de clientes/respuestas en la terminal y, dentro del informe,
`measurement.connections`, los endpoints distintos y `requests_per_connection`.

**Qué explicar:** “Concurrencia significa que varias conexiones pueden coexistir.
Persistencia significa que varias solicitudes comparten una conexión; son propiedades diferentes.”

**Código:** [web/server.py](../src/network_monitor/web/server.py), métodos
`_serve_threaded`, `_serve_select` y `_handle_client`.
La carga está en [acceptance/helpers.py](../tests/acceptance/helpers.py), función `load`.

## 5. Escenario 02: DNS y sus errores

```bash
scripts/expo/02_dns.sh
```

**Objetivo:** comprobar resolución de nombres y distinguir fallos de consulta.

**Qué hace:** consulta A y AAAA de `router.monitor.test` y MX de `monitor.test`;
también hace una consulta TCP. Comprueba un nombre inexistente, un registro de tipo
ausente y una consulta que el laboratorio rechaza.

**Resultado esperado:** valores IPv4/IPv6/MX, código `nxdomain` para el nombre
inexistente, `no_records` para ausencia del tipo y `resolver_failure` para rechazo
del servidor. Estos errores esperados hacen pasar la prueba, no fallarla.

**Extensión prudente:** para demostrar además SERVFAIL, timeout y recuperación de
una respuesta truncada por TCP, ejecuta el mismo paso con ambos entornos:

```bash
scripts/expo/02_dns.sh --backend both
```

Son cuatro casos en lugar de dos. El entorno controlado permite provocar esas
condiciones de forma determinista con tráfico DNS real.

**Qué enseñar:** `answers`, `errors`, `tcp_answer` o `queries` en el informe. No
atribuir un timeout DNS a una caída física del dispositivo.

**Código:** [protocols/dns.py](../src/network_monitor/protocols/dns.py), `DNSClient.query`;
[lab/dns.py](../src/network_monitor/lab/dns.py), respuestas del servidor local.

## 6. Escenario 03: cuatro monitoreos SNMP simultáneos

```bash
scripts/expo/03_snmp.sh
```

**Objetivo:** demostrar que el coordinador ejecuta varias consultas sin serializarlas todas.

**Qué hace:** registra cuatro dispositivos lógicos, solicita sus tareas por HTTP y
espera la finalización. Comprueba resultados persistidos, interfaces, contadores
del agente y al menos dos consultas solapadas.

**Resultado esperado:** cuatro resultados asociados a sus dispositivos y un pico
`monitoring_activity.peak_active >= 2`. La disponibilidad puede ser `up` o `abnormal`,
según las interfaces reales del anfitrión; no se alteran los valores para forzar `up`.

**Qué enseñar:** el pico de solapamiento y alguna interfaz en `results`. Cuatro
dispositivos lógicos comparten el agente del laboratorio: no representan cuatro
computadoras físicas.

**Qué explicar:** “Los trabajadores consultan el agente y después guardan las
observaciones. La admisión de HTTP se separa de la espera de SNMP.”

**Código:** [monitoring/coordinator.py](../src/network_monitor/monitoring/coordinator.py),
`submit` y `_work`; [monitoring/service.py](../src/network_monitor/monitoring/service.py),
`observe`; [protocols/snmp.py](../src/network_monitor/protocols/snmp.py), GET y GETNEXT.

## 7. Escenario 04: incidentes concurrentes sin pérdidas

```bash
scripts/expo/04_incidentes.sh
```

**Objetivo:** comprobar que las caídas concurrentes generan registros consistentes.

**Qué hace:** activa el descarte de paquetes SNMP en el relay y solicita monitoreo
de cuatro dispositivos lógicos. Cada consulta agota su espera y genera la transición.

**Resultado esperado:** cuatro incidentes `down`, IDs distintos, uno por dispositivo;
disponibilidad `down` y consultas solapadas. Los trabajos concluyen `completed` con
resultado `down`: terminar el registro de una observación negativa no es un fallo
de ejecución de la tarea.

**Qué enseñar:** lista `incidents`, IDs de dispositivo y el pico de consultas.

**Código:** [storage/monitoring.py](../src/network_monitor/storage/monitoring.py),
`record` y `_incident`. Muestra el Lock, `BEGIN IMMEDIATE` y las escrituras de la transacción.

## 8. Escenario 05: correos de caída, recuperación y reportes

```bash
scripts/expo/05_correo_local.sh
```

**Objetivo:** acreditar contenido y recepción SMTP de las notificaciones requeridas.

**Qué hace:** provoca falta de respuesta y luego restaura el tráfico. Espera dos
reportes publicados y cuatro mensajes aceptados en el SMTP propio de la prueba.

**Resultado esperado:** un correo de agente sin respuesta, uno de recuperación y
dos de reporte generado. Comprueba encabezados, cuerpo y sobre del destinatario.
El orden de llegada no está garantizado porque los trabajadores son independientes.

**Qué enseñar:** los asuntos en la terminal y los archivos `message-N.eml` y
`envelope-N.json` enlazados en `index.html`. El sobre indica quién fue aceptado como
destinatario; el encabezado `To` forma parte del mensaje.

Estos correos **no llegan a Gmail ni al buzón habitual `data/lab/mail/`**. Pertenecen
a una instancia temporal y sus copias quedan en la carpeta de resultados del escenario.

**Código:** [notifications/delivery.py](../src/network_monitor/notifications/delivery.py),
`deliver_one`; [protocols/smtp.py](../src/network_monitor/protocols/smtp.py),
`notification_message` y `_send`; [lab/smtp.py](../src/network_monitor/lab/smtp.py).

## 9. Escenario 06: reporte FTP y verificación SHA-256

```bash
scripts/expo/06_ftp.sh
```

**Objetivo:** demostrar transferencia e integridad, no solo la existencia de un archivo.

**Qué hace:** genera un incidente, espera el reporte, lee la copia local, descarga
por FTP y obtiene el mismo documento por HTTP. Compara bytes, longitud y SHA-256.

**Resultado esperado:** estado `uploaded`, recibo `verified=true` y contenido
idéntico en los tres puntos. La terminal muestra la huella del reporte.

**Qué enseñar:** el SHA-256 y los archivos de reporte enlazados por el informe.
Explica el canal de control FTP, el canal pasivo de datos, STOR y la relectura con RETR.
El hash demuestra igualdad de contenido; no cifra el archivo ni autentica al servidor.

**Código:** [protocols/ftp.py](../src/network_monitor/protocols/ftp.py),
`upload_verified`; [reports/service.py](../src/network_monitor/reports/service.py),
`deliver_one`; [storage/reports.py](../src/network_monitor/storage/reports.py).

## 10. Escenario 07: desconexión de un cliente durante una tarea

```bash
scripts/expo/07_desconexion.sh
```

**Objetivo:** demostrar que una desconexión no derriba el servicio ni pierde un trabajo aceptado.

**Qué hace:** solicita monitoreo, recibe 202 y cierra la conexión mientras SNMP sigue
pendiente. También abre y abandona una petición HTTP incompleta. Otro cliente consulta
el servidor mientras el trabajador termina el monitoreo.

**Resultado esperado:** HTTP 200 para el otro cliente, tarea completada y un incidente
conservado. `health_after_disconnect=200` debe aparecer en el resumen.

**Qué explicar:** “El socket pertenece al cliente; la tarea aceptada está persistida.
Cerrar ese socket no cancela automáticamente la operación del trabajador.”

**Código:** [web/server.py](../src/network_monitor/web/server.py), limpieza de conexiones;
[monitoring/coordinator.py](../src/network_monitor/monitoring/coordinator.py), ejecución independiente.

## 11. Escenario 08: consistencia y sincronización

```bash
scripts/expo/08_consistencia.sh
```

**Objetivo:** demostrar exclusión mutua, atomicidad e idempotencia ante concurrencia.

**Qué hace:** diez hilos sincronizados por una barrera intentan guardar la misma
observación, con el mismo ID. El caso prueba directamente el almacenamiento compartido;
no son diez solicitudes independientes que deberían producir diez observaciones.

**Resultado esperado:** diez recibos, uno nuevo y nueve duplicados; un resultado,
un incidente, un reporte y una notificación del incidente. La generación del reporte
puede añadir su propio aviso de correo, por lo que no debe confundirse con duplicar
la alerta de caída.

**Qué enseñar:** `receipts`, sus campos `duplicate`, y las listas `results` e
`incidents`. Explica qué protege el Lock y qué garantizan la transacción y las
restricciones de SQLite.

**Código:** [storage/devices.py](../src/network_monitor/storage/devices.py), conexión
y Lock; [storage/monitoring.py](../src/network_monitor/storage/monitoring.py), `record`;
[storage/schema.py](../src/network_monitor/storage/schema.py), restricciones únicas.

## 12. Escenario 09: comparación de threaded y select

```bash
scripts/expo/09_modalidades.sh
```

**Objetivo:** medir ambas implementaciones bajo una carga equivalente.

**Qué hace:** tres repeticiones por modalidad con uno y diez clientes; cada cliente
envía veinte solicitudes por conexión. Usa el mismo tipo de servidor y trabajo en
ambas modalidades. Este paso requiere `--mode both`.

**Resultado esperado:** 20 respuestas por muestra con un cliente y 200 con diez.
El informe presenta medianas de tiempo real y CPU y máximo de hilos del proceso.

**Qué enseñar:** la tabla de comparación en `index.html`. CPU e hilos corresponden
al proceso de HTTP y clientes; el supervisor operativo vive en otro proceso. Compara
los modos dentro del mismo entorno, sin mezclar mediciones controladas y operativas.

**Qué explicar:** “Threaded dedica un hilo a cada conexión admitida. Select mantiene
un bucle de sockets listos. Estas muestras locales muestran su comportamiento en esta
carga; no establecen un ganador universal ni capacidad de producción.”

**Código:** [web/server.py](../src/network_monitor/web/server.py), ambos bucles;
[acceptance/helpers.py](../tests/acceptance/helpers.py), mediciones de `load`.

## 13. Escenario 10: persistencia y reinicio

```bash
scripts/expo/10_reinicio.sh
```

**Objetivo:** comprobar que parar procesos no elimina el historial ni los artefactos.

**Qué hace:** genera un incidente y sus entregas, cierra la aplicación y su laboratorio
temporal, verifica liberación de puertos y arranca de nuevo sobre sus mismos datos.
Compara tablas y hashes y realiza otro monitoreo después de restaurar el tráfico.

**Resultado esperado:** `before_restart` y `after_restart` coinciden, los archivos
persistidos conservan hashes, cambia la identidad del supervisor y el nuevo monitoreo
termina con respuesta del agente.

**Qué enseñar:** `persisted_files`, `ports_after_stop`, `recovered_job` y ambas
instantáneas. Solo se reinicia la instancia temporal de este caso, no el panel habitual.

**Código:** [lab/control.py](../src/network_monitor/lab/control.py),
[lab/supervisor.py](../src/network_monitor/lab/supervisor.py) y
[storage/](../src/network_monitor/storage/).

## 14. Escenario 11: límites y cierre de recursos

```bash
scripts/expo/11_limites.sh
```

**Objetivo:** mostrar rechazos controlados y limpieza del laboratorio.

**Qué hace:** configura una instancia temporal con límites pequeños de conexiones,
archivos y mensajes. Intenta excederlos; después cierra el servicio con una sesión
FTP pasiva abierta y comprueba que libera los recursos.

**Resultado esperado:** FTP y SMTP rechazan tamaños excesivos con 552; SMTP rechaza
una conexión excedente con 421. El archivo FTP original permanece intacto, el correo
excesivo no se guarda y el puerto pasivo queda disponible tras la parada.

**Qué enseñar:** `ftp_size_rejected`, `smtp_size_rejected`, `smtp_connection_limit`,
`original_file_preserved` y `ports_after_stop`.

Este caso comprueba límites del laboratorio. No demuestra por sí mismo el semáforo
de 64 conexiones HTTP; ese código se explica en la [guía de exposición](expo.md#6-primitiva-de-sincronización-semáforo-acotado).

**Código:** [lab/ftp.py](../src/network_monitor/lab/ftp.py),
[lab/smtp.py](../src/network_monitor/lab/smtp.py) y [lab/base.py](../src/network_monitor/lab/base.py).

## 15. Paso opcional 12: recepción en Gmail

Ejecutarlo solo si deseas mostrar el correo real y dispones de Internet.

```bash
scripts/expo/12_gmail_opcional.sh --mode threaded
```

Usa `.env` del proyecto. Requiere que sus DNS, agente SNMP, FTP y SMTP estén
disponibles; el arranque habitual `scripts/start.sh` los comprueba. Si el panel ya
está funcionando no debes iniciar otra instancia en su mismo puerto.

La demo crea servidor HTTP, base y reportes propios, pero utiliza los destinos
configurados. Envía **cuatro correos reales** por modalidad al valor de `SMTP_TO`
y publica dos archivos en el FTP configurado. Con `--mode both` serían ocho correos.

Actualmente el destinatario es `car.vaz.montero@gmail.com`. El nombre de la aplicación
creada en Google no se utiliza como usuario SMTP. La contraseña se lee de la
configuración local; no es necesario escribirla en el comando ni mostrarla en pantalla.

**Qué mostrar:** asuntos de caída, recuperación y reporte en Gmail, y `summary.json`
en la carpeta de esta demo. Aceptación SMTP no garantiza ubicación en Recibidos:
comprueba también Spam. Si falla Internet o Gmail, el recorrido local 01–11 sigue
siendo reproducible.

Para seleccionar otro archivo de configuración:

```bash
scripts/expo/12_gmail_opcional.sh --mode threaded --env-file .env
```

## 16. Opciones útiles y aceptación completa

Puedes ejecutar cualquier paso mediante el lanzador general:

```bash
scripts/expo.sh listar
scripts/expo.sh 03
scripts/expo.sh 01 --mode select
scripts/expo.sh 02 --backend both
```

| Opción | Efecto |
| --- | --- |
| `--mode threaded`, `select` o `both` | Selecciona modalidad; por defecto ambas. Los pasos 09 y `todos` necesitan ambas para la comparación |
| `--backend python` | Supervisor Python operativo, valor predeterminado |
| `--backend controlled` | Datos deterministas y tráfico real; los pasos 10 y 11 requieren supervisor y no admiten esta opción sola |
| `--backend both` | Ejecuta ambos entornos; los pasos 10 y 11 se ejecutan solo en el operativo |
| `--output RUTA` | Elige un directorio nuevo. Si ya existe se rechaza, conservando su contenido |
| `--env-file RUTA` | Solo para el paso Gmail; no se aplica a los escenarios locales |

`scripts/expo.sh todos --backend controlled` cubre los veinte casos de los diez
escenarios en el entorno controlado; omite reinicio y límites operativos. El valor
predeterminado `todos` sí cubre los 24 casos operativos.

Para obtener evidencia de **aceptación completa**, con ambos entornos y modalidades:

```bash
scripts/expo.sh completa
```

Ejecuta **40 casos de los diez escenarios y cuatro comprobaciones operativas**,
además de las pruebas del generador de informes presentes en ese directorio. El
número total de pruebas pytest puede ser mayor que 44; solo esos 44 casos conforman
la cobertura obligatoria. No pases `--mode` ni `--backend` a este comando.

`scripts/scenarios.sh` sigue siendo otro acceso válido para esa aceptación completa.

### Interpretar los archivos de salida

| Archivo | Qué acredita |
| --- | --- |
| `presentation.json` | Resultado y observaciones de los casos seleccionados; incluye `full_acceptance=false` |
| `index.html` | Informe legible, observaciones por caso, tabla de comparación cuando corresponde y enlaces a artefactos |
| `manifest.json` | SHA-256 de los archivos conservados en esa ejecución |
| EML, sobres, reportes y logs | Evidencia propia del escenario; no todos los casos generan los mismos archivos |
| `evidence.json` | Solo en aceptación completa: cobertura esperada, versiones y huellas del código |
| `summary.json` | Solo en la demo Gmail: resultado de su recorrido integrado |

Los resultados seleccionados pueden estar `passed` sin ser aceptación completa.
El generador de exposición exige que todos los casos seleccionados completen
preparación, ejecución y cierre correctamente. Un caso omitido, saltado o con error
no se acredita como aprobado. La aceptación completa conserva su comprobación de
cobertura y rechaza un conjunto parcial.

Los scripts devuelven 0 en éxito, un valor distinto de cero ante fallos y 2 ante
argumentos inválidos. Una interrupción puede dejar datos parciales: revisa el estado
del informe y vuelve a ejecutar con un directorio nuevo. No borres ni edites los
archivos de estado del panel para recuperar un caso de exposición.

## 17. Guion práctico para mostrar los resultados

1. Ejecutar el paso y leer qué comportamiento pretende comprobar.
2. Mostrar `PASSED` y el resumen, sin confundir un error esperado del protocolo con
   un fallo de la prueba.
3. Abrir el informe indicado y enseñar una observación concreta o un archivo recibido.
4. Abrir el módulo relacionado y explicar cómo produce ese resultado.
5. Mencionar el límite de lo demostrado: red local, agente compartido o aceptación SMTP.

Si el tiempo es corto, prioriza 01, 03, 04, 05, 06 y 08 para explicar el flujo y
sincronización; lleva los informes de 02, 07, 09, 10 y 11 ya generados. Para cubrir
los diez escenarios exigidos deben revisarse también esos informes, aunque no se
ejecuten todos en vivo. El envío Gmail es complementario.

## 18. Archivos y directorios relacionados

| Archivo o directorio | Relación y funcionamiento |
| --- | --- |
| [scripts/expo/](../scripts/expo/) | Accesos numerados que delegan cada paso al lanzador común |
| [scripts/expo.sh](../scripts/expo.sh) | Valida la entrada y usa el intérprete y código del checkout |
| [scripts/presentation.py](../scripts/presentation.py) | Selecciona casos y modos, prepara un entorno local aislado y ejecuta pytest o la demo Gmail |
| [tests/acceptance/test_python_lab.py](../tests/acceptance/test_python_lab.py) | Implementa los diez escenarios contra el supervisor operativo, reinicio y límites |
| [tests/acceptance/test_scenarios.py](../tests/acceptance/test_scenarios.py) | Implementa los mismos diez escenarios con servicios controlados |
| [tests/acceptance/conftest.py](../tests/acceptance/conftest.py) | Conserva artefactos y fases y distingue informes seleccionados de aceptación completa |
| [tests/acceptance/presentation.py](../tests/acceptance/presentation.py) | Resume observaciones y genera JSON, HTML y manifiesto de exposición |
| [tests/acceptance/reporting.py](../tests/acceptance/reporting.py) | Comprueba cobertura completa, identifica fuentes y calcula comparaciones |
| [tests/test_presentation.py](../tests/test_presentation.py) | Comprueba selección, aislamiento de variables y conservación de salidas existentes |
| [tests/acceptance/test_reporting.py](../tests/acceptance/test_reporting.py) | Verifica que los informes no acrediten casos faltantes, saltados o con cierre fallido |
| [scripts/scenarios.sh](../scripts/scenarios.sh) | Acceso original a la aceptación completa |
| [src/network_monitor/demo_command.py](../src/network_monitor/demo_command.py) | Recorrido integrado que usa el paso Gmail opcional |
| `data/expo/` | Informes y artefactos nuevos, excluidos de Git; no contiene la base habitual del panel |

No es necesario editar módulos de pruebas para elegir qué mostrar: utiliza los scripts
y sus opciones. Las explicaciones de arquitectura y primitivas están en [expo.md](expo.md).
