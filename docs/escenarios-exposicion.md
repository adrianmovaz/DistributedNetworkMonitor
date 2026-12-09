# Pruebas por escenario

[Inicio](../README.md) · [Requisitos](requirements.md) · [Laboratorio con PCs](flujo-exposicion-laboratorio.md)

Las pruebas de aceptación comprueban los diez escenarios del proyecto en `threaded`
y `select`. Se ejecutan directamente con pytest; no requieren un lanzador adicional.

## Preparación

Con el entorno del servidor activado, instala las dependencias de desarrollo:

```bash
python -m pip install -e ".[dev,lab]"
python -m pip check
```

Los casos abren sockets locales y usan servicios, puertos y bases temporales. No necesitan
un servidor iniciado ni leen `.env`; no envían correos al SMTP externo configurado.
Los casos se ejecutan por separado y cada uno provoca la concurrencia que comprueba.

## Ejecutar un escenario

Por defecto, el archivo operativo ejecuta ambos modos con el supervisor del paquete:

```bash
python -m pytest -v tests/acceptance/test_python_lab.py -k test_07_dns_records_and_errors
```

Para incluir también las respuestas controladas, usa ambos archivos:

```bash
python -m pytest -v tests/acceptance/test_python_lab.py tests/acceptance/test_scenarios.py -k test_07_dns_records_and_errors
```

Sustituye el selector de `-k` por el de la tabla. No uses `--evidence-dir` para una
selección parcial: el informe de aceptación exige todos los escenarios.

| Escenario | Selector `-k` | Qué comprobar |
| --- | --- | --- |
| 1. Clientes simultáneos | `test_01_simultaneous_connections` | Diez conexiones concurrentes con respuestas correctas |
| 2. Conexión persistente | `test_02_persistent_connection` | Veinte solicitudes por conexión, sin reconectar |
| 3. Monitoreo simultáneo | `test_03_simultaneous_monitoring` | Cuatro registros lógicos consultados con operaciones SNMP solapadas |
| 4. Incidentes concurrentes | `test_04_concurrent_incidents` | Cuatro faltas de respuesta y cuatro incidentes únicos |
| 5. Correo SMTP | `test_05_smtp_notifications` | Avisos de falta de respuesta, retorno y reportes generados |
| 6. Integridad FTP | `test_06_ftp_report_integrity` | Reporte local, FTP y descarga HTTP con contenido idéntico |
| 7. DNS | `test_07_dns_records_and_errors` | A/AAAA/MX y errores según el entorno |
| 8. Desconexión HTTP | `test_08_disconnect_during_monitoring` | El monitoreo continúa y otros clientes reciben respuesta |
| 9. Consistencia compartida | `test_09_shared_state_consistency` | Diez escrituras repetidas producen una observación e incidente únicos |
| 10. Comparación de modos | `test_10_compare_modalities` | Tres muestras por modo con uno y diez clientes |
| Reinicio | `test_11_persistence_and_restart` | Persistencia de datos, correos y archivos; solo entorno operativo |
| Límites y cierre | `test_12_limits_and_cleanup` | Rechazo por límites y liberación de recursos; solo entorno operativo |

Cada prueba está parametrizada por modalidad. Para un caso exacto puedes usar su
identificador entre comillas, por ejemplo:

```bash
python -m pytest -v 'tests/acceptance/test_python_lab.py::test_07_dns_records_and_errors[select]'
```

## Generar un informe completo

```bash
python -m pytest -q tests/acceptance --evidence-dir data/evidence/entrega-nueva
```

En Bash también puedes usar `scripts/scenarios.sh --output data/evidence/entrega-nueva`.
El directorio debe ser nuevo. La aceptación exige 40 casos de escenarios y cuatro
comprobaciones de reinicio/límites; pytest recoge además pruebas internas del informe.

| Archivo | Uso |
| --- | --- |
| `index.html` | Tabla de resultados, comparación de modos y enlaces a artefactos |
| `evidence.json` | Cobertura, fases, observaciones, entorno y huellas del código |
| `manifest.json` | SHA-256 de los archivos conservados |
| Subdirectorios de cada caso | EML, sobres SMTP, reportes y registros copiados por las pruebas |

Comprueba `status: passed` en `evidence.json` y el código de salida del proceso.
Un caso omitido, fallido o con error al cerrar impide declarar aceptación completa.
Conserva toda la carpeta; las bases temporales de pytest no forman parte del respaldo.

## Interpretar los resultados

- Los cuatro dispositivos lógicos comparten un agente mediante un relay; la prueba
  verifica solapamiento del coordinador. Para demostrar PCs independientes usa la
  [guía del laboratorio](flujo-exposicion-laboratorio.md).
- El agente operativo usa métricas reales: puede responder `up` o `abnormal`. Tras
  `down`, un resultado `up` genera recuperación; `abnormal` registra la anomalía.
- El DNS operativo comprueba A/AAAA/MX, TCP, NXDOMAIN, NODATA y REFUSED. El entorno
  controlado añade SERVFAIL, timeout y recuperación por truncamiento.
- CPU e hilos corresponden al proceso HTTP y sus clientes. Los servicios del supervisor
  están en otro proceso. Compara modos dentro del mismo entorno; las muestras locales
  no determinan capacidad productiva.

Para mostrar el panel con los servicios configurados, usa la [demo](installation-and-usage.md#demo-y-validación).
Esa operación sí envía correos y publica archivos en los destinos configurados.
