# Registro de cambios

Formato basado en "Keep a Changelog". Fechas en AAAA-MM-DD.

## [Sin publicar] — Demostración en la nube

- `render.yaml` y `scripts/iniciar_demo.py`: publican la aplicación en Render con la base en Neon (planes gratuitos). Pasos en `docs/DEMO_NUBE.md`.
- `scripts/preparar_demo.py`: en una base vacía crea catálogos, tres usuarios, 1500 registros, cierres y solicitudes de Prima, todo inventado.
- Variable `MODO_DEMO` (apagada por defecto): muestra en todas las páginas el aviso de que los datos son inventados.

## [Sin publicar] — Ajustes a la separación de cuentas

- Las partes pueden ser negativas aunque el monto original sea positivo (y al revés): se retira la regla S4. Siguen valiendo monto distinto de cero y suma igual al original.
- Las partes nuevas nacen abiertas: sin LoB, con Prima en «Prima», sin Additional Reference y sin comprobante en No. Ya no heredan la referencia de la parte original.
- Separación parcial: las partes que ya tienen Additional Reference o sin comprobante y se dejan igual (LoB, monto y cierre) ya no bloquean. El analista puede seguir separando las partes abiertas (las otras se muestran fijas con 🔒) y el administrador lo hace sin contraseña ni motivo. Quitar o cambiar una parte con referencia sigue siendo solo del administrador, con contraseña, motivo y su cierre abierto.
- Los mensajes de confirmación y de error del panel del registro aparecen flotando arriba a la derecha, con botón para cerrar; los de éxito se ocultan solos a los 8 segundos.
- Partes idénticas (misma LoB, Insured, Policy Number y monto) ya no bloquean: la separación se guarda y se muestra una advertencia que se queda hasta cerrarla. Se retira la casilla «Hay partes idénticas y son correctas».
- La página completa del registro es más ancha para que quepa la tabla de separación.

## [Sin publicar] — Aprobación de cambios de Prima y encabezados de tabla

- El analista ya no cambia Prima directamente cuando el cambio la saca de un valor ya puesto o la deja en «No Prima»: se guarda una solicitud y el registro no cambia hasta que el administrador de bancos la aprueba. Poner «Prima» en un registro vacío sigue siendo directo. Aplica en Clasificar y en Separación.
- Nueva pantalla **Prima por aprobar** (`/solicitudes-prima`, permiso nuevo `prima.aprobar`, solo administrador): lista las pendientes con los datos del registro y permite aprobar o rechazar varias a la vez, con nota opcional al rechazar. No se aprueba una solicitud si Prima cambió desde que se pidió.
- El panel del registro y la Separación muestran el cambio pendiente; el tablero del administrador muestra cuántos hay por aprobar.
- Auditoría: PRIMA_SOLICITADA, PRIMA_APROBADA, PRIMA_RECHAZADA y PRIMA_CANCELADA (una solicitud se cancela si el administrador cambia Prima directamente, si el analista pide otro valor o si la parte se quita al separar).
- Migración 0003 (reversible): tabla `solicitudes_prima`. Permisos: 20 en total.
- Tablas: encabezados y datos con el mismo tamaño de letra (0.9rem) en todas las pantallas.

## [Sin publicar] — Rediseño de la interfaz

- Variables CSS de diseño con la paleta de la plantilla de reportes; encabezado con degradado, tarjetas y tablas con superficies claras. Siempre tema claro. Sin dependencias nuevas.
- Registros: filtros principales a la vista (Amount, Separación de cuentas, Post Date del/al, LoB con varias y búsqueda); el resto en desplegables flotantes (Más filtros, Comentarios, Cierre de bancos, Columnas) con contador de filtros activos. Banding y Comentario obligatorio salen de los filtros (siguen funcionando por URL). La tabla usa todo el ancho y la altura disponible.
- Nuevos parámetros `monto` y `separacion` en Registros (importe exacto, con o sin signo).
- Columnas por defecto en el orden pedido; Account, Días, Banding y Comentario obligatorio pasan a opcionales.
- Tablero: tarjeta Sin Additional Reference, total de registros activos, barra de porcentaje en cada tarjeta y barra Registros por estado (SVG, sin JavaScript, compatible con la CSP).

