# Nodos del laboratorio escolar

[Inicio](../README.md) · [API](api.md)

Para preparar y realizar toda la presentación, consulta el
[flujo paso a paso del laboratorio](flujo-exposicion-laboratorio.md).

Cada computadora ejecuta su propio agente SNMP y se registra por nombre en el servidor.
Las direcciones se descubren al arrancar y se revisan periódicamente: no necesitas
conocer la IP de cada nodo ni editar código cuando cambias de salón.

## Por qué aparecían down

El laboratorio local escucha en loopback: una consulta dirigida a la IP de red no llega
a ese agente. Además, el registro manual propone el puerto estándar 161, mientras el
laboratorio usa 1161. Un timeout significa falta de respuesta SNMP, no necesariamente
que la computadora esté apagada. El nuevo nodo escucha en todas las interfaces por
omisión y registra el puerto que realmente usa. No cambia los servicios locales de
DNS, SMTP y FTP ni las restricciones del supervisor del laboratorio.

## Preparar la USB en casa

En una computadora con Internet, desde la raíz del proyecto:

```bash
scripts/preparar_usb.sh
```

Descarga wheels para Python 3.10 en Linux x86_64 y Windows AMD64, por separado para
incluir el binario de psutil de ambas plataformas. Comprueba la versión de Python del
salón; los nodos necesitan Python 3.10 o posterior, pero no pip, venv ni privilegios de
administrador. El servidor central conserva el requisito del proyecto: Python 3.11+.
Para otra versión o arquitectura, prepara los wheels correspondientes, por ejemplo:

```bash
scripts/preparar_usb.sh --python 3.12 --platform manylinux2014_aarch64
scripts/preparar_usb.sh --python 3.12 --platform macosx_11_0_arm64
```

`--platform` se puede repetir; `--output DIR` cambia el destino. Para el arranque
portátil coloca el resultado en `wheels/` dentro del proyecto. Copia a la USB el proyecto
completo con `src/`, `scripts/` y `wheels/`. Los wheels y `.nodo/` están ignorados por Git:
no basta con clonar el repositorio sin copiar también las dependencias descargadas.
Se admiten Linux con glibc (manylinux), Windows y macOS; musllinux no se selecciona.

## Preparar el servidor en el salón

Usa preferentemente una PC cableada del mismo laboratorio como servidor. Una laptop
conectada al Wi-Fi escolar suele quedar en otro segmento o con aislamiento entre clientes.
Instala y configura el servidor según la [guía de instalación](installation-and-usage.md).
En su `.env`, configura:

```dotenv
DNM_HOST=0.0.0.0
```

Arranca desde su entorno Python:

```bash
python -m network_monitor --env-file .env start
```

Obtén la IP del servidor con el comando correspondiente:

| Sistema | Comando |
| --- | --- |
| Linux | `hostname -I` |
| macOS (Wi-Fi habitual) | `ipconfig getifaddr en0` |
| Windows | `ipconfig` |

Selecciona la IPv4 de la interfaz conectada al salón. Desde otra PC abre
`http://IP_DEL_SERVIDOR:8080` para validar que el panel es accesible por red.
Si cambias el puerto HTTP, inclúyelo en `--server IP_DEL_SERVIDOR:PUERTO`.
El HTTP del proyecto no tiene autenticación: úsalo en la red del laboratorio.

## Arrancar cada nodo

Primero copia la carpeta de la USB al home del usuario. Algunas USB se montan con
`noexec`; aunque Python pueda leer el script, el sistema no permite cargar el `.so`
de psutil desde esa unidad. Desde la copia local:

```bash
python3 scripts/nodo.py --server IP_DEL_SERVIDOR --name pc01
```

En Windows, si el intérprete se llama `python`, usa ese comando. Asigna nombres distintos
como `pc01`, `pc02`, etc. Si omites `--name`, se genera `nodo-HOSTNAME-SUFIJO`, con el
hostname saneado y los últimos cuatro dígitos hexadecimales de `uuid.getnode()`.
El sufijo depende de la dirección de hardware y distingue equipos clonados con el
mismo hostname; conserva la misma identidad mientras esa dirección sea estable.

El arranque realiza estos pasos:

1. Comprueba Python y selecciona los wheels compatibles con versión, ABI, sistema y arquitectura.
2. Extrae las dependencias en `.nodo/PLATAFORMA-ARQUITECTURA-pyXY.tmp` y renombra al terminar.
   Un marcador `.complete` permite reutilizar la extracción en arranques posteriores.
3. Agrega las dependencias extraídas y `src/` a la ruta de importación, sin instalar paquetes.
4. Abre SNMP y expone métricas reales de interfaces mediante psutil; sysName identifica el nodo.
5. Usa un socket UDP conectado al servidor para que el sistema elija la interfaz local.
   Esta operación obtiene la IP sin enviar un datagrama.
