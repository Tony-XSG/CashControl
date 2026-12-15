"""Tablero (B12): cinco tarjetas con conteos y la actividad reciente."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from starlette.responses import Response

from app.plantillas import render
from app.security.permisos import Contexto, Db, requiere_permiso
from app.services import calculos, movimientos_service

router = APIRouter()


@router.get("/")
def inicio(
    request: Request, ctx: Annotated[Contexto, Depends(requiere_permiso("registros.ver"))], db: Db
) -> Response:
    """Tablero con tarjetas que enlazan a Registros ya filtrado."""
    p = calculos.parametros_actuales()
    datos = {
        "tarjetas": movimientos_service.tarjetas(db, p),
        "mi_actividad": movimientos_service.actividad_reciente(db, ctx.usuario.id),
        "actividad": movimientos_service.actividad_reciente(db),
    }
    return render(request, "tablero.html", datos)
