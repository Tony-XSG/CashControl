"""Alta y validación de usuarios."""

import re
import secrets
import string
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.base import ahora_utc
from app.models.usuarios import Permiso, Rol, Usuario, rol_permisos
from app.security import passwords, sessions
from app.services import auditoria_service

PATRON_USERNAME = re.compile(r"^[a-z0-9._-]{3,50}$")
PATRON_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

PERMISO_ADMINISTRAR = "usuarios.administrar"
LONGITUD_TEMPORAL = 16
MENSAJE_ULTIMO_ADMIN = "No se puede desactivar ni cambiar de rol al último administrador activo."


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
    sesion: Session,
    datos: DatosUsuario,
    creado_por: Usuario | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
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
        ip=ip,
        user_agent=user_agent,
    )
    return usuario


def generar_password_temporal() -> str:
    """Contraseña temporal aleatoria que cumple la política (letras y números)."""
    alfabeto = string.ascii_letters + string.digits
    while True:
        valor = "".join(secrets.choice(alfabeto) for _ in range(LONGITUD_TEMPORAL))
        if any(c.isalpha() for c in valor) and any(c.isdigit() for c in valor):
            return valor


def listar_usuarios(sesion: Session) -> list[Usuario]:
    """Todos los usuarios ordenados por nombre de usuario."""
    return list(sesion.scalars(select(Usuario).order_by(Usuario.username)))


def listar_roles(sesion: Session) -> list[Rol]:
    """Roles disponibles."""
    return list(sesion.scalars(select(Rol).order_by(Rol.id)))


def _es_administrador(rol: Rol) -> bool:
    return any(p.codigo == PERMISO_ADMINISTRAR for p in rol.permisos)


def contar_administradores_activos(sesion: Session) -> int:
    """Usuarios activos cuyo rol tiene el permiso usuarios.administrar."""
    consulta = (
        select(func.count(func.distinct(Usuario.id)))
        .select_from(Usuario)
        .join(rol_permisos, rol_permisos.c.rol_id == Usuario.rol_id)
        .join(Permiso, Permiso.id == rol_permisos.c.permiso_id)
        .where(Usuario.activo.is_(True), Permiso.codigo == PERMISO_ADMINISTRAR)
    )
    return sesion.scalar(consulta) or 0


def _proteger_ultimo_admin(sesion: Session, usuario: Usuario, rol_nuevo: Rol | None) -> None:
    """Rechaza dejar al sistema sin administradores activos."""
    pierde = rol_nuevo is None or not _es_administrador(rol_nuevo)
    es_admin_activo = usuario.activo and _es_administrador(usuario.rol)
    if es_admin_activo and pierde and contar_administradores_activos(sesion) <= 1:
        raise ErrorValidacion([MENSAJE_ULTIMO_ADMIN])


def editar_usuario(
    sesion: Session,
    usuario: Usuario,
    nombre_completo: str,
    email: str,
    rol_codigo: str,
    actor: Usuario,
    ip: str | None = None,
    user_agent: str | None = None,
) -> None:
    """Edita nombre, correo y rol con auditoría de lo que cambió. No hace commit."""
    nombre = " ".join(nombre_completo.split())
    correo = email.strip().lower()
    errores: list[str] = []
    if not 1 <= len(nombre) <= 120:
        errores.append("El nombre completo debe tener de 1 a 120 caracteres.")
    if len(correo) > 254 or not PATRON_EMAIL.match(correo):
        errores.append("El correo no es válido.")
    elif correo != usuario.email and _existe(sesion, Usuario.email, correo):
        errores.append("Ese correo ya está registrado.")
    rol = sesion.scalar(select(Rol).where(Rol.codigo == rol_codigo))
    if rol is None:
        errores.append("El rol no existe.")
    if errores:
        raise ErrorValidacion(errores)
    if rol.id != usuario.rol_id:  # type: ignore[union-attr]
        _proteger_ultimo_admin(sesion, usuario, rol)
    antes: dict[str, Any] = {}
    despues: dict[str, Any] = {}
    for campo, valor in (("nombre_completo", nombre), ("email", correo)):
        if getattr(usuario, campo) != valor:
            antes[campo], despues[campo] = getattr(usuario, campo), valor
            setattr(usuario, campo, valor)
    if rol.id != usuario.rol_id:  # type: ignore[union-attr]
        antes["rol"], despues["rol"] = usuario.rol.codigo, rol.codigo  # type: ignore[union-attr]
        usuario.rol = rol  # type: ignore[assignment]
    if despues:
        auditoria_service.registrar(
            sesion,
            "USUARIO_EDITAR",
            usuario=actor,
            entidad="usuarios",
            entidad_id=usuario.id,
            antes=antes,
            despues=despues,
            ip=ip,
            user_agent=user_agent,
        )


def cambiar_estado(
    sesion: Session,
    usuario: Usuario,
    activo: bool,
    actor: Usuario,
    ip: str | None = None,
    user_agent: str | None = None,
) -> None:
    """Activa o desactiva. Al desactivar revoca sus sesiones. No hace commit."""
    if usuario.activo == activo:
        return
    if not activo:
        _proteger_ultimo_admin(sesion, usuario, None)
        sessions.revocar_todas(sesion, usuario.id)
    usuario.activo = activo
    auditoria_service.registrar(
        sesion,
        "USUARIO_DESACTIVAR" if not activo else "USUARIO_EDITAR",
        usuario=actor,
        entidad="usuarios",
        entidad_id=usuario.id,
        antes={"activo": not activo},
        despues={"activo": activo},
        ip=ip,
        user_agent=user_agent,
    )


def restablecer_password(
    sesion: Session,
    usuario: Usuario,
    actor: Usuario,
    ip: str | None = None,
    user_agent: str | None = None,
) -> str:
    """Asigna una contraseña temporal con cambio forzoso. Devuelve la temporal (se muestra una
    sola vez). Revoca sus sesiones y quita el bloqueo. No hace commit."""
    temporal = generar_password_temporal()
    usuario.password_hash = passwords.hashear(temporal)
    usuario.debe_cambiar_password = True
    usuario.intentos_fallidos = 0
    usuario.bloqueado_hasta = None
    usuario.password_cambiado_en = ahora_utc()
    sessions.revocar_todas(sesion, usuario.id)
    auditoria_service.registrar(
        sesion,
        "USUARIO_RESET_PASSWORD",
        usuario=actor,
        entidad="usuarios",
        entidad_id=usuario.id,
        ip=ip,
        user_agent=user_agent,
    )
    return temporal


def cerrar_sesiones(
    sesion: Session,
    usuario: Usuario,
    actor: Usuario,
    ip: str | None = None,
    user_agent: str | None = None,
) -> None:
    """Revoca todas las sesiones de un usuario. No hace commit."""
    sessions.revocar_todas(sesion, usuario.id)
    auditoria_service.registrar(
        sesion,
        "USUARIO_EDITAR",
        usuario=actor,
        entidad="usuarios",
        entidad_id=usuario.id,
        detalle="Sesiones cerradas por el administrador",
        ip=ip,
        user_agent=user_agent,
    )
