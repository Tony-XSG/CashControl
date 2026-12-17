"""Autenticación: inicio y cierre de sesión y cambio de contraseña (B10.2 a B10.4).

Capa aislada para agregar doble factor o SSO después (B10.18).
"""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import reloj
from app.models.usuarios import Sesion, Usuario
from app.security import passwords, sessions
from app.services import auditoria_service
from app.services.usuarios_service import ErrorValidacion

MENSAJE_LOGIN_FALLIDO = "Usuario o contraseña incorrectos."
MAX_INTENTOS = 5
DURACION_BLOQUEO = timedelta(minutes=15)

# Hash de una contraseña aleatoria para igualar tiempos cuando el usuario no existe.
_HASH_FALSO = passwords.hashear("hash-falso-para-igualar-tiempos-2026")


@dataclass(frozen=True)
class Cliente:
    """Datos de la petición que se guardan en sesión y auditoría."""

    ip: str | None
    user_agent: str | None


def _buscar_usuario(db: Session, username: str) -> Usuario | None:
    nombre = username.strip().lower()[:50]
    return db.scalar(select(Usuario).where(func.lower(Usuario.username) == nombre))


def _fallo(db: Session, cliente: Cliente, usuario: Usuario | None, motivo: str) -> None:
    """Audita LOGIN_FAIL. El motivo nunca incluye la contraseña."""
    auditoria_service.registrar(
        db,
        "LOGIN_FAIL",
        usuario=usuario,
        detalle=motivo,
        ip=cliente.ip,
        user_agent=cliente.user_agent,
    )


def _registrar_fallo_contrasena(usuario: Usuario) -> bool:
    """Suma un intento fallido y bloquea al quinto. Devuelve si quedó bloqueado."""
    usuario.intentos_fallidos += 1
    if usuario.intentos_fallidos >= MAX_INTENTOS:
        usuario.bloqueado_hasta = reloj.ahora() + DURACION_BLOQUEO
        usuario.intentos_fallidos = 0
        return True
    return False


def iniciar_sesion(
    db: Session, username: str, password: str, cliente: Cliente
) -> sessions.SesionNueva | None:
    """Valida credenciales. Devuelve la sesión nueva o None (mensaje único). Hace commit."""
    usuario = _buscar_usuario(db, username)
    if usuario is None:
        passwords.verificar(_HASH_FALSO, password)
        _fallo(db, cliente, None, "Usuario inexistente")
        db.commit()
        return None
    correcta = passwords.verificar(usuario.password_hash, password)
    bloqueado = usuario.bloqueado_hasta is not None and usuario.bloqueado_hasta > reloj.ahora()
    if bloqueado or not usuario.activo or not correcta:
        motivo = "Usuario bloqueado" if bloqueado else "Usuario inactivo"
        if not bloqueado and usuario.activo:
            motivo = "Contraseña incorrecta"
            if _registrar_fallo_contrasena(usuario):
                motivo = "Contraseña incorrecta; usuario bloqueado 15 minutos"
        _fallo(db, cliente, usuario, motivo)
        db.commit()
        return None
    return _exito(db, usuario, password, cliente)


def _exito(db: Session, usuario: Usuario, password: str, cliente: Cliente) -> sessions.SesionNueva:
    usuario.intentos_fallidos = 0
    usuario.bloqueado_hasta = None
    usuario.ultimo_login_en = reloj.ahora()
    if passwords.necesita_rehash(usuario.password_hash):
        usuario.password_hash = passwords.hashear(password)
    nueva = sessions.crear_sesion(db, usuario, cliente.ip, cliente.user_agent)
    auditoria_service.registrar(
        db, "LOGIN_OK", usuario=usuario, ip=cliente.ip, user_agent=cliente.user_agent
    )
    db.commit()
    return nueva


def cerrar_sesion(db: Session, sesion: Sesion, usuario: Usuario, cliente: Cliente) -> None:
    """Revoca la sesión y audita LOGOUT. Hace commit."""
    sessions.revocar(sesion)
    auditoria_service.registrar(
        db, "LOGOUT", usuario=usuario, ip=cliente.ip, user_agent=cliente.user_agent
    )
    db.commit()


