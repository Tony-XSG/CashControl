"""Bitácora de auditoría (B6, B13). Solo se inserta; ningún flujo la actualiza ni la borra."""

from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, FechaHoraUTC, ahora_utc


class Auditoria(Base):
    """Fila de auditoría. movimiento_id no tiene FK para sobrevivir a reemplazos del histórico."""

    __tablename__ = "auditoria"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ocurrido_en: Mapped[datetime] = mapped_column(FechaHoraUTC(), default=ahora_utc, index=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    username: Mapped[str | None] = mapped_column(String(50))
    accion: Mapped[str] = mapped_column(String(40), index=True)
    entidad: Mapped[str | None] = mapped_column(String(30))
    entidad_id: Mapped[int | None] = mapped_column(Integer)
    movimiento_id: Mapped[int | None] = mapped_column(Integer, index=True)
    antes: Mapped[str | None] = mapped_column(Text)
    despues: Mapped[str | None] = mapped_column(Text)
    detalle: Mapped[str | None] = mapped_column(String(500))
    ip: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(255))
