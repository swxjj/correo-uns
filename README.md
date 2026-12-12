# Correo UNS · versión 0.5 beta

## Variante cloud privada

Se agregó un backend para Vercel con PostgreSQL y originales cifrados en almacenamiento S3/R2 privado, conservando el modo local. Ver **[CLOUD.md](CLOUD.md)** para recursos, configuración privada, migración con respaldo y limitaciones. POP3 110 y SMTP 587 se comprobaron desde Vercel con TLS y sin credenciales. La beta está activa en https://correouns.vercel.app con Neon y R2; los archivos de las dos cuentas autorizadas se migraron con respaldo y verificación. No requiere mantener una PC encendida.

Aplicación personal para **Windows y macOS**, Python 3.11 o superior, FastAPI y SQLite. Se ejecuta en esta PC y abre una interfaz HTML sencilla en español, con barras grises y navegación de correo clásica. El modo local no requiere hosting ni servicios pagos. No tiene integración con Gmail ni funciones de IA.

## Interfaz y aplicación instalable

La interfaz conserva el estilo clásico, con lista y lectura en dos paneles en escritorio y navegación por carpetas en un menú lateral en el celular. Incluye vistas previas, fechas breves, filtros de no leídos/destacados, tamaño y modo de lectura recordados, avisos descartables, estados de guardado y recordatorio de adjuntos antes del envío. Las flechas recorren los mensajes de la lista; `/` lleva al buscador.

Para instalar la versión web, abrí **https://correouns.vercel.app**:

- **Android, Chrome:** elegí **Instalar aplicación** en el menú de la app o del navegador.
- **iPhone, Safari:** Compartir → Agregar a pantalla de inicio → Agregar.
- **Windows/macOS, Chrome o Edge:** usá la opción de instalación del navegador.

La PWA abre en una ventana propia, pero requiere Internet para leer, recibir y enviar. La sesión conserva su vencimiento normal y la recepción automática funciona mientras la app está visible y la sesión sigue vigente; no hay recepción en segundo plano con la app cerrada ni notificaciones push. Su caché contiene únicamente recursos públicos y una pantalla sin conexión: **no incluye correos, adjuntos, respuestas de la API, contraseñas ni páginas con tokens de sesión/CSRF**. Solo se recuerdan preferencias de lectura en el dispositivo. Las actualizaciones se aplican cuando elegís **Actualizar**, después de guardar el borrador.

La interfaz se comprobó con datos ficticios en navegador a 320, 390, 768, 1024 y 1440 píxeles, incluyendo borradores ante errores, adjuntos, envío simulado, funcionamiento sin conexión, cierre de sesión y aislamiento entre dos cuentas. La instalación nativa en teléfonos físicos queda como prueba manual; los navegadores automatizados usan un contexto incógnito que impide completar la instalación del sistema.

## Beta web con túnel (modo anterior)

La beta permite ingresar desde Internet mediante Vercel y un túnel HTTPS hacia la PC del propietario. Usa apellido, LU y contraseña institucional, verifica POP3 y SMTP sin enviar mensajes, y mantiene los archivos en Windows. Admite la cuenta propietaria y una lista local de invitados, con buzones, credenciales y sesiones aislados. El modo local y el port de macOS se conservan. Las invitaciones se administran con `python -m tools.users`; no hay registro público.

Consultá **[WEB-BETA.md](WEB-BETA.md)** para acceder, iniciar, detener y actualizar el túnel. La versión cloud actual se usa en **https://correouns.vercel.app**; esta guía describe el despliegue anterior con túnel. Vercel y Cloudflare intervienen en el transporte; no alojan el archivo SQLite ni los originales. El túnel temporal debe actualizarse en Vercel cada vez que se reinicia.

## Iniciar en macOS

**Port para macOS probado en Apple Silicon (arm64).** Conserva la interfaz en el navegador, guarda las contraseñas en el Llavero y los datos en `~/Library/Application Support/CorreoUNS`.

