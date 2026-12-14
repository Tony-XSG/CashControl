"""Configuración común de pytest.

Fija variables de entorno seguras antes de importar la aplicación, para que las
pruebas nunca usen el archivo .env ni la base data/app.db de la persona.
"""

import os
import secrets
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

_DIRECTORIO_PRUEBAS = Path(tempfile.mkdtemp(prefix="cash_pruebas_"))

os.environ["ENTORNO"] = "desarrollo"
os.environ["SECRET_KEY"] = secrets.token_urlsafe(32)
os.environ["DATABASE_URL"] = f"sqlite:///{(_DIRECTORIO_PRUEBAS / 'pruebas.db').as_posix()}"

from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

import app.models  # noqa: E402, F401  Registra todas las tablas.
from app.db import crear_motor, metadata  # noqa: E402

# TODO fase 2: opción --db=postgres con docker-compose.pruebas.yml (B4.15).


@pytest.fixture
def fabrica_sesion(tmp_path: Path) -> Iterator[sessionmaker[Session]]:
    """Base SQLite nueva con todas las tablas, aislada por prueba."""
    motor = crear_motor(f"sqlite:///{(tmp_path / 'prueba.db').as_posix()}")
    metadata.create_all(motor)
    yield sessionmaker(bind=motor, expire_on_commit=False)
    motor.dispose()


@pytest.fixture
def sesion(fabrica_sesion: sessionmaker[Session]) -> Iterator[Session]:
    """Sesión sobre una base nueva; se cierra al terminar la prueba."""
    with fabrica_sesion() as s:
        yield s
