"""Siete catálogos editables con la misma forma (B6)."""

from datetime import datetime

from sqlalchemy import Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, ConCreadoEn, FechaHoraUTC, ahora_utc


class CatalogoBase(ConCreadoEn):
    """Columnas comunes. Los valores no se borran: se desactivan."""

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    valor: Mapped[str] = mapped_column(String(150), unique=True)
    descripcion: Mapped[str | None] = mapped_column(String(500))
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    orden: Mapped[int] = mapped_column(Integer, default=0)
    actualizado_en: Mapped[datetime] = mapped_column(
        FechaHoraUTC(), default=ahora_utc, onupdate=ahora_utc
    )


class CatLob(CatalogoBase, Base):
    """Líneas de negocio (LoB)."""

    __tablename__ = "cat_lob"


class CatStatus(CatalogoBase, Base):
    """Status de los comentarios."""

    __tablename__ = "cat_status"


class CatStopper(CatalogoBase, Base):
    """Motivos que detienen la aplicación del pago."""

    __tablename__ = "cat_stopper"


class CatDependency(CatalogoBase, Base):
    """De quién depende avanzar."""

    __tablename__ = "cat_dependency"


class CatOwner(CatalogoBase, Base):
    """Responsable del seguimiento (columna Responsable de la guía)."""

    __tablename__ = "cat_owner"


class CatNextAction(CatalogoBase, Base):
    """Siguiente acción."""

    __tablename__ = "cat_next_action"


class CatReferenciaAdicional(CatalogoBase, Base):
    """Referencias adicionales; cambian mes a mes."""

    __tablename__ = "cat_referencia_adicional"

    periodo: Mapped[str | None] = mapped_column(String(7))


# Catálogos por nombre de tabla, para semillas y pantallas.
CATALOGOS: dict[str, type[CatalogoBase]] = {
    modelo.__tablename__: modelo  # type: ignore[attr-defined]
    for modelo in (
        CatLob,
        CatStatus,
        CatStopper,
        CatDependency,
        CatOwner,
        CatNextAction,
        CatReferenciaAdicional,
    )
}
