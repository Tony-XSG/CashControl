"""Tablero (B12): tarjetas con conteos, gráficas de pendientes y de estados, y la actividad
reciente."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from starlette.responses import Response

from app.plantillas import render
from app.security.permisos import Contexto, Db, requiere_permiso
from app.services import calculos, movimientos_service, prima_service

router = APIRouter()


@router.get("/")
def inicio(
    request: Request, ctx: Annotated[Contexto, Depends(requiere_permiso("registros.ver"))], db: Db
) -> Response:
    """Tablero con tarjetas que enlazan a Registros ya filtrado."""
    p = calculos.parametros_actuales()
    total, estados = movimientos_service.por_estado(db, p)
    datos = {
        "tarjetas": movimientos_service.tarjetas(db, p),
        "total": total,
        "estados": estados,
        "prima_por_aprobar": prima_service.contar_pendientes(db)
        if ctx.puede(prima_service.PERMISO)
        else None,
        "mi_actividad": movimientos_service.actividad_reciente(db, ctx.usuario.id),
        "actividad": movimientos_service.actividad_reciente(db),
    }
    return render(request, "tablero.html", datos)
