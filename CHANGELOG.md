# Registro de cambios

Formato basado en "Keep a Changelog". Fechas en AAAA-MM-DD.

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
