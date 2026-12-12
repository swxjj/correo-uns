# Correo UNS · migración privada a Vercel

Esta variante conserva la interfaz y los archivos locales existentes. Ejecuta FastAPI directamente en Vercel, con PostgreSQL (por ejemplo Neon) y un bucket S3 privado (por ejemplo Cloudflare R2). No utiliza la PC ni un Quick Tunnel para servir el correo. Requiere exactamente dos cuentas institucionales autorizadas por configuración del servidor; no tiene registro público.

## Estado comprobado · 12 de diciembre de 2026

- Se ejecutó código Python **desde Vercel** contra `mail.alu.uns.edu.ar`: POP3 110/STARTTLS y SMTP 587/STARTTLS validaron certificado y nombre y negociaron TLS 1.3. SMTP anuncia autenticación. No se usaron contraseñas ni se enviaron mensajes en esa prueba.
- El usuario confirmó previamente envío y recepción reales por SMTP 587 desde la aplicación local. La cuenta propietaria ya inició sesión en producción y recibió tres mensajes nuevos mediante POP3. Falta completar las pruebas de la cuenta invitada y un envío cloud real mediante una acción explícita del titular.
- Se construyó y desplegó el backend Python de producción. Ante una configuración privada ausente o incompatible devuelve 503 y no ofrece login, archivo local alternativo ni acceso a mensajes.
- La lista privada de las dos cuentas y el origen de producción se configuraron en Vercel. No se incorporan cuentas reales al repositorio ni al manifiesto de despliegue.
- Neon y R2 reales pasaron la comprobación de conexión TLS, escritura/lectura cifrada e integridad. Se corrigió la compatibilidad con el pooler de Neon sin desactivar la verificación TLS.
- Se migraron 74 mensajes de los dos archivos (57 y 17). Se compararon todos los originales byte por byte y sus estados locales, se verificaron los UIDL y el aislamiento de cuentas, y se restauraron los respaldos remotos en archivos temporales locales. Los originales locales se conservan. Los respaldos previos y posteriores están en `output/pre-cloud-backups`, fuera de Git.
- Se corrigió `CORREO_ENCRYPTION_KEY` en Production y se redesplegó el backend. `https://correouns.vercel.app` responde 200 con el formulario de ingreso, cookies Secure/HttpOnly y respuestas sin caché. La API devuelve 401 sin sesión y rechaza origen externo y CSRF ausente con 403. La pantalla se comprobó con navegador real y no se encontraron errores de arranque en los logs del despliegue nuevo. El servicio ya no depende de una PC ni de un túnel.
- Cada titular ingresa su contraseña únicamente en HTTPS; las pruebas reales pendientes se realizan desde su propia sesión. No se debe generar ni reemplazar la clave de cifrado del archivo existente. Conservar una copia segura antes de eliminar el JSON administrativo local.
- Tras corregir las dos credenciales S3 en Production y redesplegar, se abrieron desde la sesión real de Chrome un mensaje de Entrada y su copia de Enviados, mostrando sus cuerpos correctamente. La comprobación no envió correo. Un aviso de actualización anterior puede permanecer hasta una nueva recepción; no implica un fallo nuevo de lectura.
- Se corrigió la interpretación de `POP3.list(numero)`: la biblioteca devuelve una línea `bytes`, no la tupla que devuelve `LIST` sin argumento. El simulador ahora reproduce ambos formatos y las pruebas rechazan tamaños o números inválidos antes de `RETR`. Después del despliegue se recibieron tres mensajes reales, con cero pendientes, sin error y sin borrar del servidor. El estado se comprobó tanto en PostgreSQL como en Chrome.
- Pasaron 264 pruebas y se omitieron tres en la ejecución completa con PostgreSQL temporal, incluidas las regresiones de migración, diagnóstico seguro y formato POP3 real. No se enviaron correos reales durante estas comprobaciones.

## Interfaz y PWA · 12 de diciembre de 2026

Se publicó una interfaz clásica renovada: lista y lectura en dos paneles en escritorio, navegación lateral accesible en el celular, vistas previas acotadas a 180 caracteres, filtros de no leídos/destacados, fechas breves y preferencias de lectura. Los avisos de recepción se pueden descartar y desaparecen al recuperarse la operación; los borradores muestran el guardado y conservan el texto ante errores. Se agregaron recordatorio de adjuntos y protección ante respuestas de navegación demoradas.

