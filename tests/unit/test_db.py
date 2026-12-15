"""Pruebas de la capa de base de datos."""

from pathlib import Path

import pytest
from sqlalchemy import CheckConstraint, Column, ForeignKey, Index, Integer, String, Table

from app.db import LONGITUD_MAXIMA_IDENTIFICADOR, acortar_nombre, crear_motor, metadata


def test_acortar_nombre_respeta_30_caracteres() -> None:
    """Los nombres largos se acortan a 30 caracteres de forma estable."""
    largo = "ix_asignaciones_referencia_adicional_id_movimiento"
    corto = acortar_nombre(largo)
    assert len(corto) <= LONGITUD_MAXIMA_IDENTIFICADOR
    assert corto == acortar_nombre(largo)
    assert acortar_nombre("ix_corto") == "ix_corto"


def test_convencion_de_nombres_aplica_a_restricciones_e_indices() -> None:
    """Índices y restricciones reciben nombres de 30 caracteres o menos."""
    from sqlalchemy import MetaData

    prueba = MetaData(naming_convention=metadata.naming_convention)
    Table("tabla_padre_de_prueba", prueba, Column("id", Integer, primary_key=True))
    hija = Table(
        "hija_con_nombre_largo",
        prueba,
        Column("id", Integer, primary_key=True),
        Column("tabla_padre_de_prueba_id", ForeignKey("tabla_padre_de_prueba.id")),
        Column("valor_restringido", String(10)),
        CheckConstraint("valor_restringido IN ('a', 'b')", name="valor"),
    )
    Index(None, hija.c.tabla_padre_de_prueba_id, hija.c.valor_restringido)
    nombres = [r.name for r in hija.constraints] + [i.name for i in hija.indexes]
    assert "ck_hija_con_nombre_largo_valor" in nombres
    for nombre in nombres:
        assert len(nombre) <= LONGITUD_MAXIMA_IDENTIFICADOR, nombre


@pytest.mark.solo_sqlite
def test_sqlite_activa_llaves_foraneas(tmp_path: Path) -> None:
    """Cada conexión SQLite tiene PRAGMA foreign_keys=ON (B4.12)."""
    motor = crear_motor(f"sqlite:///{(tmp_path / 'fk.db').as_posix()}")
    with motor.connect() as conexion:
        # Consulta de diagnóstico propia de SQLite, solo en pruebas.
        valor = conexion.exec_driver_sql("PRAGMA foreign_keys").scalar()
    motor.dispose()
    assert valor == 1
