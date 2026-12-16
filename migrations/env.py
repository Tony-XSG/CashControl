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
    es_sqlite = motor.dialect.name == "sqlite"
    with motor.connect() as conexion:
        if es_sqlite:
            # SQLite recrea las tablas en modo batch (DROP + RENAME): con datos, las llaves
            # foráneas activas impedirían el DROP. Se apagan durante la migración y al final
            # se comprueba que no quedó ninguna referencia rota.
            conexion.exec_driver_sql("PRAGMA foreign_keys=OFF")
            conexion.commit()
        context.configure(
            connection=conexion,
            target_metadata=target_metadata,
            render_as_batch=True,
            render_item=renderizar_tipo,
        )
        with context.begin_transaction():
            context.run_migrations()
        if es_sqlite:
            rotas = conexion.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
            conexion.exec_driver_sql("PRAGMA foreign_keys=ON")
            conexion.commit()
            if rotas:
                raise RuntimeError(f"La migración dejó {len(rotas)} llaves foráneas rotas.")


if context.is_offline_mode():
    ejecutar_sin_conexion()
else:
    ejecutar_con_conexion()