La PWA usa manifiesto, iconos PNG de 192/512 píxeles y un service worker cuyo caché se limita mediante una lista explícita de recursos públicos. Nunca almacena `/`, páginas autenticadas, CSRF, respuestas de `/api/`, originales ni adjuntos. Cada navegación obtiene su sesión desde el servidor; sin red muestra una página pública de desconexión. Las actualizaciones se aplican mediante una acción del usuario y se bloquean si el borrador tiene cambios pendientes. La sesión conserva sus límites de inactividad y duración máxima. Ver las instrucciones de instalación y los límites en [README.md](README.md).

Verificación: 266 pruebas aprobadas y tres omitidas con PostgreSQL temporal. Recorrido en navegador con ambas cuentas ficticias: lectura, enlaces aislados, filtros, estados, navegación rápida, borradores ante 503, adjuntos, envío SMTP simulado, actualización de PWA, desconexión, recuperación, cierre de sesión y aislamiento entre cuentas. Se revisaron anchos de 320, 390, 768, 1024 y 1440 píxeles. En producción se comprobaron la página de ingreso, los recursos, los PNG binarios, CSP, API cerrada sin sesión, registro del service worker y contenido exclusivo de caché pública; sin errores de consola ni de arranque. Chrome informó únicamente la restricción de instalación propia del contexto incógnito automatizado. La instalación del sistema en teléfonos físicos sigue siendo una prueba manual. No se enviaron correos reales en estas pruebas.

## Arquitectura y seguridad

PostgreSQL conserva configuración, índice, estados y referencias a originales. Configuración, contenido del índice y metadatos de mensajes se cifran con AES-GCM. Los originales `.eml` y fragmentos de adjuntos se cifran antes de subirlos a S3/R2 y se vinculan mediante contexto autenticado a cuenta y mensaje. El bucket debe permanecer privado, sin `r2.dev`, dominios públicos, ACL públicas ni enlaces permanentes públicos.

Los tokens de sesión son aleatorios y se guardan como hash. La contraseña institucional se conserva cifrada en la sesión remota, con vencimiento por inactividad de 30 minutos y un máximo de ocho horas. No aparece en cookies, respuestas, configuración, respaldos ni logs. Las filas vencidas se eliminan al procesar actividad posterior; no se promete borrado físico inmediato de snapshots del proveedor. El administrador del backend que controla claves y código puede descifrar los datos: no es cifrado de extremo a extremo.

Los tokens de proveedor y la clave de cifrado se configuran únicamente como secretos del entorno. La clave de cifrado debe respaldarse en un gestor de contraseñas separado del bucket y de la base de datos. Perderla hace irrecuperable el archivo cifrado; cambiarla sin una migración de claves invalida sesiones y originales existentes. No reemplazarla para resolver un error de inicio.

Se conservan TLS con validación de certificados/nombres, cookies Secure/HttpOnly/SameSite, CSRF, comprobación de origen/host, lectura saneada y aislamiento por cuenta en todas las consultas y descargas. Los puertos siguen siendo editables por cuenta; servidor, usuario y modo TLS no se pueden cambiar remotamente.

La coordinación de sesiones, límites de intentos y operaciones utiliza PostgreSQL. Los bloqueos se mantienen en transacciones dedicadas para funcionar con poolers y no dependen de memoria compartida. Un proceso nuevo no marca un envío ajeno como interrumpido; la recuperación ocurre solo después de adquirir el bloqueo de la cuenta. Un envío aceptado o incierto bloquea el borrador y nunca se reenvía automáticamente.

## Crear los recursos gratuitos

1. Crear un proyecto **Neon Free** y una base exclusiva para Correo UNS, preferentemente cerca de la región del backend. Copiar su cadena de conexión solo al panel de secretos. La aplicación exige verificación de certificado y nombre de PostgreSQL, incluso si la cadena entregada indica `sslmode=require`.
2. Crear un bucket **Cloudflare R2 Standard**, por ejemplo `correo-uns-private`, y mantener deshabilitado todo acceso público. Crear un token S3 restringido a ese bucket, con lectura/escritura y los permisos de listado/eliminación necesarios para mantenimiento. Revisar los términos de activación y facturación antes de habilitar el servicio.
3. En Vercel → proyecto `correo-uns-beta` → Settings → Environment Variables, configurar **Production**, sin copiar credenciales de producción al entorno Preview:

