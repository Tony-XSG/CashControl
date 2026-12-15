"""Control de acceso por permisos (B9). Cada ruta declara su permiso; lo demás se deniega."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy.orm import Session

from app.db import obtener_sesion
from app.models.usuarios import Sesion, Usuario
from app.security import csrf, sessions

RUTA_CAMBIO_PASSWORD = "/cuenta/password"
Db = Annotated[Session, Depends(obtener_sesion)]


class NoAutenticado(Exception):
    """No hay sesión vigente: se redirige al inicio de sesión."""


class CambioPasswordPendiente(Exception):
    """El usuario debe cambiar su contraseña antes de usar el sistema (B10.3)."""


@dataclass
class Contexto:
    """Usuario en sesión y lo que puede hacer."""

    usuario: Usuario
    sesion: Sesion
    permisos: frozenset[str] = field(default_factory=frozenset)

    def puede(self, permiso: str) -> bool:
        """Indica si el usuario tiene el permiso."""
        return permiso in self.permisos


def ip_cliente(request: Request) -> str | None:
    """IP del cliente según el servidor ASGI."""
    return request.client.host if request.client else None


def cargar_contexto(request: Request, db: Session) -> Contexto | None:
    """Lee la cookie, valida la sesión y el usuario. Renueva el último uso."""
    sesion = sessions.obtener_vigente(db, request.cookies.get(sessions.NOMBRE_COOKIE))
    if sesion is None:
        return None
    usuario = db.get(Usuario, sesion.usuario_id)
    if usuario is None or not usuario.activo:
        return None
    sessions.tocar(sesion)
    db.commit()
    permisos = frozenset(p.codigo for p in usuario.rol.permisos)
    return Contexto(usuario=usuario, sesion=sesion, permisos=permisos)


def _denegar(request: Request, db: Session, contexto: Contexto, permiso: str) -> None:
    """Registra ACCESO_DENEGADO y responde 403."""
    from app.services import auditoria_service

    auditoria_service.registrar(
        db,
        "ACCESO_DENEGADO",
        usuario=contexto.usuario,
        detalle=f"{request.method} {request.url.path} requiere {permiso}"[:500],
        ip=ip_cliente(request),
        user_agent=request.headers.get("user-agent"),
    )
    db.commit()
    raise HTTPException(status_code=403, detail="No tienes permiso para esta acción.")


def requiere_permiso(
    permiso: str, permitir_cambio_pendiente: bool = False
) -> Callable[..., Awaitable[Contexto]]:
    """Dependencia que exige sesión, permiso y, en métodos que modifican, el token CSRF."""

    async def dependencia(request: Request, db: Db) -> Contexto:
        contexto = cargar_contexto(request, db)
        if contexto is None:
            raise NoAutenticado()
        request.state.contexto = contexto
        if contexto.usuario.debe_cambiar_password and not permitir_cambio_pendiente:
            raise CambioPasswordPendiente()
        if not contexto.puede(permiso):
            _denegar(request, db, contexto, permiso)
        await csrf.exigir(request, contexto.sesion.csrf_token)
        return contexto

    dependencia.permiso_requerido = permiso  # type: ignore[attr-defined]
    return dependencia


def ruta_publica() -> Callable[[], None]:
    """Marca una ruta como pública (sin sesión). Solo login, salud y errores."""

    def dependencia() -> None:
        return None

    dependencia.ruta_publica = True  # type: ignore[attr-defined]
    return dependencia


def permiso_de_ruta(ruta: APIRoute) -> str | None:
    """Permiso declarado por la ruta, o None si es pública."""
    for dependencia in ruta.dependant.dependencies:
        llamada = dependencia.call
        if getattr(llamada, "ruta_publica", False):
            return None
        permiso = getattr(llamada, "permiso_requerido", None)
        if permiso:
            return permiso
    raise RuntimeError(f"La ruta {ruta.path} no declara permiso ni es pública.")


def rutas_api(aplicacion: FastAPI) -> list[tuple[str, frozenset[str], APIRoute]]:
    """(ruta efectiva, métodos, ruta original) de todas las rutas, incluidos los routers."""
    resultado = []
    for contexto in iter_route_contexts(aplicacion.routes):
        ruta = contexto.original_route
        if isinstance(ruta, APIRoute):
            camino = contexto.path or ruta.path
            resultado.append((camino, frozenset(contexto.methods or ruta.methods), ruta))
    return resultado


def verificar_rutas(aplicacion: FastAPI) -> None:
    """Al arrancar: toda ruta debe declarar permiso o ser pública (denegar por defecto)."""
    for _, _, ruta in rutas_api(aplicacion):
        permiso_de_ruta(ruta)
