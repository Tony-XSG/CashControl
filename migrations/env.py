"""Entorno de Alembic: toma la URL de la configuración y usa render_as_batch."""

from logging.config import fileConfig

from alembic import context

import app.models  # noqa: F401  Registra todas las tablas en los metadatos.
from app.config import obtener_configuracion
from app.db import crear_motor
from app.models.base import Base, FechaHoraUTC

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# TODO fase 8: en producción las migraciones usan un usuario con permisos de DDL
# distinto del usuario de la aplicación (B10.17).


def renderizar_tipo(tipo: str, objeto: object, contexto: object) -> str | bool:
    """Escribe FechaHoraUTC como sa.DateTime() para que la migración no dependa de app."""
    if tipo == "type" and isinstance(objeto, FechaHoraUTC):
        return "sa.DateTime()"
    return False


def _url_base_datos() -> str:
    """URL de la base: la de alembic.ini si se fijó (pruebas) o DATABASE_URL del entorno."""
    return config.get_main_option("sqlalchemy.url") or obtener_configuracion().DATABASE_URL


def ejecutar_sin_conexion() -> None:
    """Genera el SQL de las migraciones sin conectarse a la base."""
    context.configure(
        url=_url_base_datos(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
        render_item=renderizar_tipo,
    )
    with context.begin_transaction():
        context.run_migrations()


def ejecutar_con_conexion() -> None:
    """Aplica las migraciones conectándose a la base."""
    motor = crear_motor(_url_base_datos(), sin_pool=True)
    with motor.connect() as conexion:
        context.configure(
            connection=conexion,
            target_metadata=target_metadata,
            render_as_batch=True,
            render_item=renderizar_tipo,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    ejecutar_sin_conexion()
else:
    ejecutar_con_conexion()
