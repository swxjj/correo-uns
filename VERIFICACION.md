# Verificación de Correo UNS

## Backend cloud privado · 2026-12-04

La suite completa con PostgreSQL real dio **247 pruebas aprobadas y 3 omitidas**, por dependencias/plataformas ya documentadas. Después se ejecutaron las pruebas del recolector y la migración: **11 aprobadas** (incluye cuatro de migración ya presentes en la suite completa y siete nuevas de limpieza). Se mantiene la advertencia de deprecación del cliente Starlette. Compilación Python, sintaxis JavaScript y whitespace del diff comprobados.

La prueba de red se desplegó y ejecutó en una función Python de Vercel: `mail.alu.uns.edu.ar`, POP3 110 y SMTP 587 con STARTTLS, certificado y nombre verificados, TLS 1.3 y autenticación SMTP anunciada. No se usaron contraseñas ni se enviaron mensajes. La autenticación real de ambas cuentas desde Vercel sigue pendiente de sus titulares.

Se descargó el runtime portable PostgreSQL 17.12 del proveedor oficial EDB y se verificó su SHA-256 antes de ejecutarlo. Los clústeres de prueba fueron temporales, solo loopback, sin instalación de servicio ni datos reales. Se comprobaron SQL y transacciones reales: UIDL concurrente, respaldo consistente, bloqueos entre conexiones, liberación por pérdida de conexión, estado JSONB compartido, sesiones/CSRF/rate limits y recuperación de SMTP incierto con simulador. Los procesos auxiliares se cerraron al terminar.

Los flujos HTTP se probaron contra dos instancias de FastAPI con proveedores ficticios y con PostgreSQL real: login/bootstrap/logout, sesiones independientes del proceso, ausencia de credenciales en respuestas y respaldo, archivos cifrados, aislamiento de búsqueda/mensajes/adjuntos/estados, configuración por cuenta, bloqueo de borradores/envíos y recepción repetida sin duplicados. Se verificaron carga por fragmentos entre instancias, repetición de complete sin duplicación, descarga mayor a 4,5 MB en streaming y actualización automática sin prolongar una sesión inactiva.

En el navegador se completó una demostración cloud sin acceso a la UNS: ingreso ficticio, lectura con títulos/tablas/tildes, cambio de puerto y diagnóstico simulado, borrador con CCO, adjunto ficticio de 5 MB en tres fragmentos, envío explícito contra SMTP simulado, Enviados, descarga del ZIP y cierre de sesión. El respaldo se restauró en un archivo aislado: adjunto íntegro, contraseña ausente y mensaje enviado sin encabezado CCO. No hubo errores de consola.

La importación se probó preservando bytes, UIDL y estados, rechazando archivos abiertos, otra cuenta e identificadores remotos incompatibles, y repitiendo la operación sin duplicar. La limpieza administrativa se probó con período de gracia, referencias vigentes, cargas vencidas, otras cuentas, paginación incompleta y pérdida del bloqueo. No se ejecutaron importaciones ni eliminaciones contra proveedores reales.

Se preparó y desplegó un Preview del backend, sin datos ni secretos en el paquete: al faltar configuración privada devuelve 503 y no expone login ni correo. Las dos cuentas y el origen se configuraron como variables privadas de producción en el proyecto existente. El inventario de los archivos locales contabilizó 57 y 17 mensajes; no se modificaron ni subieron. Faltan aprovisionamiento/conexión de Neon y R2, su comprobación real, importación y activación pública final. Ver CLOUD.md.

## Puertos editables · 2026-12-03

Se ejecutaron **68 pruebas aprobadas** de cuentas, autenticación y API web. Se verificó que los puertos invitados persisten al volver a ingresar, que los cambios no modifican la otra cuenta, que servidores/usuarios/TLS siguen bloqueados y que los puertos inválidos se rechazan. Un cambio POP3 exige verificar nuevamente UIDL antes de activar descargas automáticas. Las contraseñas de sesión se mantienen únicamente en memoria para los puertos elegidos y no se reescriben secretos persistentes; corregir SMTP no habilita por sí solo el envío de una sesión que falló al ingresar.

En la demostración web se guardó SMTP 587 y se ejecutó la prueba SMTP contra el simulador, sin correo real. Se comprobaron campos de puerto editables, servidor de solo lectura y selector TLS deshabilitado. La aplicación local real se reinició para aplicar el cambio; no se cambió su puerto SMTP ni se autenticaron credenciales reales durante las pruebas.

