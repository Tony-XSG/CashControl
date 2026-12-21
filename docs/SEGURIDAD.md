# Seguridad: las 18 reglas de B10 y su evidencia

Cada fila dice dónde está implementada la regla y qué la comprueba. Las pruebas corren en SQLite
(`pytest`) y en PostgreSQL (`pytest --db=postgres`). La columna «Docker» resume lo verificado al
levantar `docker/docker-compose.yml` el 2026-12-15 (ver «Verificación en Docker» al final).

| # | Regla (B10) | Implementación | Evidencia |
|---|---|---|---|
| 1 | Contraseñas: mínimo 12, letras y números, distinta de usuario y correo, fuera de 1000 comunes; Argon2id con parámetros por defecto y rehash | `app/security/passwords.py` (política y `PasswordHasher` de argon2-cffi), `seeds/passwords_comunes.txt`, rehash en `app/services/auth_service.py` | `tests/unit/test_passwords.py` (cada caso de la política, lista de 1000), `tests/integration/test_seguridad.py::test_rehash_al_cambiar_parametros`, `tests/unit/test_usuarios_service.py::test_script_crear_admin_rechaza_contrasena_debil` |
| 2 | Inicio de sesión: mensaje único, hash falso, bloqueo de 15 min tras 5 fallos, 10 intentos por minuto por IP | `app/services/auth_service.py`, `app/security/ratelimit.py` (`limite_login_ip`), tabla `bloqueos` | `test_seguridad.py::test_mensaje_unico_para_usuario_inexistente_y_contrasena_mala`, `::test_bloqueo_tras_cinco_fallos_y_desbloqueo_a_los_15_minutos`, `::test_limite_de_10_intentos_por_minuto_por_ip`, `::test_usuario_inactivo_no_entra` |
| 3 | Con `debe_cambiar_password` solo se permite cambiar la contraseña | `app/security/permisos.py` (`CambioPasswordPendiente` en toda ruta que no lo permita explícitamente) y `app/services/usuarios_service.py` | `test_seguridad.py::test_cambio_obligatorio_bloquea_todo_lo_demas`, `tests/integration/test_usuarios_web.py::test_crear_usuario_muestra_temporal_una_vez_y_obliga_cambio`, `::test_restablecer_password` |
| 4 | Sesiones: token de 32 bytes, solo SHA-256 en la base, cookie HttpOnly, SameSite Strict y Secure en producción, 30 min de inactividad, 12 h absolutas, nueva sesión al iniciar, revocar al cambiar contraseña o desactivar | `app/security/sessions.py` | `test_seguridad.py::test_login_correcto_crea_cookie_segura_y_audita`, `::test_cookie_secure_en_produccion`, `::test_caducidad_por_inactividad`, `::test_vigencia_absoluta_de_12_horas`, `::test_nueva_sesion_al_iniciar`, `::test_cambio_de_password_aplica_politica_y_revoca_sesiones`, `::test_desactivar_usuario_revoca_sus_sesiones`. Docker: la cookie sale con `Secure` por HTTPS |
| 5 | CSRF en POST, PUT, PATCH y DELETE por `X-CSRF-Token` o campo oculto; 403 si falta | `app/security/csrf.py`; `hx-headers` en `app/templates/base.html` | `test_seguridad.py::test_csrf_ausente_o_incorrecto_da_403`, `::test_login_sin_token_previo_se_rechaza` |
| 6 | Encabezados: CSP, nosniff, Referrer-Policy, Permissions-Policy vacío, HSTS en producción, no-store autenticado; sin scripts ni estilos en línea; HTMX con `allowEval` en falso | `app/security/headers.py`; meta `htmx-config` en `base.html`; JS en `app/static/js/` | `test_seguridad.py::test_encabezados_de_seguridad`, `::test_html_sin_scripts_ni_estilos_en_linea`. Docker: por https://localhost llegan CSP, HSTS, nosniff, Referrer-Policy, Permissions-Policy y `Cache-Control: no-store`; Caddy quita `Server` |
| 7 | Entradas: Pydantic y longitudes, sin caracteres de control, autoescape, `safe` solo en el correo de B14 | `app/security/entradas.py`, `app/services/validacion.py`, `app/plantillas.py` (`autoescape=True`), `app/services/confirmacion_service.py` (valores escapados con `markupsafe.escape`) | `test_seguridad.py::test_entrada_con_caracteres_de_control_se_rechaza`, `tests/unit/test_plantillas_seguras.py` (autoescape activo y `safe` solo en `registros/_confirmacion.html`), `tests/integration/test_confirmacion.py` |
| 8 | Archivos: 25 MB, solo .xlsx, firma ZIP y `[Content_Types].xml`, sin macros, 200 MB descomprimido y 2000 entradas, 200 000 filas, nombre aleatorio con permisos 600 en `data/tmp`, borrar al terminar, 10 subidas por minuto | `app/importers/excel_lector.py`, `app/security/limites.py` (`LimiteCuerpo`), `limite_subidas_usuario` en `ratelimit.py`; Caddy `request_body max_size 27MB` | `tests/unit/test_excel_lector.py` (extensión, ZIP, Content_Types, macros, descompresión, entradas, 25 MB, permisos 600, borrado, filas), `tests/integration/test_cargas_web.py::test_p20_archivos_rechazados_por_web`, `::test_p20_cuerpo_de_mas_de_25_mb_da_413`, `::test_limite_de_10_subidas_por_minuto` |
| 9 | Inyección de fórmulas al exportar | `app/exporters/excel_cc.py` (tipo cadena y comilla simple); CSV de auditoría con la misma regla en `app/routers/auditoria.py` | `tests/unit/test_excel_cc.py::test_texto_peligroso_se_guarda_como_texto`, `tests/integration/test_exportacion_web.py::test_p21_exporta_lo_filtrado_con_formato_cc`, `tests/integration/test_auditoria_web.py::test_exportar_csv_sin_formulas` |
| 10 | Secretos: SECRET_KEY de 32 bytes o más, obligatoria, se niega a arrancar en producción con vacía o de ejemplo; todo secreto del entorno | `app/config.py`; `docker/.env` fuera de git y de la imagen (`.gitignore`, `.dockerignore`); compose falla si falta un secreto (`${VAR:?}`) | `tests/unit/test_config.py::test_produccion_rechaza_secret_key_vacia_o_de_ejemplo`, `::test_aplicacion_se_niega_a_arrancar_en_produccion_sin_secret_key`, `::test_secret_key_corta_se_rechaza`. Revisión del 2026-12-15: buscar asignaciones literales de contraseñas, claves o secretos en `app/`, `scripts/` y `docker/` solo encuentra `SECRET_KEY_EJEMPLO`, que producción rechaza |
| 11 | Logs a stdout, sin cuerpos; cuentas solo con los últimos 4 dígitos; distintos de la auditoría | `app/logs.py` (`configurar_logs`, `enmascarar_cuenta`); el único log de la aplicación (`app/main.py`, error 500) registra método, ruta sin parámetros y código | `tests/unit/test_logs.py` (máscara de 4 dígitos; ningún log de `app/` registra cuerpos, formularios, contraseñas, tokens, cuentas ni parámetros de búsqueda) |
| 12 | Sin CORS; TrustedHostMiddleware con ALLOWED_HOSTS; 120 peticiones por minuto por IP | `app/main.py` (`registrar_middlewares`), `limite_general_ip` en `ratelimit.py`; uvicorn con `--proxy-headers` para ver la IP real detrás de Caddy | `test_seguridad.py::test_host_no_permitido`, `::test_limite_general_por_ip`, `tests/unit/test_plantillas_seguras.py::test_sin_cors`. Docker: la auditoría guarda la IP del cliente, no la de Caddy |
| 13 | Errores: mensaje genérico con código; detalle solo en logs; DEBUG apagado en producción | `app/main.py` (`registrar_manejadores`, `FastAPI(debug=False, docs_url=None, ...)`) | `test_seguridad.py::test_error_interno_generico_con_codigo` |
| 14 | Acciones de alto riesgo piden la contraseña propia: reemplazar histórico, crear o desactivar usuarios, restablecer contraseñas, eliminar o restaurar movimientos | Campo `mi_password` verificado en `app/routers/cargas.py`, `app/routers/usuarios.py` y `app/routers/edicion.py` | `test_usuarios_web.py::test_crear_exige_la_contrasena_del_administrador`, `::test_restablecer_password`, `test_cargas_web.py::test_reemplazar_por_web_exige_palabra`, `tests/integration/test_edicion_registro.py::test_eliminar_exige_motivo_y_restaurar_audita` (eliminar con contraseña equivocada y restaurar sin contraseña se rechazan) |
| 15 | Mi cuenta: sesiones activas con IP, navegador y último uso; cerrarlas | `app/routers/cuenta.py`, `app/templates/cuenta/` | `test_seguridad.py::test_mi_cuenta_lista_y_cierra_sesiones` |
| 16 | pip-audit en la fase 8 y corregir hallazgos altos | `pip-audit -r requirements.lock` el 2026-12-15: «No known vulnerabilities found». Sobre el entorno solo aparece `pip` 24.0 (PYSEC-2026-196, -2875, -2876, -3721); no es dependencia de la aplicación | La imagen de Docker actualiza pip antes de instalar (`docker/Dockerfile`); el README pide `pip install --upgrade pip` al crear el entorno. Repetir: `python -m pip_audit -r requirements.lock` |
| 17 | Base en producción: usuario de aplicación sin DDL (migraciones con otro), TLS y respaldos cifrados | `docker/docker-compose.yml` (`migrar` usa el dueño, `app` usa `APP_DB_USER`), `docker/postgres/01_usuario_app.sh` (solo SELECT, INSERT, UPDATE y DELETE; sin CREATE en `public`), `scripts/respaldar.py` (Fernet, obligatorio en producción) | Docker: `cash_app` recibe «permission denied for schema public» al intentar `CREATE TABLE` y sí tiene INSERT; migración aplicada por `cash_migraciones`. TLS: dentro del compose la base no publica puertos y solo la alcanza la red interna; con una base externa el README exige `sslmode=verify-full`. Respaldos: `tests/integration/test_copiar_bd.py::test_respaldo_cifrado_y_descifrado`, `::test_respaldo_en_produccion_exige_clave`, `::test_respaldo_clave_invalida_no_copia`; en Docker el respaldo queda como `.db.cifrado` con permisos 600 |
| 18 | Fuera de alcance: TOTP y SSO; autenticación aislada en `auth_service.py` | `app/services/auth_service.py` concentra la verificación de credenciales | `test_seguridad.py::test_auth_service_aislado` |