- **Desde este repositorio:** instalá Python 3.11 o superior y abrí **`Iniciar Correo.command`** con doble clic. Prepara el entorno y descarga las dependencias automáticamente la primera vez.
- **Aplicación autónoma:** se puede construir **Correo UNS.app**, que incluye Python y las dependencias y se abre con doble clic desde Aplicaciones. El código de construcción está incluido; el binario generado no forma parte del repositorio.

Para cerrar, usá **Salir de Correo UNS** dentro de la interfaz o el menú **✉ UNS** de la barra superior. Consultá [la guía de macOS](MACOS.md) para instalación, construcción, respaldos y compatibilidad. El paquete Intel debe construirse en un Mac Intel; no se verificó en esta entrega.

## Iniciar en Windows

En esta PC ya quedó preparado el entorno `.venv` del proyecto.

1. Abrí **`Iniciar Correo.cmd`** con doble clic.
2. Se abrirá el navegador en **http://127.0.0.1:8765**.
3. Mantené abierta la ventana de ejecución. Para detener la aplicación, presioná **Ctrl+C** en esa ventana. Cerrar la pestaña no detiene las actualizaciones.

En otra PC o después de extraer el paquete de distribución:

1. Instalá Python 3.11 o superior para Windows desde [python.org](https://www.python.org/downloads/windows/), con el lanzador `py`.
2. Extraé **toda** la carpeta de la aplicación.
3. Ejecutá **`Instalar.cmd`** una vez. Necesita Internet para descargar las bibliotecas gratuitas desde PyPI.
4. Ejecutá **`Iniciar Correo.cmd`**. Podés crear un acceso directo a ese archivo desde el Explorador de Windows.

No se requiere ejecutar como administrador. No hay un ejecutable `.exe` empaquetado para Windows en esta versión. Una segunda instancia se rechaza mediante el puerto y un bloqueo del archivo local. El modo local no debe publicarse en una red; para acceso remoto usá exclusivamente la beta con login descrita en WEB-BETA.md.

## Configurar la cuenta

Abrí **Configuración** y completá dirección, nombre visible y los usuarios de ambos servicios. Guardá la configuración **antes** de introducir las contraseñas. El usuario generalmente es la dirección completa, incluyendo `@alu.uns.edu.ar`.

Los valores iniciales son los proporcionados por el usuario:

| Servicio | Servidor | Puerto | Seguridad | Autenticación |
|---|---|---|---|---|
| POP3 | `mail.alu.uns.edu.ar` | 110 | STARTTLS obligatorio | Usuario y contraseña |
| SMTP | `mail.alu.uns.edu.ar` | 25 | STARTTLS obligatorio | Usuario y contraseña |

Se intentó consultar [la referencia institucional](https://alu.uns.edu.ar/) el **29 de octubre de 2026**: devolvió un error 502 y la búsqueda no encontró el instructivo. **Estos parámetros no fueron confirmados con la UNS.** Podés editar servidores, puertos y seleccionar STARTTLS o TLS implícito. No existe modo sin cifrado ni se desactiva la validación de certificados o nombres.

Introducí las contraseñas **solo en la aplicación local**, nunca en el chat. Hay campos separados para POP3 y SMTP. La casilla «Recordar contraseña en el almacén seguro del sistema» usa el Llavero de macOS o la API `CredWriteW` del Administrador de credenciales de Windows. Si no puede guardarse de esa manera, la aplicación informa que la contraseña queda solo en memoria hasta cerrar. Sin marcar la casilla se utiliza únicamente durante la sesión y se elimina una credencial persistente anterior para esa configuración. «Olvidar contraseña» la elimina de la sesión y del almacén seguro del sistema. Cambiar dirección, servidor, puerto, TLS o usuario requiere volver a introducir la credencial correspondiente.

Probá **POP3 y UIDL** y **autenticación SMTP** por separado. La prueba SMTP **no envía mensajes**. Si POP3 ofrece UIDL, podés activar la actualización automática: inicialmente cada cinco minutos, únicamente mientras el proceso está abierto. Los errores espacian los reintentos hasta una hora; nunca hay un segundo intento automático de envío.

Si no hay UIDL, se informa la limitación y se impiden todas las descargas y la activación automática. Esta versión no incorpora una estrategia alternativa que pueda producir duplicados.

## Uso breve

- **Recibir correo:** descarga solamente los UIDL nuevos de la cuenta. Muestra progreso, última actualización y errores. No ejecuta `DELE` y no borra nada del buzón de la UNS.
- **Bandeja de entrada:** abrí un asunto para leer. Podés destacar, marcar no leído o archivar. Estos estados son **locales** y no se sincronizan con la UNS ni con otros clientes.
- **Buscar:** busca por asunto, remitente o texto del cuerpo dentro de la carpeta seleccionada, sin distinguir mayúsculas, incluidas tildes.
- **Leer:** abre «Lectura cómoda» con formato uniforme para títulos, párrafos, listas, citas y tablas. Podés alternar con «Texto plano» y elegir tamaño de letra, recordado por navegador. Si el mensaje no trae texto, se genera a partir de su HTML saneado. Los enlaces del cuerpo y de «Enlaces del mensaje» muestran dominio y dirección completa para abrir o copiar con una acción explícita. El lector no visita enlaces automáticamente ni comprueba la legitimidad del sitio. Scripts, estilos del remitente, formularios e imágenes siguen bloqueados; las imágenes incrustadas se ofrecen como adjuntos. El formato original protegido queda para la segunda etapa. Los correos existentes se releen desde sus originales sin volver a descargarlos.
- **Adjuntos:** se descargan desde el navegador con nombres seguros y sin rutas elegidas por el mensaje. No se ejecutan ni se abren automáticamente desde la aplicación.
- **Redactar / responder / responder a todos:** admite Para, CC, CCO y adjuntos. Los borradores se guardan tras una pausa breve al escribir y también mediante «Guardar borrador». Las respuestas conservan `In-Reply-To` y `References` y excluyen tu dirección de los destinatarios de respuesta.
- **Enviar ahora:** es la única acción que transmite un mensaje. Guarda un `.eml` sin encabezado CCO para el envío y una copia en Enviados cuando SMTP confirma la aceptación. Los CCO se conservan únicamente como metadatos locales de la copia.
- **Enviados:** significa **aceptado por el servidor SMTP**, no entregado finalmente al destinatario.
- **Envíos pendientes:** registra rechazos y resultados inciertos. Una desconexión durante DATA se trata conservadoramente como incierta. El borrador de un envío aceptado o incierto queda bloqueado para evitar reenvíos accidentales. Verificá el resultado con el destinatario o la UNS antes de crear otro mensaje similar. No se reenvía automáticamente.

**Conservar los originales en esta PC no libera la cuota del buzón universitario.** El servidor sigue almacenando los mensajes.

## Datos, respaldo y restauración

Los datos reales se guardan en **`%LOCALAPPDATA%\CorreoUNS`** en Windows y **`~/Library/Application Support/CorreoUNS`** en macOS, separados del código:

```text
config.json                 Configuración sin contraseñas
sync.json                   Fecha de la última actualización correcta
index.sqlite3               Índice derivado y consultable
messages/<id>.eml           Original de cada mensaje / borrador / envío
messages/<id>.json          UIDL, cuenta, carpeta, estados y metadatos de recuperación
```

El archivo `<id>.json` es la marca de guardado durable: primero se escribe y sincroniza el `.eml`, luego el metadato y finalmente el índice. Los recibidos tienen un identificador determinista por cuenta y UIDL. Al reiniciar se reconstruyen las filas desde los pares `.eml`/`.json`, incluidos los estados locales. Una interrupción antes del metadato deja un archivo no confirmado que vuelve a descargarse sin duplicarse. Una interrupción durante un envío deja un estado incierto al reiniciar. No se debe editar esta carpeta durante la ejecución.

Desde **Respaldo y restauración**:

1. «Guardar copia de seguridad» crea un ZIP consistente usando el respaldo de SQLite y un bloqueo de las escrituras. Incluye configuración sin secretos y todos los pares de originales y metadatos confirmados.
2. Para restaurar, seleccioná un ZIP de esta aplicación y marcá la confirmación informativa. Antes de reemplazar se comprueban rutas, formato y pares de mensajes; se reconstruye el índice desde los originales.
3. La carpeta activa anterior se conserva completa junto a la carpeta de datos, con un nombre como **`CorreoUNS-anterior-20261029-…`**. La interfaz muestra su ruta.
4. Al restaurar se desactiva la actualización automática y se eliminan las credenciales asociadas a las configuraciones actual y restaurada. Volvé a introducirlas y probá las conexiones. El ZIP nunca contiene contraseñas.

El correo y las copias ZIP **no están cifrados**; dependen de la protección del usuario del equipo y del disco. Protegé los respaldos como protegerías tu correo. La aplicación no genera registros de cuerpos, adjuntos ni secretos; el registro de accesos HTTP está desactivado.

Para reconstruir manualmente un índice dañado: detené la aplicación, hacé una copia completa de la carpeta de datos y renombrá `index.sqlite3` a `index.sqlite3.anterior`. Volvé a iniciar. No borres los `.eml` ni los `.json`. Si la carpeta está dañada y la aplicación no inicia, preservala renombrándola con el programa cerrado; iniciá con una carpeta nueva y restaurá un respaldo válido.

## Límites de esta primera versión

- Una sola configuración de cuenta. Si la cambiás, el archivo anterior sigue siendo localmente visible; los UIDL se separan por dirección, servidor POP y usuario.
- Hasta **25 MB de adjuntos por borrador** y **64 MB por solicitud HTTP**, incluida la carga de un ZIP para restaurar. El ZIP se construye en memoria: esta versión está pensada para archivos personales pequeños. Para restaurar copias mayores será necesaria una ampliación del mecanismo de carga; conservá siempre sus originales.
- La búsqueda no indexa el contenido de los adjuntos. No hay filtros, carpetas remotas, sincronización IMAP, calendario, libreta de contactos, borrado remoto ni notificaciones con la aplicación cerrada.
- Se admiten caracteres internacionales en nombres, asuntos y cuerpos MIME. Las direcciones del sobre deben usar caracteres ASCII; no se implementó SMTPUTF8.
- El estado de Envíos pendientes es conservador: algunos fallos de DATA pueden marcarse inciertos aunque el mensaje no haya sido recibido. Esto evita duplicarlo por un reintento automático.
- Una aceptación SMTP seguida de un fallo de disco puede quedar incierta. Revisá el resultado antes de enviar otra copia. La aplicación no puede garantizar la entrega final.

## Pruebas sin cuenta real

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Las pruebas crean sus archivos temporales y sus propios certificados. Los servidores POP3 y SMTP simulados escuchan exclusivamente en loopback; no contactan a la UNS ni envían correo real. Incluyen una prueba con una credencial **ficticia** en el Administrador de Windows, que se elimina al terminar.

Para explorar una demostración aislada:

```powershell
.\.venv\Scripts\python.exe -m tools.demo
```

Abrí **http://127.0.0.1:8876**. La cabecera dice «DEMOSTRACIÓN · Sin correo real». Usa `output/demo-data`, reemplaza ambos clientes de correo por simuladores y no utiliza el Administrador de credenciales. No introduzcas credenciales reales allí. Detenela con Ctrl+C.

Consultá **`VERIFICACION.md`** para el resultado comprobado y lo pendiente con la UNS.
