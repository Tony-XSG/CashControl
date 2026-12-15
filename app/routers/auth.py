"""Inicio y cierre de sesión."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.plantillas import render
from app.security import csrf, ratelimit, sessions
from app.security.entradas import TextoLimpio, validar_formulario
from app.security.permisos import (
    RUTA_CAMBIO_PASSWORD,
    Contexto,
    Db,
    cargar_contexto,
    requiere_permiso,
    ruta_publica,
)
from app.services import auth_service

router = APIRouter()


class FormLogin(BaseModel):
    """Datos del formulario de inicio de sesión."""

    username: Annotated[TextoLimpio, Field(min_length=1, max_length=50)]
    password: Annotated[str, Field(min_length=1, max_length=256)]


def _pantalla_login(request: Request, mensaje: str | None, status_code: int = 200) -> Response:
    """Muestra el formulario con un token CSRF previo en cookie."""
    token = csrf.nuevo_token_previo()
    respuesta = render(
        request, "login.html", {"mensaje": mensaje}, status_code=status_code, csrf=token
    )
    sessions.poner_cookie(respuesta, csrf.COOKIE_PREVIA, token)
    return respuesta


@router.get("/login", dependencies=[Depends(ruta_publica())])
def ver_login(request: Request, db: Db) -> Response:
    """Pantalla de inicio de sesión."""
    if cargar_contexto(request, db) is not None:
        return RedirectResponse("/", status_code=303)
    return _pantalla_login(request, None)


@router.post("/login", dependencies=[Depends(ruta_publica())])
async def iniciar_sesion(request: Request, db: Db) -> Response:
    """Valida credenciales con límite por IP, CSRF previo y mensaje único."""
    cliente = auth_service.cliente_de(request)
    if not ratelimit.limite_login_ip.permitir(cliente.ip or "desconocida"):
        return _pantalla_login(request, "Demasiados intentos. Espera un minuto.", 429)
    if not csrf.coinciden(
        request.cookies.get(csrf.COOKIE_PREVIA), await csrf.token_enviado(request)
    ):
        return _pantalla_login(request, "La sesión del formulario caducó. Intenta de nuevo.", 403)
    formulario = await request.form()
    datos, _ = validar_formulario(FormLogin, dict(formulario))
    nueva = None
    if datos is not None:
        nueva = auth_service.iniciar_sesion(db, datos.username, datos.password, cliente)
    if nueva is None:
        return _pantalla_login(request, auth_service.MENSAJE_LOGIN_FALLIDO, 401)
    anterior = sessions.obtener_vigente(db, request.cookies.get(sessions.NOMBRE_COOKIE))
    if anterior is not None:
        sessions.revocar(anterior)
        db.commit()
    destino = RUTA_CAMBIO_PASSWORD if _debe_cambiar(db, nueva) else "/"
    respuesta = RedirectResponse(destino, status_code=303)
    sessions.poner_cookie(respuesta, sessions.NOMBRE_COOKIE, nueva.token)
    respuesta.delete_cookie(csrf.COOKIE_PREVIA, path="/")
    return respuesta


def _debe_cambiar(db: Session, nueva: sessions.SesionNueva) -> bool:
    from app.models.usuarios import Usuario

    usuario = db.get(Usuario, nueva.sesion.usuario_id)
    return bool(usuario and usuario.debe_cambiar_password)


@router.post("/logout")
def cerrar_sesion(
    request: Request,
    ctx: Annotated[
        Contexto, Depends(requiere_permiso("cuenta.propia", permitir_cambio_pendiente=True))
    ],
    db: Db,
) -> Response:
    """Revoca la sesión actual y vuelve al inicio de sesión."""
    auth_service.cerrar_sesion(db, ctx.sesion, ctx.usuario, auth_service.cliente_de(request))
    respuesta = RedirectResponse("/login", status_code=303)
    respuesta.delete_cookie(sessions.NOMBRE_COOKIE, path="/")
    return respuesta
