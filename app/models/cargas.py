"""Tablas de cargas de Excel y sus rechazos (B6)."""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, ConCreadoEn, FechaHoraUTC

TIPOS_CARGA = ("diaria", "historica")
MODOS_CARGA = ("agregar", "reemplazar")
ESTADOS_CARGA = ("previa", "confirmada", "cancelada", "fallida", "expirada")
GRAVEDADES = ("error", "aviso")


def _lista_sql(valores: tuple[str, ...]) -> str:
    """Convierte una tupla de constantes en la lista de un IN de SQL."""
    return ", ".join(f"'{v}'" for v in valores)


class Carga(ConCreadoEn, Base):
    """Una carga de archivo: vista previa, confirmación o cancelación."""

    __tablename__ = "cargas"
    __table_args__ = (
        CheckConstraint(f"tipo IN ({_lista_sql(TIPOS_CARGA)})", name="tipo"),
        CheckConstraint(f"modo IS NULL OR modo IN ({_lista_sql(MODOS_CARGA)})", name="modo"),
        CheckConstraint(f"estado IN ({_lista_sql(ESTADOS_CARGA)})", name="estado"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tipo: Mapped[str] = mapped_column(String(20))
    modo: Mapped[str | None] = mapped_column(String(20))
    estado: Mapped[str] = mapped_column(String(20))
    nombre_archivo: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    confirmada_en: Mapped[datetime | None] = mapped_column(FechaHoraUTC())
    filas_leidas: Mapped[int] = mapped_column(Integer, default=0)
    filas_rechazadas: Mapped[int] = mapped_column(Integer, default=0)
    movs_nuevos: Mapped[int] = mapped_column(Integer, default=0)
    movs_omitidos_exactos: Mapped[int] = mapped_column(Integer, default=0)
    movs_omitidos_flexibles: Mapped[int] = mapped_column(Integer, default=0)
    movs_omitidos_eliminados: Mapped[int] = mapped_column(Integer, default=0)
    asignaciones_creadas: Mapped[int] = mapped_column(Integer, default=0)
    avisos: Mapped[int] = mapped_column(Integer, default=0)
    ruta_temporal: Mapped[str | None] = mapped_column(String(500))

    rechazos: Mapped[list["CargaRechazo"]] = relationship(back_populates="carga")


class CargaRechazo(ConCreadoEn, Base):
    """Fila rechazada o aviso de una carga."""

    __tablename__ = "carga_rechazos"
    __table_args__ = (CheckConstraint(f"gravedad IN ({_lista_sql(GRAVEDADES)})", name="gravedad"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    carga_id: Mapped[int] = mapped_column(ForeignKey("cargas.id"), index=True)
    fila_archivo: Mapped[int | None] = mapped_column(Integer)
    campo: Mapped[str | None] = mapped_column(String(60))
    motivo: Mapped[str] = mapped_column(String(300))
    gravedad: Mapped[str] = mapped_column(String(10))

    carga: Mapped[Carga] = relationship(back_populates="rechazos")
