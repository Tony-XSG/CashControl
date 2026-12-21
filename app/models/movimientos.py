"""Núcleo del negocio: movimientos del banco y sus asignaciones (B6)."""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, ConCreadoEn, FechaHoraUTC, ahora_utc

VALORES_PRIMA = ("Prima", "No Prima")


class Movimiento(ConCreadoEn, Base):
    """Movimiento tal como llegó al banco. El dinero va en centavos (B4.3)."""

    __tablename__ = "movimientos"
    __table_args__ = (
        Index(None, "account_number", "post_date"),
        Index(None, "monto_original_centavos", "post_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    carga_id: Mapped[int | None] = mapped_column(ForeignKey("cargas.id"), index=True)
    legacy_id: Mapped[int | None] = mapped_column(Integer, index=True)
    hash_clave: Mapped[str] = mapped_column(String(80), unique=True)
    account: Mapped[int | None] = mapped_column(Integer)
    trc_number: Mapped[str | None] = mapped_column(String(50))
    account_number: Mapped[str | None] = mapped_column(String(40))
    account_type: Mapped[str | None] = mapped_column(String(60))
    account_name: Mapped[str | None] = mapped_column(String(200))
    post_date: Mapped[date] = mapped_column(Date, index=True)
    reference: Mapped[str | None] = mapped_column(String(500))
    descripcion_banco: Mapped[str | None] = mapped_column(Text)
    tipo_banco: Mapped[str | None] = mapped_column(String(500))
    texto_banco: Mapped[str | None] = mapped_column(Text)
    monto_original_centavos: Mapped[int] = mapped_column(BigInteger)
    moneda: Mapped[str] = mapped_column(String(3), default="USD")
    por_confirmar: Mapped[bool] = mapped_column(Boolean, default=False)
    monto_confirmado: Mapped[bool] = mapped_column(Boolean, default=False)
    correo_confirmacion_asunto: Mapped[str | None] = mapped_column(String(500))
    confirmado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    confirmado_en: Mapped[datetime | None] = mapped_column(FechaHoraUTC())
    requiere_revision: Mapped[bool] = mapped_column(Boolean, default=False)
    nota_revision: Mapped[str | None] = mapped_column(String(500))
    eliminado: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    eliminado_en: Mapped[datetime | None] = mapped_column(FechaHoraUTC())
    eliminado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    motivo_eliminacion: Mapped[str | None] = mapped_column(String(300))
    actualizado_en: Mapped[datetime | None] = mapped_column(FechaHoraUTC(), onupdate=ahora_utc)
    actualizado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)

    asignaciones: Mapped[list["Asignacion"]] = relationship(
        back_populates="movimiento", order_by="Asignacion.orden"
    )


class Asignacion(ConCreadoEn, Base):
    """Parte de un movimiento (una fila de la hoja CC). Todo movimiento tiene al menos una."""

    __tablename__ = "asignaciones"
    __table_args__ = (
        UniqueConstraint("movimiento_id", "orden"),
        CheckConstraint(
            "es_prima IS NULL OR es_prima IN ('Prima', 'No Prima')",
            name="es_prima",
        ),
        Index(None, "lob_id", "referencia_adicional_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    movimiento_id: Mapped[int] = mapped_column(ForeignKey("movimientos.id"), index=True)
    orden: Mapped[int] = mapped_column(Integer)
    lob_id: Mapped[int | None] = mapped_column(ForeignKey("cat_lob.id"), index=True)
    es_prima: Mapped[str | None] = mapped_column(String(10))
    referencia_adicional_id: Mapped[int | None] = mapped_column(
        ForeignKey("cat_referencia_adicional.id"), index=True
    )
    sin_comprobante: Mapped[bool] = mapped_column(Boolean, default=False)
    policy_number: Mapped[str | None] = mapped_column(String(100))
    insured: Mapped[str | None] = mapped_column(String(300))
    monto_centavos: Mapped[int] = mapped_column(BigInteger)
    actualizado_en: Mapped[datetime | None] = mapped_column(FechaHoraUTC(), onupdate=ahora_utc)
    actualizado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    # Cuándo y quién identificó la LoB y asignó la referencia (Cambio 1, sección 4).
    lob_asignado_en: Mapped[datetime | None] = mapped_column(FechaHoraUTC())
    lob_asignado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    ref_asignada_en: Mapped[datetime | None] = mapped_column(FechaHoraUTC())
    ref_asignada_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)

    movimiento: Mapped[Movimiento] = relationship(back_populates="asignaciones")


ESTADOS_SOLICITUD_PRIMA = ("pendiente", "aprobada", "rechazada", "cancelada")


class SolicitudPrima(ConCreadoEn, Base):
    """Cambio de Prima pedido por quien no puede aprobarlo (ajuste del 2026-12-20).

    El valor de la asignación no cambia hasta que el administrador aprueba. Si la parte se
    elimina al separar, la solicitud queda cancelada y conserva el movimiento para el historial.
    """

    __tablename__ = "solicitudes_prima"
    __table_args__ = (
        CheckConstraint(
            "estado IN ('pendiente', 'aprobada', 'rechazada', 'cancelada')",
            name="estado",
        ),
        Index(None, "estado", "asignacion_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    asignacion_id: Mapped[int | None] = mapped_column(
        ForeignKey("asignaciones.id", ondelete="SET NULL"), index=True
    )
    movimiento_id: Mapped[int] = mapped_column(ForeignKey("movimientos.id"), index=True)
    valor_anterior: Mapped[str | None] = mapped_column(String(10))
    valor_nuevo: Mapped[str | None] = mapped_column(String(10))
    estado: Mapped[str] = mapped_column(String(10), default="pendiente")
    solicitado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    resuelto_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    resuelto_en: Mapped[datetime | None] = mapped_column(FechaHoraUTC())
    nota_resolucion: Mapped[str | None] = mapped_column(String(300))
