# Requisitos, aceptación y evidencias

[Inicio](../README.md) · [Resumen](resumen-ejecutivo.md) · [Arquitectura](architecture.md)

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
| Automatización | CLI Python para operación y supervisión; 16 envoltorios Bash opcionales; [referencia actual](python-lab-migration.md) |

El monitoreo es a petición, no periódico. Un timeout no demuestra una caída física.
Los contadores son acumulados. No se incluyen autenticación HTTP, HTTPS ni despliegue productivo;
el cliente SMTP sí admite STARTTLS y autenticación para correo externo.
Consulta los límites de cada protocolo antes de interpretar sus resultados.

## Diez escenarios obligatorios

Para mostrarlos en la exposición consulta los
[scripts numerados y sus resultados esperados](escenarios-exposicion.md).
Los informes seleccionados de exposición se identifican como tales; no sustituyen
la comprobación de cobertura de la aceptación completa.

Los implementan [`test_scenarios.py`](../tests/acceptance/test_scenarios.py), con servicios
controlados, y [`test_python_lab.py`](../tests/acceptance/test_python_lab.py), con el supervisor
y los servicios reales del paquete. Cada uno se ejecuta con `threaded` y `select`: **40 casos**.
Se agregan **4 comprobaciones** de persistencia/reinicio y límites/cierre.
La evidencia actual está en [fase 4](../evidence/python-lab-phase4/index.html).
La evidencia histórica está en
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

## Comparación histórica del objetivo 12

Resultados históricos del escenario 10: cada celda de tiempo es la mediana de tres
repeticiones, con veinte solicitudes por cliente. Tiempo real y CPU abarcan cliente y
servidor en el mismo proceso. Hilos indica el máximo observado, incluyendo laboratorio,
trabajadores y clientes de prueba, no solo hilos HTTP.

La comparación actual está en el [informe de fase 4](../evidence/python-lab-phase4/index.html),
separada por entorno. Los tiempos CPU y el conteo de hilos corresponden al proceso HTTP
y sus clientes; en el entorno operativo los servicios del laboratorio están en otro
proceso. Compara modalidades dentro del mismo entorno, sin extrapolar capacidad productiva.

| Clientes | Modalidad | Solicitudes por repetición | Tiempo real mediano | CPU mediana | Máximo de hilos del proceso |
| --- | --- | --- | --- | --- | --- |
| 1 | `threaded` | 20 | 2.261 ms | 1.916 ms | 16 |
| 1 | `select` | 20 | 2.680 ms | 2.373 ms | 15 |
| 10 | `threaded` | 200 | 16.542 ms | 25.232 ms | 34 |
| 10 | `select` | 200 | 15.961 ms | 21.700 ms | 24 |

Ambas modalidades completaron el trabajo y conservaron conexiones. `select` utilizó menos
hilos, coherente con multiplexar clientes sin un hilo por conexión. Con un cliente, los
tiempos observados favorecieron a `threaded`; con diez, `select` registró una mediana
ligeramente menor. La muestra local no permite declarar un ganador general ni predecir
rendimiento en producción. El equipo, carga, base y volumen de trabajo afectan las cifras.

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

## Cierre del plan de 14 objetivos

| # | Objetivo | Estado |
| --- | --- | --- |
| 1 | Estructura y configuración | Completado |
| 2 | Automatización Bash inicial | Completado |
| 3 | DNS | Completado |
| 4 | SNMP | Completado |
| 5 | Resultados, disponibilidad e incidentes persistentes | Completado |
| 6 | Coordinador concurrente acotado | Completado |
| 7 | SMTP y cola durable | Completado |
| 8 | FTP pasivo con sockets | Completado |
| 9 | Reportes e integración | Completado |
| 10 | API y panel de administración | Completado |
| 11 | Recuperación y cierre ordenado | Completado |
| 12 | Escenarios del PDF y evidencia | Completado en laboratorio local controlado |
| 13 | Operación y demostración automatizadas | Completado; pruebas con servicios controlados |
| 14 | README, guías y resumen en español | Completado |

## Archivos y directorios relacionados

Este mapa conecta el documento con la implementación. Los directorios de ejecución
como `data/` se explican en el [mapa de exposición](expo.md#20-mapa-de-directorios-y-archivos-qué-va-en-cada-lugar-y-por-qué).

| Archivo o directorio | Relación y funcionamiento |
| --- | --- |
| [PROYECTO FINAL.pdf](../PROYECTO%20FINAL.pdf) | Es el enunciado que la matriz traduce a requisitos y escenarios comprobables. |
| [tests/acceptance/test_scenarios.py](../tests/acceptance/test_scenarios.py) | Ejecuta escenarios integrados con servicios controlados y ambas modalidades HTTP. |
| [tests/acceptance/test_python_lab.py](../tests/acceptance/test_python_lab.py) | Repite escenarios con supervisor operativo y comprueba reinicio/límites. |
| [tests/acceptance/helpers.py](../tests/acceptance/helpers.py) | Comparte clientes y utilidades necesarias para los escenarios. |
| [tests/acceptance/conftest.py](../tests/acceptance/conftest.py) | Prepara entornos, variantes y ciclo de ejecución de la aceptación. |
| [tests/acceptance/reporting.py](../tests/acceptance/reporting.py) | Reúne resultados, trazas y artefactos para generar el informe y manifiesto. |
| [tests/acceptance/test_reporting.py](../tests/acceptance/test_reporting.py) | Verifica que la evidencia incompleta no se publique como aceptación completa. |
| [evidence/python-lab-phase4](../evidence/python-lab-phase4) | Conserva el informe, hashes, correos y reportes de la aceptación de fase 4. |
| [evidence/objective-12](../evidence/objective-12) | Mantiene la evidencia anterior para comparación histórica. |
| [docs/phase5-validation.json](phase5-validation.json) | Documenta una validación desde clon limpio y las versiones usadas entonces. |
| [src/network_monitor/demo_command.py](../src/network_monitor/demo_command.py) | Permite demostrar el recorrido integrado, sin sustituir la aceptación completa. |

**Cómo explicarlo:** sigue el recorrido desde la entrada hasta el resultado: identifica
qué archivo recibe la petición, cuál ejecuta la operación, dónde se persiste y qué
prueba comprueba su comportamiento. La documentación no se ejecuta: describe esos componentes.