## [Sin publicar] — Cambio 1: Additional Reference restringida y Cierre de bancos

### CR-1: modelo, migración de datos, permisos y semillas
- Migración 0002 (reversible): `cat_lob.codigo_cierre`; en `cat_referencia_adicional` los campos del cierre (código, número B, extraordinario y sufijo, estado, origen, nota, quién creó y cerró); en `asignaciones` quién y cuándo identificó la LoB y asignó la referencia; índices nuevos.
- Migración de datos: cada Additional Reference existente se normaliza, se interpreta («CÓDIGO B<n> MM-AA [SUFIJO]») y queda histórica y cerrada; los valores iguales tras normalizar se unen; cada LoB recibe su código de cierre. Los conteos de estados no cambian.
- `app/services/referencias.py`: normalizar, interpretar y generar referencias.
- Permisos `referencia_adicional.editar`, `cierres.ver` y `cierres.administrar` (19 en total).
- Variables `SUFIJO_EXTRAORDINARIO` y `CIERRE_MAX_LOTE`.
- Semillas y carga histórica: las referencias nacen históricas, cerradas e interpretadas, y las LoB toman el código de cierre de sus referencias históricas.
- Catálogos: Additional Reference pasa a solo lectura y se retira Generar mes.
- Pruebas: P35 (sintética y con la guía anonimizada), formato de referencias, migración de datos y su reversión en SQLite y PostgreSQL.

### CR-2: Additional Reference y sin comprobante solo para el administrador
- `auth_service.exigir_reautenticacion`: un único servicio para toda acción que pide la contraseña propia (usuarios, reemplazo del histórico, eliminar, restaurar y las nuevas). Cada error cuenta para el bloqueo de 15 minutos, se audita como REAUTH_FAIL sin la contraseña y, al bloquear, cierra las sesiones del usuario.
- R1 y R2: en todas las rutas del panel, quien no tiene `referencia_adicional.editar` recibe 403 con «Solo el administrador de bancos puede modificar Additional Reference.» si envía un valor distinto del actual; el mismo valor se ignora. El 403 también se audita como ACCESO_DENEGADO y, con HTMX, se muestra en el panel.
- La clasificación ya no tiene Additional Reference ni Sin comprobante. Nueva ruta `POST /registros/{id}/referencia` (ventana **Cambiar Additional Reference**): asignar pide contraseña; cambiar, quitar o desmarcar pide además motivo. Solo acepta cierres abiertos con el código de la LoB del registro. Auditoría REFADIC_ASIGNADA, REFADIC_CAMBIADA, REFADIC_QUITADA, SIN_COMPROBANTE_MARCADO y SIN_COMPROBANTE_QUITADO con antes, después y motivo.
- R3: candado 🔒 de solo lectura para analista y lectura en Detalle y Separación.
- R4: la separación de un movimiento con referencia o sin comprobante es solo del administrador, con motivo, contraseña y cierres abiertos; las partes nuevas heredan la referencia y cada parte debe tener el código de su cierre.
- R5: cambiar el monto con referencia pide contraseña y cierre abierto; eliminar y restaurar exigen el cierre abierto.
- Se guardan quién y cuándo identificó la LoB (`lob_asignado_*`) y asignó la referencia (`ref_asignada_*`).
- Pruebas: `tests/integration/test_referencia_permisos.py` con P26, P27, P32 y P33.