6. Envía `POST /nodes` con nombre, IP y puerto SNMP. El servidor crea o actualiza por
   nombre y conserva el ID, el estado y el historial de incidentes.
7. Repite el registro cada 60 segundos para corregir cambios de DHCP. Si el servidor
   falla, reintenta tras 2, 4, 8 segundos y así hasta un máximo de 30 segundos.
   Anuncia el registro exitoso solo cuando cambia la IP.

Si el servidor cambia de IP, relanza los nodos con su nueva dirección. Si cambias los
wheels, elimina `.nodo/` con el nodo detenido para reconstruir la extracción.
Sin `wheels/`, el script también funciona si las dependencias ya están instaladas.

## Opciones

| Opción | Valor por defecto / efecto |
| --- | --- |
| `--server IP[:PUERTO]` | Opcional; puerto 8080. Acepta `http://` y `/` final. IPv6 entre corchetes al indicar puerto. |
| `--name NOMBRE` | Identidad estable generada por equipo; usa el mismo nombre después de un cambio de IP. |
| `--bind IP` | `0.0.0.0`, todas las interfaces IPv4. |
| `--port PUERTO` | 1161/UDP; admite 1–65535. |
| `--community TEXTO` | `monitorlab`; debe coincidir con `SNMP_COMMUNITY` del servidor. |
| `--refresh SEGUNDOS` | 60; rango 5–3600. Actualiza el registro, no ejecuta sondeos. |
| `--help` | Ayuda de argumentos. |

Sin `--server` inicia solo SNMP e imprime las IPv4 no loopback para el registro manual.
Con el proyecto instalado también puedes usar `python -m network_monitor.agent` o `dnm-nodo`.
Ctrl+C y SIGTERM cierran el registrador y el agente. Si el puerto está ocupado, el nodo
termina con código 1 e informa la dirección y el puerto que no pudo abrir.

## Verificar caída y recuperación

Desde el servidor, con su configuración y servicios activos:

```bash
scripts/snmp.sh --host IP_DEL_NODO --port 1161
scripts/monitor.sh --all
```

El nodo debe aparecer en el panel; el sondeo debe reportar `up` (o `abnormal` si una
interfaz habilitada está caída). El registro comienza en `unknown` y no dispara sondeos.
Para simular una caída, pulsa Ctrl+C en un nodo y ejecuta de nuevo `scripts/monitor.sh --all`:
tras el timeout aparecerá `down`, con incidente y notificación SMTP encolada. Relanza
el mismo comando del nodo y vuelve a monitorear: se conserva el ID y se registra
`recovered`. Revisa el panel y los correos; su entrega depende de la configuración SMTP.
El laboratorio integrado guarda correos locales, o puedes usar SMTP externo configurado.

## Diagnóstico

| Síntoma | Causa y acción |
| --- | --- |
| El panel no abre desde otra PC | Comprueba `DNM_HOST`, puerto HTTP, IP actual y conectividad entre segmentos; permite TCP del servidor en el firewall. |
| `Destination Host Unreachable` emitido por la propia IP | ARP sin respuesta: equipo apagado, IP cambiada o aislamiento de clientes. No es un firewall; confirma la IP y la conexión de ambos equipos. |
| El panel abre, pero SNMP expira | Comprueba el agente, comunidad y puerto registrado; permite UDP del nodo en el firewall y revisa el aislamiento de red. |
| Un nodo sustituye a otro | Comparten `--name`: usa un nombre distinto por PC. |
| Error de puerto ocupado | Detén el agente anterior o usa otro `--port`. |
| Faltan wheels compatibles | Ejecuta `scripts/preparar_usb.sh` para la versión y plataforma correctas y copia `wheels/`. |
| psutil no carga desde la USB | Copia el proyecto al home; revisa montaje `noexec` y compatibilidad del wheel. |
| Registro falla y reintenta | Comprueba IP/puerto del servidor y que responda HTTP; el agente sigue activo durante los reintentos. |
| Estado `unknown` tras registrarse | Solicita monitoreo: el refresco del registro no hace sondeos. |
| No llega el correo | Consulta las notificaciones y SMTP; con laboratorio local revisa `lab mail list`. |

## Plan B

Usa un switch propio con todas las PCs y el servidor conectados, con direcciones asignadas
por la red disponible. Si la infraestructura escolar impide conectar equipos, ejecuta
varios agentes en una sola PC con `--port` y `--name` distintos:

```bash
python3 scripts/nodo.py --server IP_DEL_SERVIDOR --name pc01 --port 1162
python3 scripts/nodo.py --server IP_DEL_SERVIDOR --name pc02 --port 1163
```

Cada agente se registra con su puerto; puedes detener uno para demostrar la caída sin
afectar a los demás. Esta alternativa demuestra concurrencia y monitoreo, aunque comparte
las métricas físicas del mismo equipo.