## Lectura cómoda · primera etapa · 2026-11-02

Resultado: **149 pruebas aprobadas y 3 omitidas**, con la advertencia de Starlette ya documentada. Se verificaron estructura HTML uniforme, texto derivado cuando falta la alternativa de texto, preservación del texto original y de los parámetros de verificación, alternativas MIME sin duplicación, selección de raíz related y conservación de adjuntos. Si el HTML no contiene texto legible, se usa la alternativa de texto disponible. Contenido activo, CSS, recursos externos y controles del remitente no aparecen en el marcado del lector. La relectura vía API conserva bytes originales y estados leído/destacado/archivado.

En Chromium se comprobaron lectura cómoda, texto plano, revisión de un enlace sin navegar, tamaño de letra y estilos efectivos, así como presentación móvil a 390 px. La inspección de solicitudes del navegador solo mostró recursos de la propia aplicación. El correo real de Figma se reinterpretó localmente y se comprobó su integridad; no se visitaron sus enlaces ni se incorporó su contenido al repositorio.

El marco permite acceso de la interfaz del mismo origen para ajustar altura y manejar los botones, pero no permite scripts del mensaje. La política del documento bloquea scripts, imágenes, conexiones y formularios; solo se carga la hoja de estilos propia del lector. El HTML del remitente nunca aporta CSS, URLs navegables ni atributos de eventos al marco.

## Enlaces de verificación · 2026-11-01

Resultado: **141 pruebas aprobadas y 3 omitidas**, con la misma advertencia de deprecación de Starlette. Se agregaron 14 casos de extracción de enlaces: preservación exacta del token HTML y sus parámetros, entidades, deduplicación, texto plano, imágenes con texto alternativo, exclusión de recursos de seguimiento y rechazo de esquemas activos, rutas locales, credenciales embebidas, puertos inválidos y caracteres de control. La API se comprobó con un mensaje MIME de texto vacío y HTML.

Se verificó en navegador un correo ficticio: indicación de texto vacío, sección «Enlaces del mensaje», dominio visible y conservación de la sección al abrir el HTML aislado. La extracción del correo real aportado se comprobó localmente, sin visitar sus enlaces ni incluir el mensaje o sus tokens en el repositorio. No se consumió la verificación ni se enviaron mensajes.

## Cuentas invitadas · 0.4 · 2026-11-01

Resultado: **127 pruebas aprobadas y 3 omitidas**, con la advertencia de deprecación de Starlette ya documentada. Las nuevas pruebas usan únicamente identidades y contraseñas ficticias.

Se verificó aislamiento entre propietario e invitado en configuración, credenciales, listado, búsqueda, lectura, HTML, originales, adjuntos, estados, respuestas, borradores, envíos y respaldos. Conocer un identificador de la otra cuenta no permite acceder a su archivo; cambiar parámetros, encabezados o tokens tampoco cambia el usuario vinculado a la sesión.

Se ejercitaron logins, rutas y descargas concurrentes; se comprobó que UIDL, SMTP y sus contraseñas siempre usen el contexto correcto. Los límites de intentos y sesiones de un invitado no expulsan ni bloquean individualmente al propietario. El rechazo SMTP de una cuenta no deshabilita el envío de otra.

Se comprobaron cierre y vencimiento de sesión independientes, revocación sin borrar mensajes, pausa/reanudación de actualización automática de invitados, persistencia del archivo al reiniciar, bloqueo entre instancias y conservación del archivo invitado al restaurar un respaldo del propietario. La herramienta local de invitaciones se probó con alta, listado, revocación y entradas inválidas, sin modificar la configuración del propietario.

Se recorrió en navegador la demostración local de dos cuentas: el invitado y el propietario ingresaron sucesivamente, vieron su dirección en el encabezado y un mensaje diferente en cada buzón. Las cuentas ficticias de demostración y sus clientes de correo simulados no se habilitan en el modo real.

Se añadió la invitación real solicitada exclusivamente al archivo de acceso local, fuera del repositorio y de los paquetes. No se introdujo ni guardó su contraseña y **no se autenticó esa cuenta contra la UNS**. Esa prueba queda pendiente del ingreso del invitado en el formulario. La beta pública y su túnel se mantienen detenidos, según lo solicitado previamente; los procesos locales de demostración se cierran al terminar la verificación.