### CR-5: regresión y documentación
- `tests/integration/test_p38_p40.py`: P38 captura cada UPDATE que el flujo del cierre (crear, agregar, quitar, cambio individual, cerrar, reabrir y conciliar lista) manda a la base y falla si alguno lleva subconsulta; P40 falla si alguna prueba de aceptación P01 a P39 no tiene prueba automática.
- Regresión completa: SQLite 529 pasan (5 omitidas: copiar BD, que es solo de PostgreSQL, y 4 de la guía anónima, que en el contenedor no existe; en tu equipo sí corren); PostgreSQL 516 pasan (18 omitidas: las propias de SQLite y las de la guía).
- README (sección «Cambio 1 (P26 a P40)»), DECISIONES y SEGURIDAD (fila de Conciliar lista de montos).

### Ajuste: Conciliar lista de montos
- Nueva pantalla `/cierres/conciliar` (solo administrador de bancos): se pega la lista de Post Date y Amount (ID opcional), se busca cada renglón en todas las líneas y años y se decide por renglón asignar, pasar a la LoB de la línea del cierre y asignar, o no incluir. Una sola Additional Reference para toda la lista (cierre nuevo o abierto), con contraseña, bloqueo, V6 y V10.
- `app/services/conciliacion_service.py`, `app/exporters/excel_conciliacion.py` (resultado por renglón en Excel, auditado como EXPORTAR_CIERRE) y `app/static/js/conciliar.js` (totales en vivo).
- `cierres_service`: la creación del cierre se separa en `preparar_referencia` y `crear_cierre` para usarla en los dos flujos.
- Pruebas: `tests/integration/test_conciliacion.py`.

### CR-3 y CR-4: Cierre de bancos (entregados juntos)
- `app/services/cierres_service.py`: proponer el número B, crear el cierre y asignar en lote, agregar a un cierre abierto, quitar, cerrar y reabrir, con V1 a V13, bloqueo `cierre:<código>`, revalidación dentro de la transacción y comparación con lo revisado (V10). UPDATE por listas de id en lotes de 500.
- Auditoría CIERRE_CREAR, CIERRE_ASIGNAR, CIERRE_QUITAR, CIERRE_CERRAR, CIERRE_REABRIR y EXPORTAR_CIERRE: una fila resumen y una por movimiento, visibles en cada Historial.
- `app/services/bloqueos.py`: bloqueos con nombre (las cargas lo usan también).
- Pantallas `/cierres` (resumen, pendientes y exportación), `/cierres/asignar` (asistente de tres pasos con contador en vivo, `app/static/js/cierre_asistente.js`) y `/cierres/{id}` (detalle con quitar, cerrar y reabrir). Enlace Cierre de bancos en la barra.
- Registros: filtros de Additional Reference (varias, con búsqueda), periodo, línea y estado del cierre, extraordinario y Sin cierre; barra de totales sobre todo lo filtrado; columnas Referencia asignada por y Fecha de asignación.
- Catálogos: el código de cierre de cada LoB se edita en LoB.
- `app/exporters/excel_cierre.py`: hojas Resumen y Registros.
- Pruebas: `test_cierres_servicio.py` (P28, P29, P30, P34, P36), `test_cierres_web.py` (P31, P39, asistente, detalle, permisos y Catálogos) y `tests/rendimiento/test_p37.py`.

## [0.9.0] - 2026-12-15 — Fase 8: catálogos, auditoría, endurecimiento y Docker

