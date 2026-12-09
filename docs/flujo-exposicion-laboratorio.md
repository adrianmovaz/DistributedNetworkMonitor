# Flujo de trabajo para la exposición en el laboratorio

[Inicio](../README.md) · [Nodos y USB](nodos.md) · [Detalle de escenarios](escenarios-exposicion.md)

Sigue este recorrido en orden: preparar el material en casa, conectar el servidor,
arrancar los nodos, comprobar el monitoreo y presentar los diez escenarios del proyecto.
Cada paso indica dónde ejecutarlo, qué debes observar y cuándo continuar.

La exposición combina dos demostraciones: las computadoras físicas del salón registradas
en tu panel y las pruebas reproducibles de concurrencia, protocolos y consistencia.
Los escenarios automáticos crean sus propios servicios y datos temporales; sus resultados
aparecen en informes HTML y no en la lista de dispositivos de tu panel habitual.

## 1. Antes de salir de casa

### Preparar el servidor central

1. Decide qué equipo será el servidor. Lo ideal es una computadora preparada de antemano,
   conectada por cable a la misma red que las PCs del salón. Si llevas una laptop,
   lleva adaptador Ethernet; el Wi-Fi escolar puede estar aislado de los equipos cableados.
2. En ese equipo, instala Python 3.11 o posterior y prepara el proyecto con Internet:

   ```bash
   python -m venv .venv
   ```

3. Activa el entorno según el sistema:

   | Sistema | Comando |
   | --- | --- |
   | Linux/macOS, Bash | `source .venv/bin/activate` |
   | Windows, PowerShell | `.\.venv\Scripts\Activate.ps1` |
   | Windows, cmd | `.venv\Scripts\activate.bat` |

4. Instala las dependencias del servidor y de las pruebas:

   ```bash
   python -m pip install -e ".[dev,lab]"
   python -m pip check
   python -m pytest -q tests/acceptance --evidence-dir data/evidence/ensayo
   ```

5. Confirma que las pruebas pasan y que `data/evidence/ensayo/evidence.json`
   contiene `status: passed`. Abre su `index.html` y conserva la carpeta como respaldo.
   Usa un directorio nuevo para cada ensayo.

**Antes de continuar:** el servidor debe poder arrancar y ejecutar escenarios sin
volver a descargar paquetes. El paquete de wheels del nodo no incluye todas las
herramientas del servidor ni pytest. Tampoco debes copiar `.venv` entre computadoras:
si el servidor será una PC de la escuela, prepara ese entorno en esa PC con anticipación.
Si eso no es posible, usa tu equipo ya preparado y conéctalo por cable al salón.

### Preparar la copia para los nodos

1. Averigua qué Python y sistema operativo tienen las PCs del salón. En cada nodo
   basta Python 3.10 o posterior; no hace falta instalar el proyecto ni crear un entorno.
2. En el equipo con Internet y Bash, desde la raíz del proyecto, descarga los wheels:

   ```bash
   scripts/preparar_usb.sh
   ```

   El valor predeterminado prepara Python 3.10 para Linux x86_64 y Windows AMD64.
   Si los nodos usan otra versión, indícala. Puedes repetir la descarga para las
   versiones que vayas a necesitar; los archivos se conservan en `wheels/`:

   ```bash
   scripts/preparar_usb.sh --python 3.12
   ```

   Para ARM o macOS consulta las etiquetas de ejemplo en [Nodos y USB](nodos.md).

3. Copia a la USB una carpeta `DistributedNetworkMonitor` que incluya `src/`,
   `scripts/` y `wheels/`. Para el servidor y la documentación lleva también
   `docs/`, `tests/`, `.env.example`, `pyproject.toml`, `README.md`, `LICENSE` y
   `PROYECTO FINAL.pdf`. El generador de informes lee el PDF para guardar su SHA-256;
   sin ese archivo no puede terminar el informe, aunque las pruebas hayan pasado.
