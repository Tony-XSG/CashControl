"""Modelos de datos. Se importan todos para que Alembic vea sus tablas."""

from app.models.auditoria import Auditoria
from app.models.base import Base
from app.models.cargas import Carga, CargaRechazo
from app.models.catalogos import (
    CATALOGOS,
    CatDependency,
    CatLob,
    CatNextAction,
    CatOwner,
    CatReferenciaAdicional,
    CatStatus,
    CatStopper,
)
from app.models.comentarios import Comentario
from app.models.movimientos import Asignacion, Movimiento, SolicitudPrima
from app.models.usuarios import Bloqueo, Permiso, Rol, Sesion, Usuario, rol_permisos

__all__ = [
    "CATALOGOS",
    "Asignacion",
    "Auditoria",
    "Base",
    "Bloqueo",
    "Carga",
    "CargaRechazo",
    "CatDependency",
    "CatLob",
    "CatNextAction",
    "CatOwner",
    "CatReferenciaAdicional",
    "CatStatus",
    "CatStopper",
    "Comentario",
    "Movimiento",
    "Permiso",
    "Rol",
    "Sesion",
    "SolicitudPrima",
    "Usuario",
    "rol_permisos",
]
