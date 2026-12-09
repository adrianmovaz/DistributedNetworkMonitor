# Requisitos, aceptación y evidencias

[Inicio](../README.md) · [Arquitectura](architecture.md)

Fuente: las siete páginas de [PROYECTO FINAL.pdf](../PROYECTO%20FINAL.pdf), en particular
módulos (sección 3), integración (4), concurrencia/sincronización (5–6), pruebas (8) y
entregables (10). Esta matriz describe la implementación y separa evidencia automatizada
de comprobaciones presenciales.

## Alcance funcional implementado

| Requisito | Implementación y referencia |
| --- | --- |
| Administración HTTP | Panel español, GET/POST, registro, disponibilidad, historial, estadísticas, tareas, reportes y DNS; [API](api.md) |
| FTP con sockets y modo pasivo | Autenticación, TYPE I, PASV, LIST, RETR, STOR, respuestas multilínea y verificación SHA-256; [protocolos](protocols.md) |
| SNMP real | GET/GETNEXT de sistema, interfaces y contadores tipados; detección de falta de respuesta y persistencia |
| SMTP | Incidentes, recuperaciones, anomalías, errores de monitoreo y reporte generado; datos del dispositivo/fecha/descripción |
| DNS A/AAAA/MX | Valores y metadatos, nombres inexistentes, ausencia de registros, fallo de servidor, timeout y TCP por truncamiento |
| Integración | Observación → estado/incidente → colas persistentes → correo y reporte → FTP → consulta HTTP |
| Dos modalidades HTTP | `threaded` bloqueante con hilos y `select` no bloqueante con búferes independientes |
| Sincronización justificada | Lock, BoundedSemaphore, Event, Queue y transacciones SQLite; [secciones críticas](architecture.md) |
| Errores, desconexiones y reinicio | Fallos HTTP aislados, operaciones limitadas, tareas durables, reservas, reintentos y cierre independiente |
| Automatización | CLI Python para operación y supervisión; 16 envoltorios Bash opcionales; [referencia de comandos](scripts.md) |

El monitoreo es a petición, no periódico. Un timeout no demuestra una caída física.
Los contadores son acumulados. No se incluyen autenticación HTTP, HTTPS ni despliegue productivo;
el cliente SMTP sí admite STARTTLS y autenticación para correo externo.
Consulta los límites de cada protocolo antes de interpretar sus resultados.

## Diez escenarios obligatorios

Para ejecutar un escenario concreto consulta la [guía de pruebas](escenarios-exposicion.md).

Los implementan [`test_scenarios.py`](../tests/acceptance/test_scenarios.py), con servicios
controlados, y [`test_python_lab.py`](../tests/acceptance/test_python_lab.py), con el supervisor
y los servicios reales del paquete. Cada uno se ejecuta con `threaded` y `select`: **40 casos**.
Se agregan **4 comprobaciones** de persistencia/reinicio y límites/cierre.
La evidencia histórica de integración está en [fase 4](../evidence/python-lab-phase4/index.html).
La evidencia anterior está en
[`evidence/objective-12/`](../evidence/objective-12), creada el
**2026-11-26 a las 00:25:35 UTC** (25 de noviembre en Ciudad de México).

| # | Escenario del PDF | Comprobación y observaciones guardadas |
| --- | --- | --- |
| 1 | Al menos 10 clientes simultáneos | Barrera de diez clientes, endpoints distintos y diez respuestas correctas |
| 2 | Al menos 20 solicitudes en una conexión | Veinte respuestas y misma identidad del socket; sin reconexión por solicitud |
| 3 | Monitoreo simultáneo | Cuatro dispositivos lógicos, cuatro trabajadores solapados y resultados correctos en SQLite mediante HTTP |
| 4 | Incidentes concurrentes sin pérdidas | Cuatro timeouts reales, mediante descarte del agente controlado o relay delante del operativo; cuatro incidentes únicos y estados `down` |
| 5 | Notificaciones SMTP | Cuatro correos por modalidad y entorno; EML, cuerpo y asunto; el operativo conserva también los sobres aceptados |
| 6 | Reportes por FTP idénticos | Archivos local/recibido, metadatos y SHA-256; el operativo verifica además descarga FTP y respuesta HTTP idénticas |
| 7 | DNS válido y errores | A/AAAA/MX, NXDOMAIN, fallo de servidor, timeout y recuperación TCP de respuesta truncada |
| 8 | Desconexión durante una operación | Cliente cierra durante monitoreo SNMP activo; otro cliente recibe HTTP 200 y la observación/incidente se conservan |
| 9 | Consistencia de información compartida | Diez escrituras concurrentes de la misma observación: un resultado, un incidente, un reporte y una notificación de caída |
| 10 | Comparación de modalidades | Tres repeticiones por modo con 1 y 10 clientes, veinte solicitudes por conexión, tiempos CPU/real e hilos |