### Agregado
- Pantalla Catálogos (permiso `catalogos.editar`): agregar, renombrar (muestra cuántos registros usan el valor), activar o desactivar y ordenar los siete catálogos, con auditoría CATALOGO_CREAR, CATALOGO_EDITAR y CATALOGO_DESACTIVAR.
- Generar mes en Referencia adicional: crea «LoB MM-AA» para cada LoB activa del periodo elegido.
- Pantalla Auditoría (permiso `auditoria.ver_global`): bitácora global con IP y navegador, filtros por usuario, acción, fechas y movimiento, páginas de 50 y exportación a CSV auditada.
- Docker: `docker/Dockerfile` en dos etapas con usuario sin privilegios; `docker/docker-compose.yml` con PostgreSQL 18, migraciones con un usuario dueño, la aplicación con un usuario sin DDL y Caddy con HTTPS; `docker/docker-compose.pruebas.yml` para la suite en PostgreSQL.
- `pytest --db=postgres`: toda la suite corre también en PostgreSQL (P23).
- `scripts/copiar_bd.py`: copia entre dos `DATABASE_URL` en orden de dependencias y verifica conteos.
- `scripts/respaldar.py`: respaldo completo verificado, cifrado con `RESPALDO_CLAVE` (obligatoria en producción), con `--generar-clave` y `--descifrar`.
- `docs/SEGURIDAD.md`: las 18 reglas de B10 con su evidencia.
- Pruebas: P22 completa (cada acción de B13 tiene quien la registre y una prueba de su fila, cierre de sesión, bitácora global 403), logs sin datos sensibles, autoescape y filtro `safe`, sin CORS, catálogos, auditoría, copia y respaldo cifrado.

### Cambiado
- Dependencias nuevas: `psycopg[binary]` 3.3.10 y `cryptography` 51.0.1. pip-audit sin hallazgos.
- Nueva variable `RESPALDO_CLAVE` en `.env.example`.
- README: Catálogos, Auditoría, pruebas en PostgreSQL, respaldos, copia de la base y despliegue con Docker.

## [0.8.0] - 2026-12-15 — Fase 7: confirmación de monto y exportación

### Agregado
- `app/services/confirmacion_service.py`: confirmar el monto con el asunto del correo enviado y reabrir con motivo (K1 a K7 de B8.4), con auditoría CONFIRMAR_MONTO y REABRIR_CONFIRMACION.
- Pestaña Confirmación con la plantilla de B14 en HTML y texto plano, e insignia Confirmado en el panel para todos los roles.
- `app/static/js/copiar_correo.js`: botón Copiar correo con `navigator.clipboard.write` (HTML y texto) y respaldo con `execCommand("copy")`; muestra «Copiado» 2 segundos.
- Exportar a Excel desde Registros (permiso `registros.exportar`): lo filtrado en formato CC, máximo 100 000 filas, con auditoría EXPORTAR y archivo temporal que se borra al enviarlo.
- Pruebas P17, P21 (pantalla de exportación) y P24.

### Cambiado
- Eliminar y restaurar movimientos piden la contraseña del administrador (B10.14; faltaba en la fase 6).
- El tablero y el historial muestran las acciones con texto legible.

## [0.7.0] - 2026-12-15 — Fase 6: separación de cuentas y comentarios

### Agregado
- `app/services/separacion_service.py`: separación atómica con las reglas S1 a S13 de B8.2 y auditoría ASIG_SEPARAR con antes y después.
- `app/services/comentarios_service.py`: comentarios con las reglas C1 a C11 de B8.3 (responsable y fecha del servidor, solo valores activos, anulación con motivo).
- `app/services/registro_service.py`: clasificación (ASIG_EDITAR), Por confirmar (MOV_POR_CONFIRMAR), edición de datos del banco con motivo (MOV_EDITAR, B8.5), eliminar y restaurar (MOV_ELIMINAR, MOV_RESTAURAR, B8.6).
- Panel del registro con las pestañas Separación (calculadora en vivo en `app/static/js/separacion.js`) y Comentarios, y formularios de clasificación, datos del banco, Por confirmar, eliminar y restaurar según permisos.
- `leer_monto_captura`: montos escritos por una persona (1234.56 o 1,234.56, máximo dos decimales).
- Pruebas P15, P16, P12 (eliminando desde el servicio) y P22 para los servicios de esta fase.

## [0.6.0] - 2026-12-15 — Fase 5: carga diaria