4. Comprueba que `wheels/` contiene pysnmp, psutil, pyasn1 y python-dotenv para las
   plataformas preparadas. Git ignora esta carpeta: debes copiarla expresamente.
5. No repartas tu `.env` con credenciales de Gmail a los nodos. Tampoco necesitan
   `.venv`, `.git` ni el historial de `data/`.
6. Ensaya `python3 scripts/nodo.py --help` en una copia local con el Python del nodo.
   En Windows, usa `python` si ese es el nombre del intérprete.

Lleva la USB, cargador, cable de red, adaptadores necesarios y esta guía disponible
sin Internet. Si puedes, lleva un switch y cables como alternativa de conectividad.

## 2. Al llegar al laboratorio

1. Conecta el servidor y las PCs a la red cableada del mismo salón.
2. Enciende los equipos y evita que entren en suspensión durante la exposición.
3. Abre una terminal en cada nodo y comprueba:

   ```bash
   python3 --version
   ```

   En Windows puede ser `python --version`. Si no hay Python o es anterior a 3.10,
   usa otro equipo disponible; el arranque portátil evita instalar dependencias,
   pero necesita un intérprete Python compatible.

4. Asigna nombres por puesto y anótalos. Una posible distribución es:

   | Puesto | Función | Nombre del nodo |
   | --- | --- | --- |
   | Servidor | Panel, base, DNS, SMTP y FTP locales | Opcional: `pc10` |
   | PC de demostración | Nodo que detendrás y recuperarás | `pc01` |
   | Otras ocho PCs | Nodos que permanecerán activos | `pc02` a `pc09` |

   Con diez computadoras en total tienes un servidor y nueve nodos externos.
   Si necesitas mostrar diez dispositivos monitoreados, puedes añadir un agente
   en el servidor con otro puerto, como se indica más adelante. Si cuentas con diez
   nodos externos y un servidor adicional, usa `pc01` a `pc10` en los nodos.

5. Copia la carpeta de la USB al home del usuario de cada PC y abre una terminal
   **dentro de la copia local**. No ejecutes desde la USB: un montaje `noexec`
   puede impedir que se cargue el binario de psutil.
6. En el servidor, abre su copia preparada y activa su propio `.venv`.

**Antes de continuar:** todas las terminales deben estar en la raíz del proyecto,
donde se encuentran `src/` y `scripts/`. No arranques todavía los nodos.

## 3. Configurar y arrancar el servidor

### Crear una configuración para esta exposición

1. Copia `.env.example` como `.env.exposicion` con el explorador de archivos o con:

   ```bash
   cp .env.example .env.exposicion
   ```

   Hazlo solo la primera vez; si ya existe, edítalo sin reemplazar su contenido.
   En PowerShell el equivalente es `Copy-Item .env.example .env.exposicion`.

2. Abre `.env.exposicion` en un editor y ajusta estas líneas:

   ```dotenv
   DNM_HOST=0.0.0.0
   DNM_PORT=8080
   DNM_MODE=threaded
   DNM_DATABASE=data/exposicion/monitor.db
   DNM_REPORT_DIRECTORY=data/exposicion/reports
   DNM_LAB_DIRECTORY=data/exposicion/lab
   ```

3. Conserva los demás valores de `.env.example`: permiten usar DNS, SNMP, SMTP y
   FTP locales sin Internet. Mantén `SNMP_COMMUNITY=monitorlab`, igual que los nodos.
   `DNM_HOST` abre HTTP a la red; los destinos de protocolos del laboratorio deben
   conservar sus valores locales. Cada nodo registra su propia IP y puerto aparte.

4. Usa `.env.exposicion` en todos los comandos de operación de esta guía. Así el
   servidor, las consultas y el historial apuntan a la misma base. Estas rutas separan
   los datos de exposición del `data/monitor.db` habitual, pero no borran un ensayo
   anterior que ya haya usado `data/exposicion/`.
