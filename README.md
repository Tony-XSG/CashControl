# CashControl — Sistema de Seguimiento de Cash (Bancos)

Aplicación web interna para dar seguimiento al cash que llega a las cuentas bancarias.
Hecha con Python 3.12+, FastAPI, SQLAlchemy 2, Alembic, Jinja2, HTMX y Pico.css.

Estado actual: **Fase 0** (proyecto base). Solo existe la ruta `/salud`.

## Requisitos

- Python 3.12 o superior (en Windows probado con Python 3.13; el comando `python` debe apuntar a esa versión).
- Git.

Comprueba tu versión de Python:

PowerShell (Windows):
```powershell
python --version
```

bash (macOS o Linux):
```bash
python3 --version
```

## Instalación

Todos los comandos se ejecutan en la carpeta del proyecto (`CashControl`).

### 1. Crear el entorno virtual e instalar dependencias

CMD (Windows):
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
```

bash (macOS o Linux):
```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.lock
```

### 2. Crear el archivo .env

Copia el ejemplo y cambia `SECRET_KEY` por una llave aleatoria.

PowerShell (Windows):
```powershell
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

bash (macOS o Linux):
```bash
cp .env.example .env
.venv/bin/python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Abre `.env` y pega la llave generada en `SECRET_KEY=`. Ajusta `APP_TIMEZONE` a tu zona horaria
(por ejemplo `America/Mexico_City`).

### 3. Arrancar la aplicación

PowerShell (Windows):
```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

bash (macOS o Linux):
```bash
.venv/bin/python -m uvicorn app.main:app --reload
```

Abre http://127.0.0.1:8000/salud y debes ver `{"estado":"ok"}`.

## Pruebas y calidad

PowerShell (Windows):
```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```

bash (macOS o Linux):
```bash
.venv/bin/python -m pytest
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
```

## Migraciones de base de datos

Alembic está en `migrations/` y toma la URL de `DATABASE_URL`. Todavía no hay migraciones.

PowerShell (Windows):
```powershell
.\.venv\Scripts\python.exe -m alembic current
```

bash (macOS o Linux):
```bash
.venv/bin/python -m alembic current
```

## Actualizar requirements.lock

Después de cambiar `requirements.txt`:

PowerShell (Windows):
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip freeze | Out-File -Encoding ascii requirements.lock
```

bash (macOS o Linux):
```bash
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip freeze > requirements.lock
```

## Datos sensibles

La carpeta `referencia/` (con `GuiaProcesoBancos.xlsx`) va dentro de `CashControl` y está en
`.gitignore`. Nunca se sube a git. Las pruebas usan solo datos anonimizados de `tests/fixtures`.

## Documentación

- `docs/DECISIONES.md`: decisiones tomadas y su motivo.
- `CHANGELOG.md`: cambios por fase.
- `app/static/vendor/VERSIONES.md`: origen y hash de HTMX y Pico.css.
