## Correcciones de macOS

- Incluye la política de certificados requerida por la distribución Python al empaquetar, corrigiendo el fallo anterior a la conexión POP.
- Carga autónoma de certificados y diagnóstico por etapas.
- Botón para salir desde la interfaz sin depender del menú superior.

## 0.2 · macOS

- Aplicación autónoma para macOS, con apertura en navegador y menú ✉ UNS para abrir/salir.
- Contraseñas en el Llavero mediante el backend nativo, sin almacenamiento alternativo en archivos.
- Datos en Library/Application Support/CorreoUNS, lanzador .command y construcción reproducible del paquete.
- Compatibilidad del envío con campos CC/CCO vacíos en Python 3.12.

# Cambios

## 0.5 beta · backend cloud privado · 2026-12-04

- Variante explícita para Vercel, sin archivo local alternativo ni credenciales de Windows. Arranque cerrado si faltan recursos o secretos.
- PostgreSQL para configuración, índice y metadatos cifrados; S3/R2 para originales inmutables cifrados con AES-GCM y contexto por cuenta.
- Sesiones y límites compartidos entre instancias, credenciales de sesión cifradas con vencimiento, lista privada de exactamente dos cuentas y diagnóstico de login POP3/SMTP sin enviar.
- Operaciones coordinadas mediante bloqueos transaccionales, recepción por lotes sin DELE ni hilos posteriores a la respuesta, UIDL idempotente y recuperación conservadora de envíos inciertos.
- Adjuntos de hasta 25 MB mediante fragmentos cifrados de 2 MiB, reintentos sin duplicación y descargas grandes en streaming.
- Actualización mientras la pestaña está visible y la sesión vigente, sin prolongar la inactividad mediante consultas automáticas.
- Herramientas de diagnóstico privado, importación con copia previa y limpieza administrativa por simulación o aplicación explícita.
- Corrección de una carrera del modo local: el estado de actualización termina después de liberar el bloqueo de la operación.
- Prueba real de conectividad TLS desde Vercel y pruebas automáticas con PostgreSQL real y correo ficticio. Los proveedores y la autenticación real cloud quedan pendientes de configuración.

## Puertos editables en la beta · 2026-12-03

- Edición de puertos POP3 y SMTP por cuenta desde el modo web, con diagnósticos independientes y validación de rango.
- Servidores, usuarios, identidad y modo TLS siguen bloqueados en la API y la interfaz.
- Persistencia de puertos invitados al volver a ingresar, conservación de contraseñas de sesión en memoria y nueva verificación UIDL después de cambiar POP3.

## Lectura cómoda · primera etapa · 2026-11-02

- Lectura cómoda predeterminada y texto plano alternativo, con tipografía uniforme, estructura de párrafos, títulos, listas, citas y tablas desplazables.
- Enlaces dentro del mensaje con revisión del dominio y dirección completa antes de abrir o copiar. No se realizan visitas automáticas.
- Tamaño de letra recordado por navegador, navegación horizontal en pantallas pequeñas y supresión del contenido de scripts, estilos y formularios.
- Selección de alternativas MIME sin duplicación y selección de la raíz de multipart/related. Los correos ya guardados se reinterpretan sin modificar originales ni estados locales.
- La vista conserva aislamiento sin scripts ni recursos del remitente. Formato original e imágenes incrustadas quedan para una segunda etapa.

## Enlaces de mensajes · 2026-11-01

- Lista de enlaces HTTP/HTTPS fuera del HTML aislado, con dominio visible y apertura explícita en otra pestaña sin referer ni acceso a la ventana original.
- Corrección de mensajes con alternativa de texto vacía: se muestra la indicación para abrir HTML y sus enlaces.
- Los destinos de verificación se conservan sin visitarlos; scripts, imágenes remotas y navegación dentro del HTML siguen bloqueados.

## 0.4 beta · 2026-11-01

- Acceso por invitación local, sin registro público y sin incluir cuentas reales en el repositorio.
- Archivo, SQLite, credenciales en memoria, servicios POP3/SMTP y bloqueos independientes por cuenta.
- Contexto de usuario vinculado exclusivamente a la sesión validada, incluido en las operaciones asíncronas y los trabajadores de descarga.
- Separación de mensajes, adjuntos, búsqueda, borradores, enviados, estados y respaldos; el archivo existente del propietario conserva su ubicación.
- Revocación de invitados y cierre/vencimiento de sesiones sin afectar otras cuentas ni borrar mensajes.
- Actualizaciones automáticas de invitados pausadas cuando no hay sesiones activas.
- Límites de intentos y sesiones por cuenta, además de un límite general del servidor.
- Dirección activa visible en el encabezado; demostración de dos buzones ficticios y pruebas de acceso cruzado y concurrencia.

## 0.3 beta · 2026-10-31

- Login para la cuenta propietaria con apellido, LU y contraseña institucional.
- Comprobación paralela de autenticación POP3 y SMTP; lectura y borradores disponibles si falla solamente SMTP, con envío bloqueado.
- Cookies seguras, sesiones en memoria con vencimiento absoluto e inactividad, CSRF por sesión, límite global de intentos y cierre de sesión con revocación.
- Protección de todas las operaciones y archivos privados; administración de cuenta y restauraciones reservadas al modo local.
- Formulario de ingreso con el estilo clásico existente y controles de cierre de sesión y recuperación ante vencimiento.
- Supervisor de Windows que verifica el backend con login antes de abrir un túnel HTTPS y detiene ambos procesos conjuntamente.
- Despliegue mínimo de Vercel como proxy, sin incluir el código Python, credenciales, SQLite o mensajes.
- Demostración de login aislada, pruebas adicionales y documentación de operación de la beta.
- Se conservan los cambios del port de macOS incorporados desde GitHub; la beta remota se verifica primero en Windows.

## 0.1 · 2026-10-29

- Cliente personal local para Windows, con FastAPI, SQLite y HTML en español.
- Configuración de una cuenta POP3/SMTP, TLS obligatorio y contraseñas en el Administrador de credenciales de Windows o solo por sesión.
- Descarga incremental por UIDL sin borrado remoto, originales `.eml` y metadatos para recuperar el índice.
- Lectura MIME, HTML saneado y aislado, adjuntos seguros, búsqueda y estados locales.
- Borradores con adjuntos, respuestas con referencias, CCO en el sobre y archivo de enviados aceptados por SMTP.
- Tratamiento persistente de resultados inciertos de envío y bloqueo de reenvíos automáticos.
- Respaldo consistente y restauración con preservación de los datos anteriores.
- Lanzadores de Windows, dependencias verificadas, demostración aislada y paquete de distribución.
- Correcciones específicas de Windows para cierre de SQLite, bloqueo entre instancias y limpieza de sockets tras fallos TLS.
- Diagnóstico por servicio y etapa de conexión, códigos SMTP y clasificación segura de errores POP3.
- Sonda TLS sin lectura de credenciales, autenticación ni envío de mensajes.
- 58 pruebas automáticas con datos ficticios y servidores locales simulados.

El historial inicial se organizó por funcionalidades a partir de la primera versión ya implementada. Los commits registran esta incorporación al repositorio, sin reconstruir fechas anteriores.