### Agregado
- `app/importers/diaria.py`: carga diaria con solo las columnas del banco; cada fila nueva crea un movimiento sin clasificar con una asignación por el monto completo.
- Pestaña **Diaria** en Cargas (permiso `cargas.diaria`) con vista previa (nuevas, omitidas, rechazadas y avisos), confirmación, cancelación, caducidad y CSV de rechazos.
- Pruebas P07 a P13.

### Cambiado
- `app/services/cargas_service.py` atiende cargas diarias e históricas con el mismo flujo de vista previa, bloqueo y verificación.
- Las cargas tienen rutas por tipo (`/cargas/diaria/{id}` y `/cargas/historica/{id}`); el historial está en `/cargas/historial`.
- Mensaje más claro cuando los movimientos nuevos ya no coinciden con la vista previa.

## [0.5.0] - 2026-12-15 — Fase 4: carga histórica

### Agregado
- `app/importers/excel_lector.py`: validación de archivos subidos (B10.8: 25 MB, solo .xlsx, firma ZIP, `[Content_Types].xml`, sin macros, 200 MB descomprimido, 2000 entradas, 200 000 filas) y detección de encabezados con alias.
- `app/importers/limpieza.py`: limpieza de B11.1 (textos, importes con Decimal, fechas, identificadores, Account, Prima, Account Type, Por Confirmar y sin comprobante).
- `app/importers/dedupe.py`: hash_clave con ocurrencias y coincidencias exactas, flexibles y de eliminados (B11.2).
- `app/importers/historica.py`: reconstrucción de movimientos con Separación de cuentas, descuadres con `requiere_revision`, catálogos desconocidos, comentarios y confirmaciones (B11.3).
- `app/services/cargas_service.py`: vista previa, confirmación por lotes de 1000 en una sola transacción, cancelación, caducidad de 30 minutos, bloqueo en la tabla `bloqueos`, modo reemplazar con respaldo, contraseña y palabra REEMPLAZAR, y reporte CSV de rechazos.
- `app/exporters/excel_cc.py`: exportación con las 34 columnas de la hoja CC y protección contra fórmulas; se usa para el respaldo.
- Pantalla Cargas con las pestañas Histórica e Historial de cargas.
- Límite del tamaño del cuerpo de las peticiones (413).
- `scripts/generar_fixtures.py`: genera la guía anonimizada de pruebas.
- Pruebas P02, P03, P04, P05, P06, P14, P20 y la exportación de P21, más pruebas de limpieza, bloqueo, caducidad y pantalla.

### Cambiado
- El historial de un movimiento y su «Última modificación» solo toman auditoría posterior a su creación.

## [0.4.0] - 2026-12-15 — Fase 3: cálculos, consulta de registros y panel de detalle

### Agregado
- `app/services/calculos.py`: Estado de aplicación, Días, Comentario obligatorio, Banding, Separación de cuentas, Sin comentario y Seguimiento vencido (B8.1), con reloj inyectable y constructores de expresiones SQL para filtrar y ordenar.
- `app/services/movimientos_service.py`: consulta de Registros con búsqueda de texto, rango de fechas, Account, LoB, Prima, Estado, Banding, Comentario obligatorio, Sin comentario, Seguimiento vencido, Status, Owner, Confirmado, Por confirmar, Requiere revisión y eliminados; orden por columna y paginación de 25, 50, 100 o 200.
- `app/services/normalizacion.py`: conversión de importes a centavos sin float.
- Pantalla Registros con selector de Columnas y filtros en la URL; panel lateral con las pestañas Detalle e Historial (solo lectura).
- Tablero con cinco tarjetas y actividad reciente.
- `scripts/datos_demo.py`: 2000 registros sintéticos, solo con `ENTORNO=desarrollo`.
- Pruebas P01, filtros simples y combinados, coherencia entre SQL y Python, P02 (pendiente hasta tener la guía anonimizada), primera P25 y P24.

