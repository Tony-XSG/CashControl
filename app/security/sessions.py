"""Sesiones guardadas en la base (B10.4). La cookie lleva el token; la base, su SHA-256."""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import reloj
from app.config import obtener_configuracion
from app.models.usuarios import Sesion, Usuario

NOMBRE_COOKIE = "sid"
VIGENCIA_ABSOLUTA = timedelta(hours=12)


@dataclass(frozen=True)
class SesionNueva:
    """Resultado de crear una sesión: el token en claro solo vive aquí y en la cookie."""

    token: str
    sesion: Sesion


def hash_token(token: str) -> str:
    """SHA-256 en hexadecimal del token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def crear_sesion(
    db: Session, usuario: Usuario, ip: str | None, user_agent: str | None
) -> SesionNueva:
    """Crea una sesión nueva con token de 32 bytes y su token CSRF. No hace commit."""
    token = secrets.token_urlsafe(32)
    ahora = reloj.ahora()
    sesion = Sesion(
        id=hash_token(token),
        usuario_id=usuario.id,
        creada_en=ahora,
        ultimo_uso_en=ahora,
        expira_en=ahora + VIGENCIA_ABSOLUTA,
        csrf_token=secrets.token_urlsafe(32)[:64],
        ip=(ip or "")[:45] or None,
        user_agent=(user_agent or "")[:255] or None,
        revocada=False,
    )
    db.add(sesion)
    return SesionNueva(token=token, sesion=sesion)


def _inactividad() -> timedelta:
    return timedelta(minutes=obtener_configuracion().SESION_INACTIVIDAD_MIN)


def es_vigente(sesion: Sesion) -> bool:
    """Vigente si no está revocada, no pasó la vigencia absoluta ni la inactividad."""
    ahora = reloj.ahora()
    return (
        not sesion.revocada
        and ahora < sesion.expira_en
        and ahora - sesion.ultimo_uso_en < _inactividad()
    )


def obtener_vigente(db: Session, token: str | None) -> Sesion | None:
    """Busca la sesión del token y la devuelve si sigue vigente; si no, None."""
    if not token or len(token) > 200:
        return None
    sesion = db.get(Sesion, hash_token(token))
    if sesion is None or not es_vigente(sesion):
        return None
    return sesion


def tocar(sesion: Sesion) -> None:
    """Actualiza el último uso (renueva la ventana de inactividad)."""
    sesion.ultimo_uso_en = reloj.ahora()


def revocar(sesion: Sesion) -> None:
    """Revoca una sesión."""
    sesion.revocada = True


def revocar_todas(db: Session, usuario_id: int) -> None:
    """Revoca todas las sesiones de un usuario."""
    db.execute(
        update(Sesion)
        .where(Sesion.usuario_id == usuario_id, Sesion.revocada.is_(False))
        .values(revocada=True)
    )


def sesiones_activas(db: Session, usuario_id: int) -> list[Sesion]:
    """Sesiones vigentes del usuario, la más reciente primero."""
    ahora = reloj.ahora()
    consulta = (
        select(Sesion)
        .where(
            Sesion.usuario_id == usuario_id,
            Sesion.revocada.is_(False),
            Sesion.expira_en > ahora,
            Sesion.ultimo_uso_en > ahora - _inactividad(),
        )
        .order_by(Sesion.ultimo_uso_en.desc())
    )
    return list(db.scalars(consulta))


def poner_cookie(respuesta: object, nombre: str, valor: str) -> None:
    """Cookie HttpOnly, SameSite Strict y Secure cuando ENTORNO es produccion."""
    respuesta.set_cookie(  # type: ignore[attr-defined]
        nombre,
        valor,
        httponly=True,
        samesite="strict",
        secure=obtener_configuracion().es_produccion,
        path="/",
    )