## Beta web de Windows · 0.3 · 2026-10-31

Resultado: **99 pruebas aprobadas, 3 omitidas** por dependencias específicas de macOS/keyring, y una advertencia de deprecación del cliente de pruebas de Starlette. Se verificaron también compilación Python, sintaxis de ambos scripts de navegador y ausencia de errores de whitespace en el diff.

Las nuevas comprobaciones cubren:

- Acceso privado a mensajes, originales, HTML, adjuntos, estado y respaldos; el token antiguo del modo local no permite omitir el login.
- Login de una sola cuenta, apellido/LU normalizados, rechazo de otras cuentas antes de contactar a la UNS y límite de intentos independiente de la cookie de preingreso.
- Autenticación POP3 y SMTP en paralelo con sockets TLS locales reales, sin RETR, MAIL ni DATA durante el login.
- POP3 fallido sin sesión; SMTP fallido con lectura y borradores pero sin envío.
- Cookies Secure/HttpOnly/SameSite, token CSRF único por sesión, comprobación de Origin y Host, rechazo de bootstrap reutilizado, vencimiento por inactividad y absoluto, revocación al cerrar sesión y reiniciar.
- Contraseña de login solo en memoria y conservación independiente de credenciales previamente guardadas en el almacén del sistema.
- Bloqueo remoto de cambios de cuenta/servidores, credenciales, restauración y cierre del proceso.
- Generación de un despliegue mínimo del proxy, validación de su destino y eliminación del index local que impediría reenviar la raíz al backend, conservando el enlace local de Vercel.

Se recorrió la demo web en Chromium: ingreso ficticio, lectura, descarga de adjunto, responder a todos, edición y guardado de borrador, envío contra simulador y cierre de sesión. Se inspeccionaron capturas del login a 1019 px y 390 px. No se enviaron correos reales.

Se creó y publicó el proyecto **correo-uns-beta** en Vercel con solo dos archivos de proxy, conectado mediante un Quick Tunnel al backend autenticado de Windows. Se comprobó desde **https://correo-uns-beta.vercel.app**: HTTP 200 del login, cookie de preingreso Secure/HttpOnly, instrucciones no-store, HTTP 401 para correo y respaldo sin sesión, y HTTP 403 ante origen externo o token CSRF ausente. Estas comprobaciones públicas no intentaron autenticar la cuenta real ni leer sus mensajes. La prueba real de ingreso queda a cargo del propietario mediante el formulario local o HTTPS.

Los errores de enrutamiento encontrados durante la publicación (prioridad de un index estático y coincidencia de la ruta raíz) se corrigieron antes de esta verificación. Los procesos reales del backend y túnel quedan ejecutándose para la beta; el servidor y el navegador de demostración se detienen al terminar. Ver **WEB-BETA.md** para las limitaciones del túnel temporal y su republicación después de cada reinicio.

## Primera versión local · 0.1

Fecha: **29 de octubre de 2026**. Entorno: **Windows, Python 3.11.9**.

Resultado final:

```text
58 passed, 1 warning in 31.58s
```

Además se comprobaron la compilación de los módulos Python y la sintaxis de `correo/static/app.js` con Node. La advertencia de pytest corresponde a una futura migración del cliente de pruebas de Starlette de httpx a httpx2; no produjo fallos.

## Pruebas automáticas

