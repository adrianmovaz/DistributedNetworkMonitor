# Resumen rápido del proyecto

Distributed Network Monitor integra **HTTP, DNS, SNMP, SMTP y FTP** para administrar
infraestructura desde un panel web en español. Los **14 objetivos del plan están completados**.

## Qué permite hacer

- Registrar dispositivos, solicitar monitoreo y consultar disponibilidad, resultados,
  incidentes, estadísticas y reportes.
- Resolver A/AAAA/MX y consultar sistema/interfaces/contadores mediante SNMP real.
- Guardar observaciones, tareas, incidentes y entregas en SQLite, con recuperación y reintentos.
- Notificar incidentes y reportes por SMTP; subir reportes por FTP pasivo y verificar SHA-256.
- Comparar HTTP con hilos bloqueantes y con sockets no bloqueantes/`select`.

HTTP y FTP utilizan sockets directos. Lock, semáforos, eventos, colas y transacciones
protegen la información compartida y limitan trabajo. El monitoreo es a petición;
los contadores son acumulados y un timeout indica falta de respuesta, no una caída física confirmada.

## Cómo ejecutarlo

Con Python 3.11+, crea un entorno con `python -m venv .venv` y actívalo. Desde el repositorio:

```bash
python -m pip install ".[lab]"
python -c "from pathlib import Path; p=Path('.env'); p.exists() or p.write_bytes(Path('.env.example').read_bytes())"
python -m network_monitor --env-file .env start
```

Abre <http://127.0.0.1:8080>. Para registrar el agente del laboratorio usa
`router.monitor.test` y puerto SNMP **1161**. Ctrl+C cierra HTTP y el laboratorio que creó
ese arranque; conserva uno que ya existía. El correo y los archivos FTP permanecen en
`data/lab/`. Para consultar correos usa `lab mail list` y `lab mail show ID`.

```bash
python -m network_monitor --env-file .env doctor --with-http
python -m network_monitor --env-file .env lab start
python -m network_monitor --env-file .env demo --mode select --serve
python -m network_monitor --env-file .env lab mail list
python -m network_monitor --env-file .env lab stop
```

La demo necesita servicios activos, envía correos y publica reportes en el FTP configurado.
Usa datos propios y un relay local para provocar/restablecer pérdida de paquetes SNMP.
La ruta principal usa Python; los scripts Bash son envoltorios opcionales.

## Qué se verificó

**384 pruebas automatizadas**, con **40 casos de escenarios** del PDF y **4 comprobaciones**
de persistencia/reinicio y límites/cierre. Se ejecutan ambos modos contra servicios controlados
y el supervisor Python operativo. Se comprobaron tráfico real, concurrencia, atomicidad, recuperación,
señales, correos, integridad FTP y automatización desde rutas con espacios.
La [evidencia de fase 4](../evidence/python-lab-phase4/index.html) incluye mensajes EML,
sobres, registros, archivos, hashes y métricas. La [evidencia histórica](../evidence/objective-12/index.html)
se conserva intacta. Para reproducir las pruebas instala `.[dev,lab]` y ejecuta `python -m pytest -q`.

El sistema está orientado a laboratorio: no incluye autenticación HTTP, TLS, monitoreo
periódico ni retención automática. La exposición individual se comprueba al preparar la
presentación. La plataforma validada y los límites se detallan en la guía de migración.

Consulta [instalación](installation-and-usage.md), [scripts](scripts.md),
[arquitectura](architecture.md), [protocolos](protocols.md) y
[requisitos/evidencias](requirements.md) para los detalles.

## Archivos y directorios relacionados

Este mapa conecta el documento con la implementación. Los directorios de ejecución
como `data/` se explican en el [mapa de exposición](expo.md#20-mapa-de-directorios-y-archivos-qué-va-en-cada-lugar-y-por-qué).

| Archivo o directorio | Relación y funcionamiento |
| --- | --- |
| [src/network_monitor/runtime.py](../src/network_monitor/runtime.py) | Conecta los componentes cuya capacidad se resume aquí. |
| [src/network_monitor/web](../src/network_monitor/web) | Implementa administración HTTP y panel. |
| [src/network_monitor/protocols](../src/network_monitor/protocols) | Implementa los clientes DNS, SNMP, SMTP y FTP; HTTP está en web/. |
| [src/network_monitor/storage](../src/network_monitor/storage) | Conserva resultados, incidentes y trabajos de entrega. |
| [src/network_monitor/demo_command.py](../src/network_monitor/demo_command.py) | Demuestra el recorrido integrado de disponibilidad, caída y recuperación. |
| [tests/acceptance](../tests/acceptance) | Ejecuta los escenarios que sustentan las capacidades de aceptación. |
| [docs/requirements.md](requirements.md) | Desglosa qué evidencia corresponde a cada requisito del resumen. |
| [evidence/python-lab-phase4](../evidence/python-lab-phase4) | Permite revisar el respaldo histórico de las comprobaciones resumidas. |

**Cómo explicarlo:** sigue el recorrido desde la entrada hasta el resultado: identifica
qué archivo recibe la petición, cuál ejecuta la operación, dónde se persiste y qué
prueba comprueba su comportamiento. La documentación no se ejecuta: describe esos componentes.
