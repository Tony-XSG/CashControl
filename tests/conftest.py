"""Configuración común de pytest.

Fija variables de entorno seguras antes de importar la aplicación, para que las
pruebas nunca usen el archivo .env ni la base data/app.db de la persona.
"""

import os
import secrets
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

_DIRECTORIO_PRUEBAS = Path(tempfile.mkdtemp(prefix="cash_pruebas_"))

# --db=postgres corre toda la suite en PostgreSQL (B4.15). Se lee aquí, antes de importar la
# aplicación, porque la URL de la base se fija al importar app.db.
EN_POSTGRES = "--db=postgres" in sys.argv or os.environ.get("PRUEBAS_DB") == "postgres"
# Base de pruebas de docker/docker-compose.pruebas.yml (solo escucha en 127.0.0.1, sin datos
# reales). Se puede cambiar con PRUEBAS_DATABASE_URL.
URL_POSTGRES = os.environ.get(
    "PRUEBAS_DATABASE_URL", "postgresql+psycopg://cash@127.0.0.1:5433/cash_pruebas"
)

# Todas las variables se fijan aquí para que el archivo .env de la persona no influya.
os.environ.update(
    {
        "ENTORNO": "desarrollo",
        "SECRET_KEY": secrets.token_urlsafe(32),
        "ALLOWED_HOSTS": "testserver,localhost,127.0.0.1",
        "DATABASE_URL": URL_POSTGRES
        if EN_POSTGRES
        else f"sqlite:///{(_DIRECTORIO_PRUEBAS / 'pruebas.db').as_posix()}",
        "APP_TIMEZONE": "UTC",
        "DIAS_COMENTARIO_OBLIGATORIO": "30",
        "DIAS_SEGUIMIENTO_MAX": "30",
        "SESION_INACTIVIDAD_MIN": "30",
        "MAX_UPLOAD_MB": "25",
        "RESPALDO_CLAVE": "",
        "SUFIJO_EXTRAORDINARIO": "EXT",
        "CIERRE_MAX_LOTE": "5000",
        "MODO_DEMO": "false",
    }
)

from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

import app.models  # noqa: E402, F401  Registra todas las tablas.
from app.db import crear_motor, metadata  # noqa: E402


def pytest_addoption(parser: pytest.Parser) -> None:
    """Opción --db: sqlite (por defecto) o postgres."""
    parser.addoption(
        "--db",
        choices=("sqlite", "postgres"),
        default="sqlite",
        help="Motor de base de datos de las pruebas (B4.15).",
    )


def pytest_report_header() -> str:
    return f"base de datos de pruebas: {'PostgreSQL' if EN_POSTGRES else 'SQLite'}"


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Las pruebas marcadas solo_sqlite se omiten en PostgreSQL."""
    if not EN_POSTGRES:
        return
    omitir = pytest.mark.skip(reason="Prueba propia de SQLite")
    for item in items:
        if "solo_sqlite" in item.keywords:
            item.add_marker(omitir)


@pytest.fixture(autouse=True)
def directorio_datos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """data/ temporal por prueba: temporales de cargas y respaldos nunca van al proyecto."""
    from app.importers import excel_lector

    ruta = tmp_path / "data"
    monkeypatch.setattr(excel_lector, "DIRECTORIO_DATOS", ruta)
    return ruta


@pytest.fixture
def fabrica_sesion(tmp_path: Path) -> Iterator[sessionmaker[Session]]:
    """Base nueva con todas las tablas, aislada por prueba (SQLite o PostgreSQL)."""
    if EN_POSTGRES:
        motor = crear_motor(URL_POSTGRES)
        metadata.drop_all(motor)
    else:
        motor = crear_motor(f"sqlite:///{(tmp_path / 'prueba.db').as_posix()}")
    metadata.create_all(motor)
    yield sessionmaker(bind=motor, expire_on_commit=False)
    if EN_POSTGRES:
        metadata.drop_all(motor)
    motor.dispose()


@pytest.fixture
def sesion(fabrica_sesion: sessionmaker[Session]) -> Iterator[Session]:
    """Sesión sobre una base nueva; se cierra al terminar la prueba."""
    with fabrica_sesion() as s:
        yield s


# --- Aplicación web con base aislada -------------------------------------------------

PASSWORD_PRUEBA = "tesoreria-2026-cash"
ROLES_PRUEBA = ("admin_bancos", "analista", "lectura")


@pytest.fixture
def web(fabrica_sesion: sessionmaker[Session]) -> Iterator["Web"]:
    """Aplicación con base nueva, roles sembrados, un usuario por rol y reloj real."""
    from app import reloj
    from app.db import obtener_sesion
    from app.main import app
    from app.security import ratelimit
    from app.services.usuarios_service import DatosUsuario, crear_usuario
    from seeds.roles_permisos import sembrar_roles_permisos

    with fabrica_sesion.begin() as s:
        sembrar_roles_permisos(s)
        for rol in ROLES_PRUEBA:
            datos = DatosUsuario(
                username=f"u.{rol}",
                nombre_completo=f"Usuario {rol}",
                email=f"{rol}@ejemplo.com",
                password=PASSWORD_PRUEBA,
                rol_codigo=rol,
                debe_cambiar_password=False,
            )
            crear_usuario(s, datos)

    def sesion_prueba() -> Iterator[Session]:
        with fabrica_sesion() as s:
            yield s

    app.dependency_overrides[obtener_sesion] = sesion_prueba
    ratelimit.reiniciar_todos()
    reloj.fijar(None)
    yield Web(app, fabrica_sesion)
    app.dependency_overrides.clear()
    ratelimit.reiniciar_todos()
    reloj.fijar(None)


class Web:
    """Ayudas para pruebas web: clientes con sesión iniciada."""

    def __init__(self, app, fabrica: sessionmaker[Session]) -> None:  # type: ignore[no-untyped-def]
        self.app = app
        self.fabrica = fabrica

    def cliente(self, **opciones: object):  # type: ignore[no-untyped-def]
        """Cliente de pruebas sin sesión."""
        from fastapi.testclient import TestClient

        return TestClient(self.app, follow_redirects=False, **opciones)

    @staticmethod
    def csrf_de(html: str) -> str:
        """Extrae el token CSRF del primer campo oculto de la página."""
        import re

        coincidencia = re.search(r'name="csrf_token" value="([^"]+)"', html)
        assert coincidencia, "La página no tiene token CSRF"
        return coincidencia.group(1)

    def login(self, cliente, username: str, password: str = PASSWORD_PRUEBA):  # type: ignore[no-untyped-def]
        """Hace el inicio de sesión completo (GET con token previo y POST)."""
        pagina = cliente.get("/login")
        token = self.csrf_de(pagina.text)
        return cliente.post(
            "/login",
            data={"username": username, "password": password, "csrf_token": token},
        )

    def con_sesion(self, rol: str, **opciones: object):  # type: ignore[no-untyped-def]
        """Cliente con sesión iniciada para el usuario del rol dado."""
        cliente = self.cliente(**opciones)
        respuesta = self.login(cliente, f"u.{rol}")
        assert respuesta.status_code == 303, respuesta.text
        return cliente

    def token_sesion(self, cliente) -> str:  # type: ignore[no-untyped-def]
        """Token CSRF de la sesión del cliente, leído de Mi cuenta."""
        return self.csrf_de(cliente.get("/cuenta").text)
