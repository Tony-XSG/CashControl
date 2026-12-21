"""Pruebas de la migración inicial de Alembic."""

from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from app.db import crear_motor, metadata
from tests.conftest import EN_POSTGRES, URL_POSTGRES

RAIZ = Path(__file__).resolve().parents[2]


def _config(url: str) -> Config:
    """Configuración de Alembic apuntando a una base de prueba."""
    config = Config(str(RAIZ / "alembic.ini"))
    config.set_main_option("script_location", str(RAIZ / "migrations"))
    config.set_main_option("sqlalchemy.url", url)
    return config


def test_upgrade_crea_todo_y_downgrade_lo_revierte(tmp_path: Path) -> None:
    """upgrade head crea las 20 tablas iguales a los modelos; downgrade base las borra.

    Con --db=postgres corre sobre PostgreSQL (Alembic migra en PostgreSQL).
    """
    if EN_POSTGRES:
        url = URL_POSTGRES
        previo = crear_motor(url)
        metadata.drop_all(previo)
        with previo.begin() as conexion:
            conexion.execute(text("DROP TABLE IF EXISTS alembic_version"))
        previo.dispose()
    else:
        url = f"sqlite:///{(tmp_path / 'migracion.db').as_posix()}"
    config = _config(url)
    motor = crear_motor(url)

    command.upgrade(config, "head")
    tablas = set(inspect(motor).get_table_names()) - {"alembic_version"}
    assert tablas == set(metadata.tables)
    assert len(tablas) == 20
    with motor.connect() as conexion:
        diferencias = compare_metadata(MigrationContext.configure(conexion), metadata)
    assert diferencias == []

    command.downgrade(config, "base")
    assert set(inspect(motor).get_table_names()) == {"alembic_version"}
    if EN_POSTGRES:
        with motor.begin() as conexion:
            conexion.execute(text("DROP TABLE alembic_version"))
    motor.dispose()