5. Comprueba que la terminal no tenga variables `DNM_*`, `DNS_*`, `SNMP_*`, `SMTP_*`
   o `FTP_*` exportadas con valores de otro ensayo. Tienen prioridad sobre el archivo:
   podrían cambiar la base, los puertos o el destino de los correos. Para este recorrido
   deben coincidir con la configuración local que acabas de preparar.

### Abrir las terminales del servidor

1. Deja la **terminal A** para el servidor. Con el entorno activado, ejecuta:

   ```bash
   python -m network_monitor --env-file .env.exposicion start
   ```

2. Espera el arranque de los servicios y HTTP. Deja esta terminal abierta.
3. Abre la **terminal B**, entra al mismo proyecto y activa también el entorno.
   Úsala para consultas, monitoreos y escenarios, sin detener la terminal A.
4. Comprueba los servicios locales:

   ```bash
   python -m network_monitor --env-file .env.exposicion doctor
   ```

Si aparece un puerto ocupado, comprueba si dejaste una instancia anterior abierta;
ciérrala ordenadamente antes de iniciar otra. No ejecutes dos servidores en el mismo puerto.

### Obtener la IP y probar el acceso desde otra PC

1. En el servidor, consulta la dirección de la interfaz del salón:

   | Sistema | Comando |
   | --- | --- |
   | Linux | `hostname -I` |
   | macOS | `ipconfig getifaddr en0` o consulta la interfaz Ethernet en los ajustes de Red |
   | Windows | `ipconfig` |

2. Anota esa IPv4 como `IP_DEL_SERVIDOR`. Si aparecen varias, elige la de la conexión
   al salón, no una VPN ni una interfaz virtual. En macOS `en0` puede corresponder
   al Wi-Fi; comprueba qué interfaz estás usando.
3. Desde el navegador de otra PC, abre:

   ```text
   http://IP_DEL_SERVIDOR:8080/health
   ```

4. Espera una respuesta JSON con `status: ok` y `mode: threaded`.
5. Abre `http://IP_DEL_SERVIDOR:8080` y confirma que carga el panel.

**Antes de continuar:** al menos una PC externa debe abrir el panel. En la barra del
navegador utiliza la IP real; `0.0.0.0` solo configura la escucha del servidor.
Si la red bloquea la comunicación, resuelve ese problema antes de distribuir comandos.

## 4. Arrancar y registrar las PCs

1. En `pc01`, desde la copia local, ejecuta este comando sustituyendo el marcador:

   ```bash
   python3 scripts/nodo.py --server IP_DEL_SERVIDOR --name pc01
   ```

2. Espera el mensaje de agente SNMP y después `Registrado ... (nuevo)` o
   `(actualizado)`. Deja esa terminal abierta.
3. En el panel, entra a **Dispositivos** y pulsa **Actualizar** si hace falta.
   Debe aparecer `pc01`, con su IP y puerto 1161. Al principio puede estar en `unknown`:
   todavía no has solicitado su primer monitoreo.
4. Repite el mismo comando en los demás equipos cambiando solo el nombre:

   ```bash
   python3 scripts/nodo.py --server IP_DEL_SERVIDOR --name pc02
   ```

   Continúa con `pc03`, `pc04` y los puestos restantes. Cada nombre debe ser distinto.
   No cambies `--port` entre PCs distintas: todas pueden usar 1161 en su propia IP.

5. Si necesitas que el servidor también aparezca como décimo nodo, abre una
   **terminal C** en ese equipo y ejecuta:

   ```bash
   python scripts/nodo.py --server IP_DEL_SERVIDOR --name pc10 --port 1162
   ```

   El laboratorio integrado ya usa 1161 en el servidor, por eso este agente usa 1162.
   Explica que ese décimo nodo comparte equipo físico con el servidor.

