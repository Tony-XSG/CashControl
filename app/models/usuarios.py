"""Tablas de seguridad: roles, permisos, usuarios, sesiones y bloqueos (B6)."""

from datetime import datetime

from sqlalchemy import Boolean, Column, ForeignKey, Integer, String, Table
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, ConCreadoEn, FechaHoraUTC, ahora_utc

rol_permisos = Table(
    "rol_permisos",
    Base.metadata,
    Column("rol_id", ForeignKey("roles.id"), primary_key=True, index=True),
    Column("permiso_id", ForeignKey("permisos.id"), primary_key=True, index=True),
    Column("creado_en", FechaHoraUTC(), default=ahora_utc, nullable=False),
)


class Rol(ConCreadoEn, Base):
    """Rol de usuario (admin_bancos, analista, lectura)."""

    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(30), unique=True)
    nombre: Mapped[str] = mapped_column(String(60))
    descripcion: Mapped[str | None] = mapped_column(String(300))

    permisos: Mapped[list["Permiso"]] = relationship(secondary=rol_permisos)


class Permiso(ConCreadoEn, Base):
    """Permiso atómico que se verifica en cada ruta (B9)."""

    __tablename__ = "permisos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(60), unique=True)
    descripcion: Mapped[str] = mapped_column(String(200))


class Usuario(ConCreadoEn, Base):
    """Usuario del sistema. No se borra: se desactiva."""

    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    nombre_completo: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    rol_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), index=True)
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    debe_cambiar_password: Mapped[bool] = mapped_column(Boolean, default=True)
    intentos_fallidos: Mapped[int] = mapped_column(Integer, default=0)
    bloqueado_hasta: Mapped[datetime | None] = mapped_column(FechaHoraUTC())
    ultimo_login_en: Mapped[datetime | None] = mapped_column(FechaHoraUTC())
    password_cambiado_en: Mapped[datetime | None] = mapped_column(FechaHoraUTC())
    creado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)

    rol: Mapped[Rol] = relationship()


class Sesion(Base):
    """Sesión iniciada. El id es el SHA-256 del token; el token solo vive en la cookie."""

    __tablename__ = "sesiones"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    creada_en: Mapped[datetime] = mapped_column(FechaHoraUTC(), default=ahora_utc)
    ultimo_uso_en: Mapped[datetime] = mapped_column(FechaHoraUTC(), default=ahora_utc)
    expira_en: Mapped[datetime] = mapped_column(FechaHoraUTC())
    csrf_token: Mapped[str] = mapped_column(String(64))
    ip: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    revocada: Mapped[bool] = mapped_column(Boolean, default=False)


class Bloqueo(ConCreadoEn, Base):
    """Bloqueo con nombre para impedir operaciones simultáneas (por ejemplo, dos cargas)."""

    __tablename__ = "bloqueos"

    nombre: Mapped[str] = mapped_column(String(50), primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    expira_en: Mapped[datetime] = mapped_column(FechaHoraUTC())