## Acciones protegidas del Cambio 1 (Additional Reference y Cierre de bancos)

Todas piden la contraseña propia con `auth_service.exigir_reautenticacion`: cada fallo cuenta para el bloqueo de 15 minutos, se audita como REAUTH_FAIL sin la contraseña y al quinto se cierran las sesiones del usuario.

| Acción | Permiso | Contraseña | Motivo | Evidencia |
|---|---|---|---|---|
| Asignar Additional Reference o marcar sin comprobante (individual) | `referencia_adicional.editar` | Sí | No | `test_referencia_permisos.py::test_p27_primera_asignacion_sin_motivo_y_auditoria`, `::test_p27_sin_comprobante_marcar_y_desmarcar` |
| Cambiar, quitar o desmarcar (individual) | `referencia_adicional.editar` | Sí | Sí | `::test_p27_cambiar_o_quitar_exige_motivo` |
| Cualquier otra ruta que intente cambiar esos campos | Ninguno: 403 y ACCESO_DENEGADO | | | `::test_p26_analista_y_lectura_reciben_403_en_todas_las_rutas`, `::test_p26_con_htmx_el_403_muestra_el_mensaje_en_el_panel_y_se_audita` |
| Separar quitando o cambiando una parte con referencia, cambiar el monto o eliminar con referencia (dejar esas partes igual y separar las abiertas no lo pide; `test_referencia_permisos.py::test_el_analista_separa_la_parte_abierta_sin_tocar_la_que_tiene_referencia`) | `asignaciones.editar` o `registros.editar_banco` o `registros.eliminar`, más `referencia_adicional.editar` para separar | Sí | Sí, con el cierre abierto | `::test_p32_*`, `::test_p33_*` |
| Crear un cierre y asignar en lote, o agregar a uno abierto | `cierres.administrar` y `referencia_adicional.editar` | Una vez por lote | No (nota opcional) | `test_cierres_servicio.py::test_v1_contrasena_incorrecta_no_crea_nada`, `test_cierres_web.py::test_asistente_v10_y_contrasena_incorrecta` |
| Conciliar lista de montos (asigna una referencia, y puede pasar registros a la LoB del cierre) | `cierres.administrar` y `referencia_adicional.editar` | Una vez por lista | No (nota opcional); el cambio de LoB se audita como ASIG_EDITAR | `test_conciliacion.py::test_conciliar_asigna_una_sola_referencia_y_pasa_de_linea`, `::test_conciliar_rechaza_y_no_escribe`, `::test_pantalla_solo_admin` |
| Quitar montos de un cierre | Igual | Sí | Sí | `test_cierres_servicio.py::test_agregar_quitar_cerrar_y_reabrir` |
| Cerrar el bordero | Igual | Sí | No | Igual |
| Cambiar Prima directamente, o aprobar o rechazar solicitudes de cambio de Prima | `prima.aprobar` (solo admin_bancos) | No | No (nota opcional al rechazar) | `test_prima_aprobacion.py::test_admin_aprueba_y_el_cambio_se_aplica`, `::test_admin_rechaza_y_no_cambia`, `::test_no_se_aprueba_si_prima_cambio_despues` |
| Pedir un cambio de Prima (el registro no cambia hasta la aprobación) | `asignaciones.editar` sin `prima.aprobar` | No | No | `test_prima_aprobacion.py::test_analista_a_no_prima_queda_pendiente_y_no_cambia` (incluye 403 del analista en la pantalla de aprobación), `::test_separacion_del_analista_pide_aprobacion` |
| Reabrir un cierre | Igual | Sí | Sí | Igual, y `test_cierres_web.py::test_detalle_quitar_cerrar_y_reabrir` |
| Exportar el cierre | `registros.exportar` y `cierres.ver` | No | No | `test_cierres_web.py::test_p39_exportacion_igual_a_la_pantalla` (EXPORTAR_CIERRE, textos con protección de fórmulas) |
| Exportar el resultado de una lista conciliada | `registros.exportar` y `cierres.administrar` | No | No | `test_conciliacion.py::test_pantalla_buscar_confirmar_y_exportar` (EXPORTAR_CIERRE con el resumen de la lista) |