6. En la terminal B, comprueba un nodo. Toma su IP de la fila del panel:

   ```bash
   python -m network_monitor --env-file .env.exposicion snmp --host IP_DEL_NODO --port 1161
   ```

   Debes ver el nombre del sistema, ubicación, interfaces y contadores.

7. Solicita el primer monitoreo de todos:

   ```bash
   python -m network_monitor --env-file .env.exposicion monitor --all
   ```

8. Actualiza el panel. Los nodos que responden deben aparecer `up` o `abnormal` si
   alguna interfaz habilitada está caída. `abnormal` sí implica una respuesta SNMP;
   revisa su detalle. Un resultado `down` significa que la consulta agotó su espera.

**Antes de continuar:** identifica qué equipo corresponde a cada fila y confirma
que `pc01` responde. El monitoreo es a petición: el refresco periódico del nodo
actualiza su registro, pero no consulta SNMP ni cambia por sí solo su disponibilidad.

## 5. Mostrar el funcionamiento con los equipos físicos

Realiza este bloque antes de las pruebas automáticas para que el público vea el
recorrido completo sobre las computadoras del salón.

### Primera consulta y DNS de un nodo

1. Abre **Dispositivos** y señala nombre, IP, puerto y disponibilidad de `pc01`.
2. Pulsa **Monitorear** en su fila y después abre **Monitoreo** para enseñar la
   tarea, el resultado y las interfaces.
3. En **Dispositivos**, copia el nombre DNS publicado bajo ese nodo.
4. Abre **Consultas DNS**, pega ese nombre y consulta tipo **A**. La dirección
   devuelta debe coincidir con la IPv4 registrada. También puedes usar:

   ```bash
   python -m network_monitor --env-file .env.exposicion dns pc01.monitor.test --type A
   ```

   Si el panel muestra un nombre distinto por normalización o colisión, usa ese nombre.
   Un nodo con solo IPv4 no tiene por qué tener un registro AAAA.

### Caída de un nodo y continuidad de los demás

1. Muestra primero a `pc01` respondiendo.
2. En la terminal del nodo `pc01`, pulsa **Ctrl+C**. Mantén el servidor y los otros
   nodos encendidos; no desconectes la red del servidor.
3. En la terminal B, ejecuta de nuevo:

   ```bash
   python -m network_monitor --env-file .env.exposicion monitor --all
   ```

4. Espera el timeout SNMP y actualiza el panel. `pc01` debe quedar `down`; los demás
   deben seguir respondiendo. Es normal que el comando devuelva un código distinto
   de cero al detectar una caída o anomalía: revisa los resultados que sí se guardaron.
5. Abre **Incidentes** y muestra el evento de caída de `pc01`.
6. Abre **Notificaciones** y **Reportes**. Espera el procesamiento en segundo plano;
   no afirmes que una entrega terminó mientras siga pendiente.
7. Consulta los correos del laboratorio desde el servidor:

   ```bash
   python -m network_monitor --env-file .env.exposicion lab mail list
   python -m network_monitor --env-file .env.exposicion lab mail show ID_DEL_CORREO
   ```

   Sustituye `ID_DEL_CORREO` por uno que devuelva la lista. Los mensajes son locales,
   no correos de Gmail, con esta configuración.
8. Comprueba los reportes y el contenido FTP:

   ```bash
   python -m network_monitor --env-file .env.exposicion reports list
   python -m network_monitor --env-file .env.exposicion ftp list
   ```

   En el panel puedes descargar el reporte. `uploaded` indica que se releyó la copia
   FTP y se verificó su SHA-256.

### Recuperación conservando la identidad

1. En la misma PC detenida, relanza exactamente su comando:

   ```bash
   python3 scripts/nodo.py --server IP_DEL_SERVIDOR --name pc01
   ```

2. Espera `Registrado ... (actualizado)`. No crees otro dispositivo manualmente.
3. Vuelve a ejecutar `monitor --all` con `.env.exposicion` o pulsa **Monitorear** en
   la fila de `pc01`.
