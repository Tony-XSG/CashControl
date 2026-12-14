"""Comentarios de seguimiento por asignación (B6, B8.3). No se editan ni se borran."""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, ConCreadoEn, FechaHoraUTC


class Comentario(ConCreadoEn, Base):
    """Comentario. Una corrección es un comentario nuevo; el administrador puede anularlo."""

    __tablename__ = "comentarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    asignacion_id: Mapped[int] = mapped_column(ForeignKey("asignaciones.id"), index=True)
    status_id: Mapped[int] = mapped_column(ForeignKey("cat_status.id"), index=True)
    stopper_id: Mapped[int | None] = mapped_column(ForeignKey("cat_stopper.id"), index=True)
    dependency_id: Mapped[int | None] = mapped_column(ForeignKey("cat_dependency.id"), index=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("cat_owner.id"), index=True)
    next_action_id: Mapped[int | None] = mapped_column(ForeignKey("cat_next_action.id"), index=True)
    responsable_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    fecha_comentario: Mapped[datetime] = mapped_column(FechaHoraUTC())
    fecha_objetivo: Mapped[date | None] = mapped_column(Date)
    comentario: Mapped[str] = mapped_column(String(4000))
    soporte: Mapped[str | None] = mapped_column(String(1000))
    anulado: Mapped[bool] = mapped_column(Boolean, default=False)
    anulado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    anulado_en: Mapped[datetime | None] = mapped_column(FechaHoraUTC())
    motivo_anulacion: Mapped[str | None] = mapped_column(String(300))
