"""Mi cuenta: cambio de contraseña y sesiones propias (B10.3, B10.15)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from starlette.responses import Response

from app.models.usuarios import Sesion
from app.plantillas import render
from app.security import sessions
from app.security.entradas import validar_formulario
from app.security.permisos import Contexto, Db, requiere_permiso
from app.services import auditoria_service, auth_service
from app.services.usuarios_service import ErrorValidacion

router = APIRouter(prefix="/cuenta")
PERMISO = "cuenta.propia"
Propio = Annotated[Contexto, Depends(requiere_permiso(PERMISO))]
PropioPendiente = Annotated[
    Contexto, Depends(requiere_permiso(PERMISO, permitir_cambio_pendiente=True))
]


class FormPassword(BaseModel):
    """Cambio de contraseña."""

    actual: Annotated[str, Field(min_length=1, max_length=256)]
    nueva: Annotated[str, Field(min_length=1, max_length=256)]
    confirmacion: Annotated[str, Field(min_length=1, max_length=256)]


@router.get("")
def ver_cuenta(
    request: Request,
    ctx: Propio,
    db: Db,
) -> Response:
    """Datos propios y sesiones activas."""
    activas = sessions.sesiones_activas(db, ctx.usuario.id)
    return render(request, "cuenta/index.html", {"sesiones": activas})


@router.get("/password")
def ver_password(
    request: Request,
    ctx: PropioPendiente,
) -> Response:
    """Formulario de cambio de contraseña (obligatorio en el primer ingreso)."""
    return render(request, "cuenta/password.html", {"errores": {}, "generales": []})


@router.post("/password")
async def cambiar_password(
    request: Request,
    ctx: PropioPendiente,
    db: Db,
) -> Response:
    """Cambia la contraseña, revoca todas las sesiones y abre una nueva."""
    datos, errores = validar_formulario(FormPassword, dict(await request.form()))
    generales: list[str] = []
    if datos is not None:
        try:
            nueva = auth_service.cambiar_password(
                db,
                ctx.usuario,
                datos.actual,
                datos.nueva,
                datos.confirmacion,
                auth_service.cliente_de(request),
            )
        except ErrorValidacion as error:
            db.rollback()
            generales = error.errores
        else:
            respuesta = RedirectResponse("/cuenta?cambiada=1", status_code=303)
            sessions.poner_cookie(respuesta, sessions.NOMBRE_COOKIE, nueva.token)
            return respuesta
    return render(
        request,
        "cuenta/password.html",
        {"errores": errores, "generales": generales},
        status_code=400,
    )


@router.post("/sesiones/{sesion_id}/cerrar")
def cerrar_sesion_propia(
    sesion_id: str,
    request: Request,
    ctx: Propio,
    db: Db,
) -> Response:
    """Cierra una de mis sesiones."""
    sesion = db.get(Sesion, sesion_id[:64])
    if sesion is None or sesion.usuario_id != ctx.usuario.id:
        raise HTTPException(status_code=404)
    sessions.revocar(sesion)
    cliente = auth_service.cliente_de(request)
    auditoria_service.registrar(
        db,
        "LOGOUT",
        usuario=ctx.usuario,
        detalle="Sesión cerrada desde Mi cuenta",
        ip=cliente.ip,
        user_agent=cliente.user_agent,
    )
    db.commit()
    destino = "/login" if sesion.id == ctx.sesion.id else "/cuenta"
    return RedirectResponse(destino, status_code=303)