4. Muestra que vuelve a responder. Si el resultado es `up`, el historial incluye
   `recovered`. Si responde con una interfaz habilitada caída, el resultado y el nuevo
   incidente son `abnormal`: recuperó la respuesta SNMP, pero aún presenta una anomalía.
5. Comprueba la notificación y el reporte del incidente correspondiente. El ID del
   dispositivo se conserva mientras uses el mismo nombre y la misma base.

**Qué explicar:** “Registrar actualiza cómo localizar al equipo; monitorear consulta
su disponibilidad. Detener el agente provoca falta de respuesta SNMP. Al restaurarlo,
el siguiente sondeo registra su estado y conserva el historial anterior”.

## 6. Comprobar los escenarios del proyecto

En el servidor, con el entorno activado, usa las pruebas de aceptación directamente.
La [guía de escenarios](escenarios-exposicion.md) relaciona cada requisito con su
prueba y muestra cómo seleccionar DNS, SMTP, FTP, concurrencia o reinicio.

Para ejecutar todos y conservar un informe:

```bash
python -m pytest -q tests/acceptance --evidence-dir data/evidence/exposicion
```

El directorio debe ser nuevo. Abre su `index.html` y comprueba `status: passed` en
`evidence.json`. Son 40 casos de escenarios y cuatro comprobaciones operativas;
pytest también recoge las pruebas internas del generador de informes.

Los casos crean servicios en loopback, puertos libres y bases temporales. No consultan
las PCs registradas en el panel ni envían a Gmail. Se ejecutan secuencialmente y provocan
la concurrencia dentro de cada caso. Los archivos copiados a la evidencia se conservan;
las bases y servicios temporales no quedan disponibles como un segundo panel.

## 7. Cambiar también el panel real a select

Este bloque es opcional después de la comparación automática, para mostrar que las
PCs del salón pueden trabajar con ambas modalidades conservando sus dispositivos.

1. Deja los nodos activos y espera a que terminen las tareas que quieras enseñar.
2. En la terminal A del servidor, pulsa Ctrl+C y espera el cierre.
3. En `.env.exposicion`, cambia únicamente `DNM_MODE=select`. Conserva la base y las rutas.
4. Relanza en la terminal A:

   ```bash
   python -m network_monitor --env-file .env.exposicion start
   ```

5. Desde otra PC, abre `/health` y comprueba `mode: select`.
6. Abre el panel, confirma los mismos dispositivos y solicita otro monitoreo.
   Los nodos reintentan su registro mientras HTTP está detenido.
7. Si el modo no cambia, revisa si una variable `DNM_MODE` exportada en la terminal
   está teniendo prioridad sobre el archivo.

Si quieres demostrar persistencia manualmente, muestra el historial antes de detener
el servidor y el mismo historial después de relanzarlo. No cambies la ruta de la base.

## 8. Correo externo opcional