Portabilidad del SQL (P38): todos los UPDATE del cierre van por lista de id en lotes de 500, sin subconsultas sobre la misma tabla; `test_p38_p40.py` lo comprueba con el SQL real en SQLite y PostgreSQL.

## Controles adicionales del despliegue

- La imagen corre como el usuario `cash` (uid 10001, sin shell), sin caché de pip, en dos etapas.
- El contenedor de la aplicación tiene el sistema de archivos de solo lectura (salvo `/app/data`
  y `/tmp`), `cap_drop: ALL` y `no-new-privileges`.
- Solo Caddy publica puertos (80 redirige a 443 con 308). La aplicación y la base no son
  accesibles desde fuera de la red de Docker.
- La base de pruebas (`docker/docker-compose.pruebas.yml`) solo escucha en `127.0.0.1`, guarda
  en memoria y no lleva datos reales.

## Verificación en Docker (2026-12-15)

Con `docker compose -f docker/docker-compose.yml --env-file docker/.env up -d`:

- `db` y `app` en `healthy`, `caddy` arriba, `migrar` terminó con 0 tras «Running upgrade -> 0001».
- `curl -k https://localhost/login` → 200 por HTTP/2 con todos los encabezados de la regla 6;
  `http://localhost/login` → 308 a HTTPS.
- `docker compose exec app id` → `uid=10001(cash)`; escribir en `/app/app` → «Read-only file system».
- `cash_app`: `has_table_privilege(..., 'INSERT')` verdadero; `has_schema_privilege(..., 'CREATE')`
  falso; `CREATE TABLE` rechazado.
- Inicio de sesión del administrador y visita a Tablero, Registros, Cargas, Usuarios, Catálogos
  y Auditoría: todas 200.
- `scripts.copiar_bd` de un SQLite con datos de demostración al PostgreSQL del compose: 760
  filas en 19 tablas verificadas; después se creó un usuario sin choque de llaves.
- `scripts.respaldar --excel` dentro del contenedor: dos archivos `.cifrado` con permisos 600.