| Área | Comprobaciones |
|---|---|
| Recepción | UIDL repetido sin nuevas descargas, UIDL separado por cuenta, servidor sin UIDL, bloqueo de operaciones simultáneas y ausencia de `DELE`. |
| Interrupciones | Corte durante la descarga, corte antes de los metadatos y después de guardar metadatos pero antes de actualizar SQLite; recuperación y deduplicación al reiniciar. |
| Archivo | Reconstrucción del índice desde `.eml` y `.json`, conservación de leído/destacado/archivado y búsqueda con mayúsculas y tildes. |
| MIME y adjuntos | Asuntos y cuerpos internacionales, adjunto binario, mensaje `.eml` adjunto sin mezclar su cuerpo con el principal, nombres peligrosos de Windows y rutas de escape. |
| HTML | Eliminación de etiquetas y atributos activos, formularios, imágenes remotas, SVG y enlaces ejecutables; respuesta con política restrictiva y vista aislada. |
| TLS | Servidores locales con sockets reales para POP3 y SMTP, STARTTLS y TLS implícito; rechazo de certificado no confiable y de nombre incorrecto antes de transmitir las credenciales. |
| Diagnóstico | Autenticación SMTP rechazada, errores POP3 sin revelar respuestas sensibles y prueba SMTP que no ejecuta MAIL/RCPT/DATA. |
| Envío | CCO presente solo en el sobre, referencias de respuesta, copia aceptada en Enviados, rechazo de destinatario antes de DATA, rechazo definitivo de DATA y resultado incierto por desconexión real del socket. |
| Reintentos | Bloqueo de reenvíos del mismo borrador aceptado o incierto, estado incierto al reiniciar durante un envío y actualización automática con espera creciente ante fallos. |
| Secretos | Credencial ficticia guardada y recuperada mediante el Administrador de Windows y eliminada al terminar; alternativa solo en memoria; ausencia del secreto en configuración, ZIP y errores de validación. |
| Seguridad local | Bloqueo de Host externo, Origin externo o null, peticiones cross-site, token incorrecto y preflight externo; cabeceras contra caché y framing. |
| Respaldo | Copia consistente, restauración, conservación de los datos anteriores, metadatos intactos, desactivación de actualización automática y eliminación de credenciales al restaurar. |
| Restauración inválida | Rechazo de rutas de escape y respaldos incompletos sin modificar el archivo activo; exclusión de originales no confirmados de la copia. |
| Lanzamiento | Arranque HTTP con el lanzador real, rechazo de una segunda instancia en otro puerto sobre el mismo archivo y rechazo del puerto ocupado. Escucha observada únicamente en `127.0.0.1`. |

Los certificados de prueba son temporales y únicamente se confían dentro de las pruebas. El código de producción utiliza siempre `ssl.create_default_context()` con validación de certificado y nombre, sin excepciones para la UNS.

Las pruebas detectaron dos problemas específicos de Windows, corregidos y cubiertos: cierre explícito de conexiones SQLite antes de copiar/restaurar y lectura del archivo de bloqueo de una segunda instancia. También se corrigió que el cierre de un socket TLS fallido pudiera ocultar el error original de certificado.

## Recorrido en navegador

Se utilizó Chromium mediante Playwright CLI en **http://127.0.0.1:8876**, con la cabecera visible «DEMOSTRACIÓN · Sin correo real». Los clientes POP3 y SMTP se reemplazaron por simuladores sin acceso de red.

Se verificó manualmente mediante automatización de interfaz:

1. Abrir Entrada y leer un mensaje MIME ficticio con tildes y adjunto.
2. Abrir el HTML aislado: el script se mostró como texto inerte y la imagen remota no se cargó.
3. Responder a todos, editar el cuerpo, completar CCO y guardar el borrador.
4. Seleccionar y guardar un adjunto ficticio mediante el selector de archivos.
5. Presionar Enviar ahora contra el simulador y comprobar la aparición en Enviados con el aviso sobre aceptación SMTP.
6. Descargar el ZIP desde Respaldo y restauración, seleccionarlo, restaurarlo y comprobar la ruta de la carpeta anterior protegida.
7. Abrir Configuración y ejecutar por separado las pruebas POP3/UIDL y autenticación SMTP contra los simuladores.
8. Buscar `INSCRIPCIÓN` y encontrar el texto del mensaje restaurado.

Se inspeccionó visualmente la captura `output/playwright/lectura.png`. El único error de consola inicial fue la solicitud de `favicon.ico`, para la que se agregó una respuesta vacía. El navegador y los servidores de prueba se cerraron al terminar.

## Pendiente con la cuenta real de la UNS

No se introdujeron credenciales reales durante estas verificaciones, no se autenticó una cuenta universitaria y no se envió correo real.

Actualización de diagnóstico: se comprobó la conexión con los servidores reales configurados, **sin leer credenciales, iniciar sesión ni enviar mensajes**. POP3 (110/STARTTLS) y SMTP (25/STARTTLS) establecieron TLS y validaron sus certificados. Esta comprobación puntual no confirma la disponibilidad de la autenticación ni de UIDL. Puede repetirse con `python -m tools.probe_tls`.

Los errores de conexión ahora distinguen servicio y etapa (saludo, STARTTLS, USER, PASS o AUTH). SMTP muestra únicamente códigos numéricos permitidos; POP3 clasifica respuestas temporales o de buzón ocupado usando condiciones conocidas. No se copian respuestas del servidor a la interfaz o los registros. Ocho pruebas adicionales verifican estas distinciones y que no se expongan datos sensibles.