Para una exposición sin Internet, conserva el SMTP local de `.env.exposicion`.
Si necesitas correo externo, configura y prueba la cuenta previamente siguiendo
[instalación y uso](installation-and-usage.md#enviar-alertas-a-gmail).
La demo descrita allí envía correos y publica archivos en los destinos configurados.

## 9. Si algo falla durante la preparación

| Problema | Qué hacer antes de continuar |
| --- | --- |
| Otra PC no abre `/health` | Confirma IP, `DNM_HOST`, puerto y red cableada; revisa permiso TCP en el servidor. Prueba otra PC para separar un problema de equipo de uno de red. |
| `Destination Host Unreachable` | Revisa qué equipo emite el mensaje, la IP, máscara y ruta. En una red local puede deberse a ARP sin respuesta o aislamiento de clientes; el mensaje por sí solo no permite descartar un firewall ni fijar una causa. |
| El panel abre, pero un nodo queda `down` | Comprueba su terminal, IP/puerto registrados y comunidad; revisa permiso UDP en el nodo. Prueba una consulta SNMP directa. |
| El nodo anuncia reintentos | Confirma la IP/puerto del servidor y que HTTP esté activo. Mantén la terminal abierta; reintentará solo. |
| No hay Python o faltan wheels compatibles | Usa una PC compatible preparada o los wheels correctos. No dediques la exposición a descargar dependencias. |
| psutil falla al cargar desde USB | Copia al home y ejecuta allí; revisa que el wheel corresponda a su plataforma y Python. |
| Un equipo reemplaza a otro | Están usando el mismo `--name`. Relanza cada uno con su nombre asignado. |
| Aparecen filas de ensayos anteriores | Comprueba que usas la base de exposición. `--all` incluye esas filas; para una muestra concreta usa `monitor --device ID` con los IDs actuales. |
| No se ve una caída al detener un nodo | Solicita un nuevo monitoreo y espera el timeout; detenerlo no cambia el estado guardado instantáneamente. |
| No se ve recuperación al relanzarlo | Espera el registro y vuelve a monitorear. Comprueba el resultado: `up` genera `recovered` después de `down`; `abnormal` indica respuesta SNMP con una anomalía. El registro por sí solo no cambia la disponibilidad. |
| Un escenario automático falla | Lee el error y su informe; conserva la evidencia parcial y repite tras corregirlo. No lo presentes como aprobado. |
| La red escolar aísla equipos | Usa un switch con una red que les asigne direcciones. Un switch sin DHCP no asigna IP por sí solo; prepara router/DHCP si hace falta. |

Si la red impide usar nodos externos, puedes abrir varias terminales en un mismo
equipo y usar nombres y puertos diferentes, por ejemplo `pc01`/1162 y `pc02`/1163,
como explica [Nodos y USB](nodos.md#plan-b). Informa que son agentes en un mismo anfitrión;
conserva las pruebas automáticas para demostrar concurrencia y consistencia.

## 10. Cerrar y recoger el laboratorio

1. Conserva las capturas del panel y anota las carpetas de informes usadas.
2. Espera a que terminen las tareas y las entregas de correo/reporte que quieras conservar.
3. En cada nodo, pulsa Ctrl+C; incluye el agente opcional del servidor.
4. En la terminal A, pulsa Ctrl+C y espera el cierre de HTTP y de los servicios que
   ese arranque creó. Si había un laboratorio iniciado previamente y sigue activo,
   consulta y detén esa instancia:

   ```bash
   python -m network_monitor --env-file .env.exposicion lab status
   python -m network_monitor --env-file .env.exposicion lab stop
   ```

5. Con el servidor detenido, copia `data/exposicion/` y las carpetas pertinentes de
   `data/evidence/` a tu medio de respaldo. Así conservas base, reportes, EML e informes.
6. Cierra las terminales y recoge USB, cables y adaptadores. Si la escuela pide
   retirar las copias locales, hazlo después de comprobar tu respaldo.

## 11. Lista breve para llevar al salón

- [ ] Servidor con entorno propio y escenarios ensayados.
- [ ] USB con `src/`, `scripts/` y los wheels adecuados para los nodos.
- [ ] Proyecto copiado al home de cada PC; Python compatible confirmado.
- [ ] Servidor cableado y `.env.exposicion` con `DNM_HOST=0.0.0.0`.
- [ ] Terminal A con `start`; terminal B para operación; C solo para el nodo opcional.
- [ ] IP actual anotada; `/health` y panel accesibles desde otra PC.
- [ ] Nodos registrados con nombres distintos y primer monitoreo correcto.
- [ ] Caída y recuperación de `pc01`, incidente, correo y reporte mostrados.
- [ ] Pruebas de aceptación ejecutadas y su informe abierto.
- [ ] Evidencia respaldada y procesos cerrados antes de salir.