def cambiar_password(
    db: Session,
    usuario: Usuario,
    actual: str,
    nueva: str,
    confirmacion: str,
    cliente: Cliente,
) -> sessions.SesionNueva:
    """Cambia la contraseña, revoca todas las sesiones y abre una nueva. Hace commit."""
    errores: list[str] = []
    if not passwords.verificar(usuario.password_hash, actual):
        errores.append("La contraseña actual no es correcta.")
    if nueva != confirmacion:
        errores.append("La nueva contraseña y su confirmación no coinciden.")
    if nueva == actual:
        errores.append("La nueva contraseña debe ser distinta de la actual.")
    errores.extend(passwords.validar_politica(nueva, usuario.username, usuario.email))
    if errores:
        raise ErrorValidacion(errores)
    usuario.password_hash = passwords.hashear(nueva)
    usuario.debe_cambiar_password = False
    usuario.password_cambiado_en = reloj.ahora()
    sessions.revocar_todas(db, usuario.id)
    sesion = sessions.crear_sesion(db, usuario, cliente.ip, cliente.user_agent)
    auditoria_service.registrar(
        db, "PASSWORD_CAMBIO", usuario=usuario, ip=cliente.ip, user_agent=cliente.user_agent
    )
    db.commit()
    return sesion


MSG_REAUTH_FALLIDA = "Tu contraseña no es correcta."
MSG_REAUTH_BLOQUEO = (
    "Tu contraseña no es correcta. Tu usuario quedó bloqueado 15 minutos "
    "y se cerraron tus sesiones."
)
MSG_USUARIO_BLOQUEADO = "Tu usuario está bloqueado temporalmente. Inténtalo más tarde."


def exigir_reautenticacion(db: Session, usuario: Usuario, password: str, cliente: Cliente) -> None:
    """Exige volver a escribir la contraseña propia (R6, B10.14).

    Único servicio para todas las acciones protegidas. Un fallo cuenta para el bloqueo de
    B10.2 y se audita como REAUTH_FAIL en una transacción propia, para que quede aunque la
    acción se deshaga. Al quinto fallo el usuario queda bloqueado 15 minutos y se revocan
    todas sus sesiones. Una contraseña vacía también cuenta (P27). La contraseña nunca se
    escribe en auditoría ni en logs.
    Debe llamarse antes de cualquier escritura de la acción.
    """
    if usuario.bloqueado_hasta is not None and usuario.bloqueado_hasta > reloj.ahora():
        raise ErrorValidacion([MSG_USUARIO_BLOQUEADO])
    if passwords.verificar(usuario.password_hash, password):
        if usuario.intentos_fallidos:
            usuario.intentos_fallidos = 0
        return
    with Session(bind=db.get_bind()) as propia:
        fila = propia.get(Usuario, usuario.id)
        if fila is None:  # pragma: no cover - el usuario en sesión siempre existe
            raise ErrorValidacion([MSG_REAUTH_FALLIDA])
        bloqueado = _registrar_fallo_contrasena(fila)
        if bloqueado:
            sessions.revocar_todas(propia, fila.id)
        auditoria_service.registrar(
            propia,
            "REAUTH_FAIL",
            usuario=fila,
            detalle="Contraseña incorrecta; usuario bloqueado 15 minutos"
            if bloqueado
            else "Contraseña incorrecta",
            ip=cliente.ip,
            user_agent=cliente.user_agent,
        )
        propia.commit()
    raise ErrorValidacion([MSG_REAUTH_BLOQUEO if bloqueado else MSG_REAUTH_FALLIDA])


def cliente_de(request: object) -> Cliente:
    """Extrae IP y navegador de una petición de Starlette."""
    cliente = getattr(request, "client", None)
    encabezados = getattr(request, "headers", {})
    return Cliente(
        ip=cliente.host if cliente else None,
        user_agent=(encabezados.get("user-agent") or "")[:255] or None,
    )
