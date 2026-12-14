"""P23: los metadatos cumplen las reglas de SQL universal (B4)."""

from sqlalchemy import (
    ARRAY,
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.types import TypeDecorator, TypeEngine

import app.models  # noqa: F401
from app.db import LONGITUD_MAXIMA_IDENTIFICADOR, metadata
from app.models.base import FechaHoraUTC

PERMITIDOS = (Integer, BigInteger, String, Text, Date, DateTime, Boolean)
PROHIBIDOS = (JSON, ARRAY, Enum, Numeric, Float)
# Tablas cuya llave primaria define B6 de otra forma.
PK_ESPECIALES = {"sesiones", "bloqueos", "rol_permisos"}


def _tipo_real(tipo: TypeEngine) -> TypeEngine:
    """Devuelve el tipo de base de un TypeDecorator."""
    return tipo.impl if isinstance(tipo, TypeDecorator) else tipo  # type: ignore[return-value]


def _columnas():
    for tabla in metadata.tables.values():
        yield from tabla.columns


def test_solo_tipos_permitidos() -> None:
    """Sin JSON, ARRAY, Enum ni Numeric; solo los tipos de B4.2."""
    for columna in _columnas():
        tipo = _tipo_real(columna.type)
        assert not isinstance(tipo, PROHIBIDOS), f"{columna.table.name}.{columna.name}"
        assert isinstance(tipo, PERMITIDOS), f"{columna.table.name}.{columna.name}"


def test_fechas_y_horas_en_utc() -> None:
    """Toda columna DateTime usa FechaHoraUTC."""
    for columna in _columnas():
        if isinstance(_tipo_real(columna.type), DateTime):
            assert isinstance(columna.type, FechaHoraUTC), f"{columna.table.name}.{columna.name}"


def test_sin_unique_en_columnas_que_admiten_nulos() -> None:
    """B4.6: ninguna restricción o índice único incluye columnas nulas."""
    for tabla in metadata.tables.values():
        unicas = [r for r in tabla.constraints if isinstance(r, UniqueConstraint)]
        grupos = [list(r.columns) for r in unicas]
        grupos += [list(i.columns) for i in tabla.indexes if i.unique]
        for grupo in grupos:
            for columna in grupo:
                assert not columna.nullable, f"UNIQUE sobre {tabla.name}.{columna.name} nula"


def test_identificadores_de_30_caracteres_o_menos() -> None:
    """B4.9: tablas, columnas, restricciones e índices con 30 caracteres o menos."""
    for tabla in metadata.tables.values():
        nombres = [tabla.name] + [c.name for c in tabla.columns]
        nombres += [r.name for r in tabla.constraints] + [i.name for i in tabla.indexes]
        for nombre in nombres:
            assert nombre, f"Restricción o índice sin nombre en {tabla.name}"
            assert len(nombre) <= LONGITUD_MAXIMA_IDENTIFICADOR, nombre


def test_columnas_indexadas_de_255_o_menos() -> None:
    """B4.9: las columnas String con índice o únicas tienen 255 caracteres como máximo."""
    for tabla in metadata.tables.values():
        indexadas = {c for i in tabla.indexes for c in i.columns}
        indexadas |= {
            c for r in tabla.constraints if isinstance(r, UniqueConstraint) for c in r.columns
        }
        for columna in indexadas:
            tipo = _tipo_real(columna.type)
            if isinstance(tipo, String):
                assert not isinstance(tipo, Text), f"Text indexado: {columna.name}"
                assert tipo.length and tipo.length <= 255, f"{tabla.name}.{columna.name}"


def test_llaves_primarias_enteras() -> None:
    """B4.5: llave primaria Integer única, salvo las tablas definidas así en B6."""
    for tabla in metadata.tables.values():
        if tabla.name in PK_ESPECIALES:
            continue
        columnas = list(tabla.primary_key.columns)
        assert len(columnas) == 1 and columnas[0].name == "id", tabla.name
        assert type(_tipo_real(columnas[0].type)) is Integer, tabla.name


def test_llaves_foraneas_con_indice() -> None:
    """B6: toda columna con llave foránea tiene índice."""
    for tabla in metadata.tables.values():
        indexadas = {i.columns[0] for i in tabla.indexes if len(i.columns) == 1}
        for llave in tabla.foreign_keys:
            assert llave.parent in indexadas, f"{tabla.name}.{llave.parent.name} sin índice"


def test_dinero_en_bigint() -> None:
    """B4.3: las columnas de dinero (centavos) son BigInteger."""
    for columna in _columnas():
        if "centavos" in columna.name:
            assert isinstance(_tipo_real(columna.type), BigInteger), columna.name


def test_check_en_lugar_de_enum() -> None:
    """B4.4: los valores restringidos usan CheckConstraint con nombre."""
    from sqlalchemy import CheckConstraint

    esperadas = {
        "ck_cargas_tipo",
        "ck_cargas_modo",
        "ck_cargas_estado",
        "ck_carga_rechazos_gravedad",
        "ck_asignaciones_es_prima",
    }
    nombres = {
        r.name
        for t in metadata.tables.values()
        for r in t.constraints
        if isinstance(r, CheckConstraint)
    }
    assert esperadas <= nombres