### Cambiado
- Las horas se muestran en `APP_TIMEZONE`. El enlace «Inicio» de la barra ahora se llama «Tablero».

## [0.3.0] - 2026-12-15 — Fase 2: autenticación, seguridad y usuarios

### Agregado
- Inicio de sesión con mensaje único, hash falso para igualar tiempos, bloqueo de 15 minutos tras 5 fallos y límite de 10 intentos por minuto por IP.
- Sesiones en la tabla `sesiones` (solo el SHA-256 del token), cookie `sid` HttpOnly, SameSite Strict y Secure en producción, 30 minutos de inactividad y 12 horas de vigencia absoluta.
- Token CSRF por sesión (encabezado `X-CSRF-Token` o campo oculto) y token previo para el formulario de inicio de sesión.
- Decorador `requiere_permiso` con la matriz de B9; al arrancar se verifica que toda ruta declare permiso (denegar por defecto).
- Encabezados de seguridad (CSP, nosniff, Referrer-Policy, Permissions-Policy, HSTS en producción, no-store), TrustedHostMiddleware y límite general de 120 peticiones por minuto por IP.
- Pantallas: inicio de sesión, cambio de contraseña obligatorio, Mi cuenta (sesiones activas), Usuarios (alta con contraseña temporal, edición, activar o desactivar, restablecer contraseña y cerrar sesiones) y páginas de error 403, 404 y 500.
- Confirmación con la contraseña propia para crear, activar o desactivar usuarios y restablecer contraseñas.
- Auditoría de LOGIN_OK, LOGIN_FAIL, LOGOUT, PASSWORD_CAMBIO, USUARIO_* y ACCESO_DENEGADO.
- Reloj inyectable (`app/reloj.py`) y logs a la salida estándar (`app/logs.py`).
- Pruebas P18 (matriz de permisos por ruta y rol) y P19 (sesión, bloqueo, CSRF, encabezados, HTML sin código en línea).

## [0.2.0] - 2026-12-14 — Fase 1: modelo de datos, migraciones y semillas

### Agregado
- Modelos SQLAlchemy de las 19 tablas de B6 (`app/models`), con dinero en centavos, CHECK en lugar de ENUM y fechas y horas siempre en UTC (`FechaHoraUTC`).
- Migración inicial de Alembic `0001` (upgrade y downgrade).
- `seeds/roles_permisos.py`: 3 roles, 16 permisos y la matriz exacta de B9.
- `seeds/catalogos_desde_excel.py` y `scripts/sembrar_catalogos.py`: catálogos desde la guía.
- `scripts/crear_admin.py`, `app/security/passwords.py` (Argon2id y política B10.1), `seeds/passwords_comunes.txt`.
- `app/services/usuarios_service.py` (alta de usuarios) y `app/services/auditoria_service.py` (registro básico).
- `seeds/cat_lob.txt` con las 58 LoB oficiales y opción `--depurar-lob` para desactivar las que no estén en la lista.
- Pruebas: P23 sobre metadatos, migraciones, semillas, contraseñas y alta de usuarios.

## [0.1.0] - 2026-12-14 — Fase 0: preparación del proyecto

### Agregado
- Estructura de carpetas de B5.
- `requirements.txt` con las dependencias base y `requirements.lock` generado con `pip freeze`.
- `app/config.py` con pydantic-settings y `.env.example` comentado. En producción la aplicación no arranca sin una SECRET_KEY válida.
- `app/db.py` con motor, sesiones, convención de nombres (máximo 30 caracteres) y `PRAGMA foreign_keys=ON` en SQLite.
- Alembic inicializado en `migrations/` con `render_as_batch`.
- Ruta `/salud`, pruebas iniciales, `pytest.ini` y `ruff.toml`.
- HTMX 2.0.11 y Pico.css 2.1.1 en `app/static/vendor` con su origen y hash.
- `README.md` y `docs/DECISIONES.md`.
