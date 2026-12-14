"""Alta y validación de usuarios."""

import re
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.base import ahora_utc
from app.models.usuarios import Rol, Usuario
from app.security import passwords
from app.services import auditoria_service

PATRON_USERNAME = re.compile(r"^[a-z0-9._-]{3,50}$")
PATRON_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# TODO fase 3: editar, desactivar, restablecer contraseña y cerrar sesiones (B12 Usuarios).


class ErrorValidacion(ValueError):
    """Error de datos de entrada con la lista de mensajes para el usuario."""

    def __init__(self, errores: list[str]) -> None:
        super().__init__("; ".join(errores))
        self.errores = errores


@dataclass(frozen=True)
class DatosUsuario:
    """Datos para crear un usuario."""

    username: str
    nombre_completo: str
    email: str
    password: str
    rol_codigo: str
    debe_cambiar_password: bool = True


def normalizar(datos: DatosUsuario) -> DatosUsuario:
    """Recorta espacios y pasa usuario y correo a minúsculas."""
    return DatosUsuario(
        username=datos.username.strip().lower(),
        nombre_completo=" ".join(datos.nombre_completo.split()),
        email=datos.email.strip().lower(),
        password=datos.password,
        rol_codigo=datos.rol_codigo,
        debe_cambiar_password=datos.debe_cambiar_password,
    )


def validar_datos(sesion: Session, datos: DatosUsuario) -> list[str]:
    """Valida formato, unicidad y política de contraseña. Devuelve los errores."""
    errores: list[str] = []
    if not PATRON_USERNAME.match(datos.username):
        errores.append("El usuario debe tener de 3 a 50 caracteres: a-z, 0-9, punto, guion o _.")
    if not 1 <= len(datos.nombre_completo) <= 120:
        errores.append("El nombre completo debe tener de 1 a 120 caracteres.")
    if len(datos.email) > 254 or not PATRON_EMAIL.match(datos.email):
        errores.append("El correo no es válido.")
    if _existe(sesion, Usuario.username, datos.username):
        errores.append("Ese usuario ya existe.")
    if _existe(sesion, Usuario.email, datos.email):
        errores.append("Ese correo ya está registrado.")
    errores.extend(passwords.validar_politica(datos.password, datos.username, datos.email))
    return errores


def _existe(sesion: Session, columna: object, valor: str) -> bool:
    """Indica si ya hay un usuario con ese valor (sin distinguir mayúsculas)."""
    consulta = select(func.count()).select_from(Usuario).where(func.lower(columna) == valor)
    return (sesion.scalar(consulta) or 0) > 0


def crear_usuario(
    sesion: Session, datos: DatosUsuario, creado_por: Usuario | None = None
) -> Usuario:
    """Crea el usuario y su auditoría en la transacción actual. No hace commit."""
    datos = normalizar(datos)
    errores = validar_datos(sesion, datos)
    rol = sesion.scalar(select(Rol).where(Rol.codigo == datos.rol_codigo))
    if rol is None:
        errores.append(f"No existe el rol {datos.rol_codigo}.")
    if errores:
        raise ErrorValidacion(errores)
    usuario = Usuario(
        username=datos.username,
        nombre_completo=datos.nombre_completo,
        email=datos.email,
        password_hash=passwords.hashear(datos.password),
        rol_id=rol.id,  # type: ignore[union-attr]
        debe_cambiar_password=datos.debe_cambiar_password,
        password_cambiado_en=ahora_utc(),
        creado_por_id=creado_por.id if creado_por else None,
    )
    sesion.add(usuario)
    sesion.flush()
    auditoria_service.registrar(
        sesion,
        "USUARIO_CREAR",
        usuario=creado_por,
        entidad="usuarios",
        entidad_id=usuario.id,
        despues={
            "username": usuario.username,
            "nombre_completo": usuario.nombre_completo,
            "email": usuario.email,
            "rol": datos.rol_codigo,
        },
    )
    return usuario
