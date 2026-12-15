"""Página de inicio. El tablero con tarjetas llega en la fase de registros."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from starlette.responses import Response

from app.plantillas import render
from app.security.permisos import Contexto, requiere_permiso

router = APIRouter()


@router.get("/")
def inicio(
    request: Request, ctx: Annotated[Contexto, Depends(requiere_permiso("registros.ver"))]
) -> Response:
    """Inicio. TODO fase de registros: cinco tarjetas y actividad reciente (B12 Tablero)."""
    return render(request, "tablero.html")
