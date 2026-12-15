"""Clase base declarativa, tipo de fecha y hora en UTC y columnas comunes."""

from datetime import UTC, datetime

from sqlalchemy import DateTime, Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from app import reloj
from app.db import metadata


def ahora_utc() -> datetime:
    """Devuelve el instante actual en UTC con zona horaria (reloj inyectable)."""
    return reloj.ahora()


class FechaHoraUTC(TypeDecorator[datetime]):
    """DateTime portable que siempre guarda UTC sin zona y devuelve UTC con zona.

    Se guarda sin zona horaria porque no todos los motores la soportan igual (B4.2).
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, valor: datetime | None, dialecto: Dialect) -> datetime | None:
        """Convierte a UTC y quita la zona antes de guardar."""
        if valor is None:
            return None
        if valor.tzinfo is None:
            raise ValueError("Las fechas y horas deben llevar zona horaria (se guardan en UTC).")
        return valor.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, valor: datetime | None, dialecto: Dialect) -> datetime | None:
        """Marca como UTC el valor leído."""
        if valor is None:
            return None
        return valor.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    """Base de los modelos; usa la convención de nombres de app.db."""

    metadata = metadata


class ConCreadoEn:
    """Agrega la columna creado_en (UTC) a una tabla."""

    creado_en: Mapped[datetime] = mapped_column(FechaHoraUTC(), default=ahora_utc)