| Variable | Contenido |
|---|---|
| `CORREO_ORIGIN` | `https://correouns.vercel.app` (ya configurada) |
| `CORREO_ALLOWED_ACCOUNTS` | Las dos direcciones completas, separadas por coma (ya configurada privadamente) |
| `DATABASE_URL` | Cadena de conexión de Neon |
| `S3_ENDPOINT_URL` | Origen HTTPS del endpoint S3 de R2 |
| `S3_BUCKET` | Nombre del bucket privado |
| `S3_ACCESS_KEY_ID` | Identificador del token S3 |
| `S3_SECRET_ACCESS_KEY` | Secreto del token S3 |
| `CORREO_ENCRYPTION_KEY` | Clave aleatoria de 32 bytes en base64 URL-safe, conservando su padding |

Usar tipo Sensitive/encrypted cuando el panel lo permita. No escribir valores reales en `.env.example`, Git, capturas, issues o el chat. Para generar la clave **en tu propia terminal**, copiarla al panel y respaldarla en el gestor:

```powershell
.\.venv\Scripts\python.exe -c "import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
```

No son las contraseñas de correo de Barros o Gil: esas se introducen después en el formulario de la aplicación.

Los cupos publicados al preparar esta variante incluyen 1 GB de PostgreSQL por proyecto Neon Free y 10 GB-mes de R2 Standard, más límites de cómputo y operaciones. Revisar [Neon](https://neon.com/pricing) y [R2](https://developers.cloudflare.com/r2/pricing/), configurar alertas de consumo y comprobar el comportamiento al exceder cupos. La gratuidad no constituye garantía de disponibilidad ni de respaldo. El inventario local inicial de ambas cuentas fue de 74 mensajes y menos de 5 MB; los borradores y adjuntos posteriores también consumen espacio.

## Comprobar proveedores y migrar

Instalar las dependencias cloud en el entorno local:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-cloud.txt
.\.venv\Scripts\python.exe -m tools.cloud_admin check
```

La herramienta solicita los secretos ocultando la entrada y solo los mantiene en memoria del proceso; no los guarda en archivos. Obtiene las dos cuentas desde la configuración y lista de invitados locales. Verifica PostgreSQL y una escritura/lectura cifrada ficticia en el bucket, y elimina el objeto de prueba. No autentica correo ni envía mensajes.

Si la entrada interactiva presenta problemas, se puede usar un JSON privado fuera del repositorio, por ejemplo `%LOCALAPPDATA%\CorreoUNS-cloud\proveedores.json`, con los campos `DATABASE_URL`, `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` y `CORREO_ENCRYPTION_KEY` como cadenas de texto. La clave de cifrado debe ser exactamente la misma que en Production. No confundir las credenciales S3 con el API Token de Cloudflare.

```powershell
.\.venv\Scripts\python.exe -m tools.cloud_admin --secrets-json "$env:LOCALAPPDATA\CorreoUNS-cloud\proveedores.json" --no-prompt check
```

Este JSON contiene secretos sin cifrar: no adjuntarlo al chat ni subirlo a Git; eliminarlo al terminar, después de conservar la clave de cifrado en un gestor seguro. El argumento también se admite antes de `migrate` y `gc`. La herramienta no muestra los valores. Para compatibilidad con el pooler de Neon, el límite de consultas se configura dentro de cada transacción, sin parámetros de inicio no admitidos y manteniendo TLS con verificación completa.

Si el ingreso y el listado funcionan pero no se pueden abrir originales, comprobar también R2 desde Production: el índice pertenece a Neon y los originales pertenecen al bucket. Un `InvalidArgument` de R2 puede indicar credenciales S3 mal copiadas; una prueba local correcta no prueba que los secretos de Vercel coincidan. Copiar `S3_ACCESS_KEY_ID` y `S3_SECRET_ACCESS_KEY` del mismo par verificado (no el API Token), guardar como Secret de Production y redesplegar. No reemplazar la clave de cifrado para corregir un problema de credenciales S3. Los diagnósticos registran únicamente tipo de error, código de proveedor permitido y ubicaciones de código, nunca el mensaje bruto de la excepción, cuerpos ni credenciales.

Para inventariar un archivo sin cambios ni acceso a proveedores:

```powershell
.\.venv\Scripts\python.exe -m tools.cloud_migrate --archive "$env:LOCALAPPDATA\CorreoUNS"
.\.venv\Scripts\python.exe -m tools.users list --paths
```

Antes de importar, detener las instancias locales y mantener el acceso cloud deshabilitado para usuarios. Ejecutar una vez por cada carpeta de archivo (la del propietario y la ruta invitada que muestra el listado):

```powershell
.\.venv\Scripts\python.exe -m tools.cloud_admin migrate --archive "$env:LOCALAPPDATA\CorreoUNS" --apply
```

La importación rechaza archivos abiertos y cuentas no autorizadas, crea primero una copia ZIP consistente en `output/pre-cloud-backups`, conserva bytes de `.eml`, UIDL, estados, borradores y enviados, y no elimina archivos locales. Si se repite, omite originales idénticos y rechaza identificadores cuyo contenido remoto sea diferente. Las actualizaciones automáticas quedan apagadas al importar. Los envíos locales que figuraban en curso pasan a inciertos; no se transmiten.

La copia ZIP descargada o generada por la migración contiene correo legible: protegerla como archivo personal. La restauración cloud es administrativa; no hay restauración destructiva desde el navegador. Los respaldos remotos pueden restaurarse en el modo local existente.

## Desplegar y activar

```powershell
.\.venv\Scripts\python.exe -m tools.cloud_deployment
```

El manifiesto `output/cloud-files.json` y la carpeta `output/vercel-cloud` contienen exclusivamente código y dependencias permitidos. No publicar el repositorio completo, LOCALAPPDATA, `output` completo ni los respaldos.

La integración Vercel de Codex puede desplegar ese manifiesto al proyecto existente. Con Vercel CLI autenticado y la carpeta vinculada al mismo proyecto, también se puede usar `vercel deploy .\output\vercel-cloud --prod`. Un despliegue Preview debe usar proveedores de prueba propios y su origen exacto si se habilita login; no reutilizar sesiones o datos de producción para pruebas de vista previa.

Antes de asignar el dominio público: comprobar inicio con configuración real, API cerrada sin sesión, cookies/CSRF, lectura de ambos archivos importados, búsqueda, adjuntos, borradores, respaldo/restauración y aislamiento de cuentas. La prueba real de autenticación requiere que cada titular ingrese su contraseña en HTTPS. Ninguna prueba automática debe enviar correo real; un envío real se hace únicamente mediante Enviar ahora por decisión del usuario.

## Actualización, adjuntos y mantenimiento

Las descargas POP3 se procesan en lotes de hasta 20 mensajes y con presupuesto de tiempo por solicitud; no dependen de un hilo posterior a la respuesta HTTP. Los originales no se borran de la UNS. Un mensaje individual mayor a 25 MB detiene el lote con un aviso y permanece en el servidor. Los adjuntos de un borrador conservan el límite agregado de 25 MB y se suben cifrados en fragmentos de hasta 2 MiB para evitar el límite habitual de solicitud de Vercel. Lecturas y respaldos grandes usan respuestas en streaming.

La actualización automática funciona mientras la pestaña está visible y la sesión está vigente. No prolonga el vencimiento por inactividad. Con el navegador cerrado, el archivo ya recibido sigue disponible pero no se promete recepción periódica cada cinco minutos. Para eso se necesita un programador compatible con las cuotas elegidas y una política adicional de credenciales; no se incluye un cron gratuito ficticio ni una dependencia de tu PC.

Los objetos son inmutables para recuperar interrupciones sin pérdida de mensajes. Las versiones antiguas de borradores, fragmentos vencidos y subidas interrumpidas requieren mantenimiento para no agotar espacio. El recolector es administrativo y muestra un resumen por defecto:

```powershell
.\.venv\Scripts\python.exe -m tools.cloud_admin gc
.\.venv\Scripts\python.exe -m tools.cloud_admin gc --apply
```

`--apply` elimina únicamente objetos antiguos y no referenciados dentro de las cuentas autorizadas, con bloqueo por cuenta y al menos 24 horas de gracia. Protege originales confirmados y cargas vigentes; no borra mensajes de la UNS. Revisar primero la simulación y conservar respaldos. Nunca aplicar una regla de expiración indiscriminada a todo el bucket: borraría mensajes válidos.

## Verificación técnica reproducible

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Las pruebas no usan las cuentas reales. Algunas pruebas PostgreSQL son optativas y utilizan un clúster temporal solo en loopback. Cuando se dispone del runtime portable verificado:

```powershell
$env:CORREO_TEST_PG_BIN=(Resolve-Path output/postgres-runtime/pgsql/bin).Path
.\.venv\Scripts\python.exe -m pytest -q
```

El runtime de prueba no se incluye en el paquete ni se instala como servicio. Las pruebas comprueban SQL real, sesiones entre instancias, límites y bloqueos compartidos, cargas por fragmentos, privacidad, recuperación, respaldos e importación. La conectividad con Neon/R2 reales sigue siendo una verificación separada que se realiza después de aprovisionarlos.