- Confirmar parámetros institucionales: [alu.uns.edu.ar](https://alu.uns.edu.ar/) devolvió 502 al consultarlo; no se pudo acceder al instructivo.
- Introducir las credenciales **en la aplicación local** y ejecutar ambos diagnósticos.
- Confirmar autenticación y disponibilidad de UIDL con la cuenta. STARTTLS, certificados y acceso a los puertos 110 y 25 se comprobaron sin autenticación, según la actualización anterior.
- Probar la primera descarga y, solo cuando el usuario lo decida expresamente en la interfaz, un envío real. Confirmar su entrega por un medio independiente: la respuesta SMTP solo confirma aceptación.
- Comprobar restricciones particulares de la UNS, como tamaños permitidos, cuotas o destinatarios admitidos. La aplicación nunca evita esas restricciones degradando TLS.

Los límites de esta versión están documentados en README.md, especialmente los 25 MB de adjuntos por borrador y los 64 MB por carga HTTP de respaldo.


## Port a macOS · 0.2

Comprobado el 29 de octubre de 2026 en macOS 26.6.2, Apple Silicon (arm64), con Python 3.12.14.

- Suite: **66 passed, 1 skipped, 1 warning**. Se omite la prueba exclusiva del Administrador de credenciales de Windows; la advertencia corresponde al cliente de pruebas de Starlette/httpx.
- Pruebas nuevas: ubicación de datos macOS/Windows, ciclo de contraseñas del backend nativo, alternativa en memoria, guardado/lectura/eliminación de una credencial ficticia del Llavero, cierre desde el menú sin interrumpir operaciones y reinicio inmediato en el mismo puerto.
- Aplicación autónoma construida con PyInstaller. Firma ad hoc validada con `codesign --verify --deep --strict`.
- El ZIP final se extrajo en Aplicaciones. Se comprobó sobre ese ejecutable: arranque, recursos HTML/JS/CSS, guardado de configuración y borradores, reinicio, recuperación de una credencial ficticia del Llavero, respaldo sin contraseñas y eliminación de la credencial de prueba.
- La interfaz del paquete se abrió en el navegador y mostró Configuración correctamente. El cierre del menú se verifica automáticamente; la inspección del menú nativo mediante accesibilidad no estuvo disponible.
- No se inició sesión en la UNS ni se envió correo real. Las pruebas POP3/SMTP usan servidores locales simulados con TLS.

La construcción se realiza en una carpeta temporal, antes de generar el ZIP, para evitar metadatos de carpetas sincronizadas que pueden interferir con la firma y el Llavero. La app debe moverse a Aplicaciones antes de usarla. El paquete arm64 no está notarizado por Apple y no se comprobó en Intel ni en versiones anteriores de macOS.


### Corrección de TLS y salida visible

- Se reprodujo un fallo local anterior a la conexión POP: faltaba `codex-rejected-cas.pem`, requerido por el módulo SSL de la distribución Python usada para empaquetar. La construcción incluye ahora ese recurso cuando el intérprete lo necesita, sin retirar su política de confianza.
- El contexto macOS carga los certificados incluidos y no depende de rutas de certificados o depuración TLS de otro entorno.
- Diagnósticos distinguen preparación de TLS, resolución del servidor, conexión, autenticación y UIDL. No muestran credenciales ni respuestas completas del servidor.
- Botón **Salir de Correo UNS** dentro de la interfaz, con CSRF y protección contra cierre durante operaciones. Verificado sobre la app empaquetada.
- Suite actualizada: **70 passed, 1 skipped, 1 warning**. Verificada la creación del contexto TLS sobre el paquete final con una conexión exclusivamente local.
- La app instalada completó conexión y negociación TLS POP contra el servidor configurado y llegó a la solicitud de contraseña. No se pudo completar la autenticación porque la contraseña de sesión no estaba disponible después del reinicio. No se descargaron ni enviaron mensajes.


### Confirmación de uso

El usuario confirmó que la aplicación recibe y envía correctamente. Queda consultar a la UNS por la entrega desde su servidor hacia Gmail; la aceptación SMTP y la entrega final son resultados distintos. Esta confirmación no sustituye un registro de entrega del servidor universitario.