Ambos entornos usan intercambios TCP/UDP reales. El controlado usa datos deterministas;
el operativo usa un proceso supervisor y métricas del equipo anfitrión. Los dispositivos
lógicos comparten un agente; no se afirma que sean cuatro equipos físicos. El escenario
DNS operativo comprueba A/AAAA/MX, TCP, NXDOMAIN, NODATA y REFUSED. SERVFAIL, timeout
y recuperación por truncamiento se comprueban con el servicio controlado.
Las condiciones reales `up`/`abnormal` se conservan: recibir respuesta del agente no
implica que todas las interfaces estén operativas.

## Consultar y reproducir evidencia

Abre el [informe HTML de fase 4](../evidence/python-lab-phase4/index.html) o consulta
su [`evidence.json`](../evidence/python-lab-phase4/evidence.json). El JSON incluye resultados por
fase, observaciones, hashes de archivos fuente, hash del PDF y plataforma de ejecución.
`manifest.json` permite comprobar los archivos del paquete. Los EML y reportes están en
subdirectorios del caso correspondiente. El informe enlaza los datos detallados.

Los hashes identifican el código existente al generar cada paquete. El JSON registra el
commit de base y si había cambios sin commit; las huellas de los archivos identifican
el código exacto probado. El paquete del objetivo 12 permanece intacto. Genera otro para
el checkout que vayas a entregar:

```bash
scripts/scenarios.sh
# O un directorio explícito nuevo:
scripts/scenarios.sh --output './data/evidence/entrega-nueva'
# Sin Bash:
python -m pytest -q tests/acceptance --evidence-dir data/evidence/entrega-python
```

No requiere `.env` ni Docker. Los directorios existentes se rechazan. Un fallo conserva
evidencia parcial marcada `incomplete_or_failed`; ejecutar solo algunos escenarios no
produce éxito de aceptación completa. El proceso devuelve código no cero en ese caso.
La propiedad `pytest_exit_code` del JSON recoge el estado recibido del ejecutor antes de
aplicar la comprobación adicional de completitud; para aceptación usa `status` y el
código final del proceso, no ese campo aisladamente.

La suite incorpora las pruebas del laboratorio operativo y del generador del informe.
`check.sh` comprueba pytest, Bash, Ruff, dependencias y configuración del laboratorio Python:

```bash
scripts/check.sh --with-lab-config
```

## Entregables y comprobaciones de presentación

| Entregable del PDF | Material disponible |
| --- | --- |
| Código organizado | Paquete `src/network_monitor`, laboratorio Python, pruebas y envoltorios opcionales |
| Instrucciones | README, instalación, referencia de scripts y API, en español |
| Diagrama de arquitectura | [Arquitectura](architecture.md), flujo HTTP y sincronización |
| Documento técnico de protocolos | [Protocolos](protocols.md), formatos, secuencias, OID, registros y errores |
| Concurrencia y sincronización | Secciones críticas, primitivas y consecuencias de eliminarlas en arquitectura |
| Evidencia de diez escenarios | Fase 4: cuarenta casos, cuatro comprobaciones adicionales y generador reproducible; paquete histórico conservado |
| Demostración funcional | `demo.sh`, datos aislados, reportes verificados y opción de interfaz abierta |

La evidencia de fase 4 comprueba los servicios controlados y el laboratorio Python
supervisado. Para una presentación con el laboratorio operativo:

```bash
python -m network_monitor --env-file .env lab start
python -m network_monitor --env-file .env doctor
python -m network_monitor --env-file .env demo --mode select --serve
```

Conserva el directorio de demo, consulta `lab mail list` y explica sus resultados. No se han
incluido PCAP en los paquetes guardados; una captura de tráfico puede complementar la
presentación, sin sustituir las comprobaciones de contenido y mensajes. Cada integrante
necesita explicar la arquitectura, un intercambio de protocolo, las secciones críticas
y el manejo de errores; esa evaluación humana no la certifica pytest.


La validación histórica desde clon limpio se conserva en
[el registro de fase 5](../evidence/python-lab-phase5/validation.json).
