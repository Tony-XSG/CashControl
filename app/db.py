"""Motor de base de datos, sesiones y convención de nombres."""

import hashlib
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import Engine, MetaData, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.config import obtener_configuracion

LONGITUD_MAXIMA_IDENTIFICADOR = 30


def acortar_nombre(nombre: str) -> str:
    """Limita un identificador a 30 caracteres agregando un sufijo hash estable (B4.9)."""
    if len(nombre) <= LONGITUD_MAXIMA_IDENTIFICADOR:
        return nombre
    sufijo = hashlib.sha256(nombre.encode("utf-8")).hexdigest()[:6]
    return f"{nombre[: LONGITUD_MAXIMA_IDENTIFICADOR - 7]}_{sufijo}"


def _columnas(restriccion: object) -> str:
    """Une los nombres de columnas de una restricción o índice."""
    return "_".join(c.name for c in restriccion.columns)  # type: ignore[attr-defined]


def _n_ix(indice: object, tabla: object) -> str:
    return acortar_nombre(f"ix_{tabla.name}_{_columnas(indice)}")  # type: ignore[attr-defined]


def _n_uq(restriccion: object, tabla: object) -> str:
    return acortar_nombre(f"uq_{tabla.name}_{_columnas(restriccion)}")  # type: ignore[attr-defined]


def _n_ck(restriccion: object, tabla: object) -> str:
    nombre = restriccion.name  # type: ignore[attr-defined]
    return acortar_nombre(f"ck_{tabla.name}_{nombre}")  # type: ignore[attr-defined]


def _n_fk(restriccion: object, tabla: object) -> str:
    destino = restriccion.referred_table.name  # type: ignore[attr-defined]
    return acortar_nombre(f"fk_{tabla.name}_{_columnas(restriccion)}_{destino}")  # type: ignore[attr-defined]


def _n_pk(restriccion: object, tabla: object) -> str:
    return acortar_nombre(f"pk_{tabla.name}")  # type: ignore[attr-defined]


# Convención explícita de nombres (B4.13). Cada nombre se acorta a 30 caracteres.
CONVENCION_NOMBRES: dict[str, object] = {
    "n_ix": _n_ix,
    "n_uq": _n_uq,
    "n_ck": _n_ck,
    "n_fk": _n_fk,
    "n_pk": _n_pk,
    "ix": "%(n_ix)s",
    "uq": "%(n_uq)s",
    "ck": "%(n_ck)s",
    "fk": "%(n_fk)s",
    "pk": "%(n_pk)s",
}

metadata = MetaData(naming_convention=CONVENCION_NOMBRES)  # type: ignore[arg-type]


def _preparar_directorio_sqlite(url: str) -> None:
    """Crea la carpeta del archivo SQLite si no existe."""
    ruta = make_url(url).database
    if ruta and ruta != ":memory:":
        Path(ruta).parent.mkdir(parents=True, exist_ok=True)


def crear_motor(url: str, sin_pool: bool = False) -> Engine:
    """Crea el motor de SQLAlchemy y activa las llaves foráneas en SQLite (B4.12).

    Con sin_pool=True cada conexión se cierra al soltarla (útil para Alembic).
    """
    es_sqlite = make_url(url).get_backend_name() == "sqlite"
    if es_sqlite:
        _preparar_directorio_sqlite(url)
    opciones: dict[str, object] = {"pool_pre_ping": not es_sqlite}
    if sin_pool:
        opciones["poolclass"] = NullPool
    motor = create_engine(url, **opciones)
    if es_sqlite:
        event.listen(motor, "connect", _activar_llaves_foraneas)
    return motor


def _activar_llaves_foraneas(conexion_dbapi: object, _registro: object) -> None:
    """Ejecuta PRAGMA foreign_keys=ON en cada conexión nueva de SQLite."""
    cursor = conexion_dbapi.cursor()  # type: ignore[attr-defined]
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


motor = crear_motor(obtener_configuracion().DATABASE_URL)
FabricaSesion = sessionmaker(bind=motor, expire_on_commit=False)


def obtener_sesion() -> Iterator[Session]:
    """Dependencia de FastAPI: entrega una sesión y la cierra al terminar."""
    with FabricaSesion() as sesion:
        yield sesion
