"""Solicitudes de cambio de Prima (ajuste del 2026-12-20): el administrador de bancos ve las
pendientes y las aprueba o rechaza. Hasta que se aprueban, el valor de Prima no cambia."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from starlette.responses import Response

from app.plantillas import render
from app.security.permisos import Contexto, Db, requiere_permiso
from app.services import auth_service, prima_service
from app.services.validacion import ErrorEdicion

router = APIRouter(prefix="/solicitudes-prima")
Aprobador = Annotated[Contexto, Depends(requiere_permiso(prima_service.PERMISO))]


def _ids(valores: list[object]) -> list[int]:
    ids = []
    for v in valores:
        if isinstance(v, str) and v.isdigit() and len(v) < 12:
            ids.append(int(v))
    return ids


def _pantalla(
    request: Request,
    db: Db,
    *,
    mensaje: str | None = None,
    errores: list[str] | None = None,
    status_code: int = 200,
) -> Response:
    datos = {
        "filas": prima_service.listar_pendientes(db),
        "mensaje": mensaje,
        "errores": errores or [],
    }
    return render(request, "solicitudes_prima/lista.html", datos, status_code=status_code)


@router.get("")
def lista(request: Request, ctx: Aprobador, db: Db) -> Response:
    """Pendientes de la más antigua a la más reciente."""
    mensaje = request.query_params.get("mensaje")
    textos = {"aprobadas": "Solicitudes aprobadas.", "rechazadas": "Solicitudes rechazadas."}
    return _pantalla(request, db, mensaje=textos.get(mensaje or ""))


@router.post("/resolver")
async def resolver(request: Request, ctx: Aprobador, db: Db) -> Response:
    """Aprueba o rechaza las solicitudes marcadas (una sola transacción)."""
    form = await request.form()
    ids = _ids(form.getlist("solicitud_id"))
    accion = form.get("accion")
    nota = form.get("nota")
    if not ids:
        return _pantalla(request, db, errores=["Marca al menos una solicitud."], status_code=400)
    if accion not in ("aprobar", "rechazar"):
        return _pantalla(request, db, errores=["Acción inválida."], status_code=400)
    cliente = auth_service.cliente_de(request)
    try:
        if accion == "aprobar":
            resultado = prima_service.aprobar(db, ids, ctx.usuario, cliente)
        else:
            texto_nota = nota if isinstance(nota, str) else None
            resultado = prima_service.rechazar(db, ids, ctx.usuario, texto_nota, cliente)
        db.commit()
    except ErrorEdicion as error:
        db.rollback()
        return _pantalla(request, db, errores=error.errores, status_code=400)
    if resultado.errores:
        hechas = "aprobaron" if accion == "aprobar" else "rechazaron"
        return _pantalla(
            request,
            db,
            mensaje=f"Se {hechas} {resultado.hechas} solicitudes." if resultado.hechas else None,
            errores=resultado.errores,
        )
    destino = "aprobadas" if accion == "aprobar" else "rechazadas"
    return RedirectResponse(f"/solicitudes-prima?mensaje={destino}", status_code=303)
