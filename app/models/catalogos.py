"""Siete catálogos editables con la misma forma (B6)."""

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.elements import conv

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

    # Prefijo de las referencias de su cierre (CPE, LCF EVT, PAT-CONS). Varias LoB lo comparten.
    codigo_cierre: Mapped[str | None] = mapped_column(String(30))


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


ESTADOS_CIERRE = ("abierto", "cerrado")
ORIGENES_CIERRE = ("cierre", "historico")


class CatReferenciaAdicional(CatalogoBase, Base):
    """Additional Reference: cada valor es un cierre de bancos (Cambio 1).

    Nacen en Cierre de bancos (origen cierre) o en la carga histórica (origen historico,
    siempre cerrados). El valor se genera con app.services.referencias.formar.
    """

    __tablename__ = "cat_referencia_adicional"
    # Nombres explícitos: con el prefijo de la convención pasarían de 30 caracteres (B4.9).
    __table_args__ = (
        CheckConstraint("estado IN ('abierto', 'cerrado')", name=conv("ck_refadic_estado")),
        CheckConstraint("origen IN ('cierre', 'historico')", name=conv("ck_refadic_origen")),
        CheckConstraint(
            "origen = 'historico' OR periodo IS NOT NULL", name=conv("ck_refadic_periodo")
        ),
        Index(None, "periodo", "lob_codigo"),
    )

    # Mes en que se concilia (AAAA-MM); obligatorio cuando origen es cierre.
    periodo: Mapped[str | None] = mapped_column(String(7))
    lob_codigo: Mapped[str | None] = mapped_column(String(30))
    numero_b: Mapped[int | None] = mapped_column(Integer)
    es_extraordinario: Mapped[bool] = mapped_column(Boolean, default=False)
    sufijo_extraordinario: Mapped[str | None] = mapped_column(String(60))
    estado: Mapped[str] = mapped_column(String(10), default="abierto")
    origen: Mapped[str] = mapped_column(String(10), default="cierre")
    nota: Mapped[str | None] = mapped_column(String(300))
    creado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    cerrado_en: Mapped[datetime | None] = mapped_column(FechaHoraUTC())
    cerrado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)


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
