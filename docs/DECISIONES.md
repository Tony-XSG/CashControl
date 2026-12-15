# Decisiones

Cada decisión que no viene escrita en la especificación se registra aquí (B1.2).

| Fecha | Decisión | Motivo |
|---|---|---|
| 2026-12-14 | El proyecto vive en `cash-bancos/CashControl`, el repositorio ya clonado de GitHub. No se ejecuta `git init`. | El repositorio ya existía con su rama `main`. Volver a inicializarlo no aporta nada. |
| 2026-12-14 | Las fases siguen la numeración que indica la persona (Fase 0, 1, ...). | La sección C no se recibió completa; se trabaja con lo que la persona envía en cada fase. |
| 2026-12-14 | SECRET_KEY es obligatoria en todos los entornos, con al menos 32 caracteres. En producción además se rechaza el valor de ejemplo de `.env.example`. | B10.10 la declara obligatoria; exigirla también en desarrollo es la opción más segura. |
| 2026-12-14 | `ENTORNO` acepta solo `desarrollo` o `produccion`. | La especificación solo menciona producción; un valor restringido evita errores de escritura. |
| 2026-12-14 | `APP_TIMEZONE` tiene `UTC` por defecto y se valida contra la base IANA. | La especificación no fija la zona. Debe ajustarse en `.env` a la zona de tesorería. |
| 2026-12-14 | Se agrega `tzdata` a las dependencias. | Windows no trae la base de zonas horarias y `zoneinfo` la necesita para `APP_TIMEZONE`. |
| 2026-12-14 | Se agrega `httpx2` junto a `httpx`. | Starlette 1.10 (usado por FastAPI 0.168) usa `httpx2` en su cliente de pruebas y marca `httpx` como obsoleto. Ambos se instalan para cumplir la lista pedida sin avisos. |
| 2026-12-14 | La convención de nombres de índices y restricciones acorta los nombres a 30 caracteres con un sufijo hash estable. | B4.9 limita los identificadores a 30 caracteres; los nombres automáticos podían superarlo. |
| 2026-12-14 | Sin `/docs` ni `/openapi.json` de FastAPI. | La documentación interactiva carga recursos de un CDN, lo que choca con B3 y la CSP de B10.6. |
| 2026-12-14 | Configuración de ruff en `ruff.toml` (archivo no listado en B5). | ruff necesita un archivo de configuración y B5 no incluye `pyproject.toml`. |
| 2026-12-14 | HTMX y Pico se descargaron del registro oficial de npm (paquetes `htmx.org` y `@picocss/pico`). | Son los paquetes publicados por sus autores; npm publica la suma de integridad para verificarlos. |
| 2026-12-14 | `requirements.lock` se genera en Windows, en el equipo de la persona. | Es donde corre la aplicación hoy. En la fase de Docker se revisará el lock para Linux (por ejemplo `uvloop`). |
| 2026-12-14 | La prueba de llaves foráneas usa `PRAGMA foreign_keys` como consulta de diagnóstico. | Solo existe en pruebas y solo en SQLite; la aplicación no ejecuta SQL crudo salvo el PRAGMA exigido por B4.12. |
| 2026-12-14 | En Windows se usa Python 3.13 y el comando python en lugar del lanzador py. La prueba que lanza un subproceso fija UTF-8 (PYTHONIOENCODING y encoding). | El equipo no tiene el lanzador py ni Python 3.12; 3.13 cumple "3.12 o superior". Windows usa cp1252 por defecto en las tuberías y alteraba los acentos del mensaje. |
| 2026-12-14 | Todas las fechas y horas usan el tipo `FechaHoraUTC`: DateTime sin zona en la base, siempre convertido a UTC al guardar y marcado como UTC al leer. Rechaza fechas sin zona. | B4.2 exige UTC y no todos los motores guardan la zona horaria igual. |
| 2026-12-14 | `sesiones` usa `creada_en` y `auditoria` usa `ocurrido_en` como fecha de creación, sin una columna `creado_en` adicional. | B6 ya define esas columnas para la misma función; duplicarlas no aporta. |
| 2026-12-14 | `carga_rechazos.fila_archivo` admite nulo. | Hay errores que no son de una fila, como no encontrar los encabezados. |
| 2026-12-14 | Los campos del banco en `movimientos` (trc_number, account_number, reference, etc.) admiten nulo. | B11.2 solo exige Post Date y Amount; los demás pueden faltar en el archivo. |
| 2026-12-14 | Las restricciones CHECK usan la convención `ck_<tabla>_<nombre>`; los demás nombres se acortan con hash. La prueba P23 verifica que ninguno pase de 30 caracteres. | SQLAlchemy solo aplica la convención a una CHECK con nombre explícito si la plantilla incluye `constraint_name`. |
| 2026-12-14 | Las llaves foráneas no tienen ON DELETE. | B6 no lo pide; las eliminaciones son lógicas y el reemplazo del histórico borrará en orden dentro de su transacción. |
| 2026-12-14 | Los valores por defecto (booleanos, contadores, moneda USD) se asignan desde el ORM, no como DEFAULT de la base. | Toda escritura pasa por SQLAlchemy (B4.1) y así no dependen de la sintaxis de cada motor. |
| 2026-12-14 | Sembrar roles y permisos no deja fila de auditoría. Cada valor de catálogo sembrado sí deja `CATALOGO_CREAR`, y `crear_admin` deja `USUARIO_CREAR`. | B13 no define una acción para roles o permisos y no se inventan acciones nuevas. |
| 2026-12-14 | La semilla de roles deja la matriz exacta de B9: si encuentra permisos de más o de menos en esos tres roles, los corrige. | El criterio de aceptación pide la matriz exacta. |
| 2026-12-14 | Los catálogos se comparan sin distinguir mayúsculas y conservan la primera grafía; `orden` toma la posición en la guía. | B12 prohíbe duplicados ignorando mayúsculas; el orden de la guía es el más natural. |
| 2026-12-14 | En la hoja CC, para `cat_referencia_adicional` solo se leen filas con Post Date o Amount. | B7 indica ignorar los totales y notas debajo de los datos. |
| 2026-12-14 | Los cuatro valores de `cat_next_action` se escriben en el código. | B7 los transcribe; no contienen nombres de personas. |
| 2026-12-14 | `seeds/passwords_comunes.txt` toma las primeras 1000 entradas de SecLists 10k-most-common (licencia MIT). | Es la lista pública más usada para este fin. Ninguna tiene 12 caracteres, así que la regla de longitud ya las excluye, pero la verificación se mantiene como pide B10.1. |
| 2026-12-14 | Se crean ya `app/security/passwords.py`, `app/services/usuarios_service.py` y un `auditoria_service.registrar` básico. | `crear_admin` necesita la política de contraseñas, el alta de usuarios y su auditoría. El resto de esos módulos va en la fase de seguridad. |
| 2026-12-14 | El correo se valida con un patrón simple (texto@dominio.ext) sin paquetes extra. | No se pide validar la entrega del correo y así no se agregan dependencias. |
| 2026-12-14 | La regla N818 de ruff (sufijo `Error` en inglés) se desactiva. | Los identificadores van en español (B1.4), por ejemplo `ErrorGuia`. |
| 2026-12-14 | Los scripts se ejecutan como módulos: `python -m scripts.crear_admin`. | Así importan `app` y `seeds` sin modificar `sys.path`. |
| 2026-12-15 | `cat_lob` se siembra desde `seeds/cat_lob.txt` (58 valores distintos que entregó la persona) y ya no desde la hoja Catalogos. | La persona actualizó el catálogo: su lista traía 65 líneas con 7 repetidas. B7 decía tomarlo de la guía; la lista de la persona manda. |
| 2026-12-15 | La siembra normal nunca desactiva valores. `--depurar-lob` desactiva, sin borrar y con auditoría `CATALOGO_DESACTIVAR`, las LoB activas que no estén en `seeds/cat_lob.txt`. | Se pueden agregar LoB nuevas después; desactivarlas en cada siembra sería un error. La depuración se ejecuta a propósito. |
| 2026-12-15 | Referencias adicionales del mes: el administrador elige un mes y el sistema crea «LoB MM-AA», con su periodo AAAA-MM, para cada LoB activa. Se construye en la fase de la pantalla de Catálogos. Los 17 valores de la guía se siguen sembrando. | Decisión de la persona (2026-12-15). La carga histórica necesita los 17 valores existentes (P04). |
| 2026-12-15 | El formulario de inicio de sesión usa un token CSRF previo guardado en una cookie HttpOnly y SameSite Strict (doble envío). | B10.5 exige CSRF en todo POST y antes de iniciar sesión todavía no hay sesión. |
| 2026-12-15 | Tras cambiar la contraseña se revocan todas las sesiones y se abre una nueva para quien la cambió. | B10.4 pide revocarlas todas; abrir una nueva evita sacar al usuario justo después del cambio. |
| 2026-12-15 | LOGIN_FAIL no guarda el nombre de usuario intentado cuando no existe. | A veces se escribe la contraseña en el campo de usuario; B13 prohíbe guardar contraseñas. |
| 2026-12-15 | El bloqueo reinicia el contador de intentos al activarse; durante el bloqueo, incluso la contraseña correcta recibe el mensaje único. | B10.2: 15 minutos tras 5 fallos, sin revelar el estado de la cuenta. |
| 2026-12-15 | Los límites por minuto (10 inicios de sesión por IP, 120 peticiones por IP, 10 subidas por usuario) se guardan en memoria del proceso. Los archivos estáticos no cuentan para el límite general. | Sin dependencias extra. Con varios procesos de uvicorn cada uno lleva su cuenta; se revisará en la fase de Docker. |
| 2026-12-15 | Las rutas se recorren con `fastapi.routing.iter_route_contexts`. | FastAPI 0.168 incluye los routers de forma diferida y `app.routes` ya no lista sus rutas; es la forma que indica su guía de actualización. |
| 2026-12-15 | Se verifica al arrancar que toda ruta declare `requiere_permiso` o `ruta_publica`; si no, la aplicación no arranca. Solo `/login` y `/salud` son públicas. | B9: por defecto se deniega. |
| 2026-12-15 | El administrador también confirma con su contraseña al activar un usuario, no solo al desactivarlo. | B10.14 nombra desactivar; pedirla también al activar es la opción más segura. |
| 2026-12-15 | Cerrar las sesiones de otro usuario se audita como USUARIO_EDITAR con detalle, y cerrar una sesión propia desde Mi cuenta como LOGOUT. | B13 no tiene una acción específica y no se inventan acciones. |
| 2026-12-15 | El último administrador se cuenta por permiso (`usuarios.administrar`), no por nombre de rol. | B9 pide verificar permisos y no nombres de rol. |
| 2026-12-15 | La página de inicio (`/`) muestra solo un saludo hasta la fase del tablero. | Tras iniciar sesión hace falta una página de destino; el tablero de B12 llega con los registros. |
| 2026-12-15 | Las páginas usan rutas relativas para los archivos estáticos. | Detrás de Caddy con HTTPS, una URL absoluta con http rompería la CSP. |
| 2026-12-15 | Módulos nuevos no listados en B5: `app/reloj.py` (reloj inyectable de B15), `app/logs.py` (B10.11), `app/plantillas.py` (Jinja2 con autoescape) y `app/security/entradas.py` (validación de B10.7). | Una responsabilidad por módulo (B1.5). |
| 2026-12-15 | Las horas en Mi cuenta y Usuarios se muestran en UTC. | Mostrar la hora local se resolverá con APP_TIMEZONE en la fase de pantallas de registros, sin inventar ahora un formato. |
| 2026-12-15 | «Cuando ENTORNO es local» se interpreta como `ENTORNO=desarrollo`. | La configuración solo admite desarrollo y producción; desarrollo es el entorno local. |
| 2026-12-15 | Los umbrales de días se convierten en fechas límite de post_date calculadas en Python (hoy en APP_TIMEZONE menos N días) y se pasan como parámetros SQL. | B4.8: nada de funciones de fecha propias de un motor; así la misma consulta sirve en SQLite, PostgreSQL, SQL Server y Oracle. |
| 2026-12-15 | Seguimiento vencido compara el último comentario con el inicio del día (hoy − DIAS_SEGUIMIENTO_MAX) en APP_TIMEZONE. | B8.1 habla de días; contar desde el inicio del día evita que el resultado cambie según la hora. |
| 2026-12-15 | Las bandas usan límites inclusivos: 0-30, 31-60, 61-90, 91-180, 181-365, 366-730 (1 año), 731-1095 (2 años), 1096-1460 (3 años) y más de 1460. | Transcripción de B8.1; P01 prueba cada límite. |
| 2026-12-15 | Los valores inválidos en la URL de Registros se ignoran en lugar de dar error. | Una URL guardada o editada a mano no debe romper la pantalla; nunca llegan al SQL sin validar. |
| 2026-12-15 | La columna ID muestra el id del movimiento; si está dividido se agrega el número de parte (por ejemplo 15.2). | El usuario busca movimientos; la parte distingue cada asignación. |
| 2026-12-15 | «Última modificación» sale del registro de auditoría más reciente del movimiento. | Es la única fuente con quién y cuándo para cualquier cambio (B13). |
| 2026-12-15 | Las listas del Tablero solo muestran auditoría con movimiento, sin IP, 10 filas cada una. | B12 habla de actividad sobre registros; la IP no aporta y es un dato personal. |
| 2026-12-15 | Las horas se muestran en APP_TIMEZONE (revisa la decisión anterior de mostrarlas en UTC). | Ya existe el filtro `hora_local`; se guardan siempre en UTC. |
| 2026-12-15 | El enlace «Inicio» de la barra se llama «Tablero». | Es el nombre de la pantalla en B12. |
| 2026-12-15 | Los datos demo no generan auditoría y se marcan con hash_clave «DEMO-…»; `--reemplazar` solo borra esos. | Son datos sintéticos de prueba; así nunca se mezclan con cambios reales ni se borran registros reales. |
| 2026-12-15 | P25 inserta 100 000 asignaciones en SQLite y exige menos de 2 s por página de 50 con filtros típicos. Lleva la marca `rendimiento` para poder omitirla. | Primera versión de P25 pedida en la fase; tarda unos segundos. |
| 2026-12-15 | P02 queda como prueba omitida hasta que exista `tests/fixtures/guia_anonima.xlsx`. | La guía anonimizada se genera en la fase de carga histórica; las pruebas nunca usan el archivo original. |
