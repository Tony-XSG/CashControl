# Registro de cambios

Formato basado en "Keep a Changelog". Fechas en AAAA-MM-DD.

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
