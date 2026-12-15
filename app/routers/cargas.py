"""Pantalla Cargas (B12): pestañas Diaria, Histórica e Historial de cargas (B11).

Fase 4: carga histórica. TODO fase de carga diaria: formulario y rutas de la pestaña Diaria.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from starlette.datastructures import UploadFile
from starlette.responses import Response

from app.importers import excel_lector
from app.importers.excel_lector import ErrorArchivo
from app.models.cargas import Carga
from app.plantillas import render
from app.security import ratelimit
from app.security.entradas import tiene_caracteres_control
from app.security.permisos import Contexto, Db, requiere_permiso
from app.services import auth_service, cargas_service
from app.services.cargas_service import Confirmacion, ErrorCarga, Resultado
from app.services.usuarios_service import ErrorValidacion

router = APIRouter(prefix="/cargas")
Historica = Annotated[Contexto, Depends(requiere_permiso("cargas.historica"))]
PESTANAS = ("historica", "diaria", "historial")
MAX_FILAS_PREVIA = 50


def _pantalla(
    request: Request, db: Db, pestana: str, generales: list[str] | None = None, status: int = 200
) -> Response:
    datos = {
        "pestana": pestana,
        "cargas": cargas_service.historial(db) if pestana == "historial" else [],
        "generales": generales or [],
        "palabra": cargas_service.PALABRA_REEMPLAZAR,
        "max_mb": excel_lector.limite_bytes() // (1024 * 1024),
    }
    return render(request, "cargas/index.html", datos, status_code=status)


def _pantalla_carga(
    request: Request,
    db: Db,
    resultado: Resultado,
    generales: list[str] | None = None,
    status: int = 200,
) -> Response:
    plan = resultado.plan
    datos = {
        "carga": resultado.carga,
        "plan": plan,
        "nuevos": plan.nuevos[:MAX_FILAS_PREVIA] if plan else [],
        "incidencias": cargas_service.resumen_incidencias(db, resultado.carga),
        "generales": generales or [],
        "palabra": cargas_service.PALABRA_REEMPLAZAR,
        "caducada": cargas_service.caducada(resultado.carga),
    }
    return render(request, "cargas/carga.html", datos, status_code=status)


def _carga(db: Db, carga_id: int) -> Carga:
    carga = cargas_service.obtener(db, carga_id)
    if carga is None or carga.tipo != "historica":
        raise HTTPException(status_code=404)
    return carga


@router.get("")
def inicio(request: Request, ctx: Historica, db: Db, pestana: str = "historica") -> Response:
    """Pestañas de cargas."""
    cargas_service.expirar_previas(db)
    return _pantalla(request, db, pestana if pestana in PESTANAS else "historica")


@router.post("/historica")
async def subir_historica(request: Request, ctx: Historica, db: Db) -> Response:
    """Sube el archivo y muestra la vista previa. No guarda movimientos."""
    if not ratelimit.limite_subidas_usuario.permitir(str(ctx.usuario.id)):
        return _pantalla(request, db, "historica", ["Demasiadas subidas. Espera un minuto."], 429)
    formulario = await request.form()
    archivo = formulario.get("archivo")
    modo = formulario.get("modo")
    if not isinstance(archivo, UploadFile) or not archivo.filename:
        return _pantalla(request, db, "historica", ["Elige un archivo .xlsx."], 400)
    if modo not in cargas_service.MODOS:
        return _pantalla(request, db, "historica", ["Elige el modo de carga."], 400)
    nombre = archivo.filename
    if tiene_caracteres_control(nombre) or len(nombre) > 255:
        return _pantalla(request, db, "historica", ["Nombre de archivo inválido."], 400)
    contenido = await archivo.read(excel_lector.limite_bytes() + 1)
    try:
        resultado = cargas_service.previa_historica(
            db, ctx.usuario, nombre, contenido, str(modo), auth_service.cliente_de(request)
        )
    except (ErrorArchivo, ErrorCarga) as error:
        db.rollback()
        return _pantalla(request, db, "historica", [str(error)], 400)
    return _pantalla_carga(request, db, resultado)


@router.get("/{carga_id}")
def ver(carga_id: int, request: Request, ctx: Historica, db: Db) -> Response:
    """Detalle de una carga; si sigue en vista previa, la vuelve a mostrar."""
    carga = _carga(db, carga_id)
    if cargas_service.caducada(carga):
        cargas_service.expirar_previas(db)
    return _pantalla_carga(request, db, Resultado(carga, cargas_service.plan_de(db, carga)))


@router.post("/{carga_id}/confirmar")
async def confirmar(carga_id: int, request: Request, ctx: Historica, db: Db) -> Response:
    """Confirma la vista previa. En modo reemplazar exige contraseña y la palabra REEMPLAZAR."""
    carga = _carga(db, carga_id)
    formulario = await request.form()
    datos = Confirmacion(
        crear_valores=formulario.get("crear_valores") == "1",
        password=str(formulario.get("mi_password") or "")[:256],
        palabra=str(formulario.get("palabra") or "")[:20],
    )
    try:
        carga = cargas_service.confirmar(
            db, carga, ctx.usuario, datos, auth_service.cliente_de(request)
        )
    except ErrorValidacion as error:
        db.rollback()
        carga = _carga(db, carga_id)
        resultado = Resultado(carga, cargas_service.plan_de(db, carga))
        return _pantalla_carga(request, db, resultado, error.errores, 400)
    except ErrorCarga as error:
        carga = _carga(db, carga_id)
        resultado = Resultado(carga, cargas_service.plan_de(db, carga))
        return _pantalla_carga(request, db, resultado, [str(error)], 409)
    return RedirectResponse(f"/cargas/{carga.id}", status_code=303)


@router.post("/{carga_id}/cancelar")
def cancelar(carga_id: int, request: Request, ctx: Historica, db: Db) -> Response:
    """Cancela la vista previa y borra el archivo temporal."""
    carga = _carga(db, carga_id)
    try:
        cargas_service.cancelar(db, carga, ctx.usuario, auth_service.cliente_de(request))
    except ErrorCarga as error:
        return _pantalla_carga(request, db, Resultado(carga, None), [str(error)], 409)
    return RedirectResponse("/cargas?pestana=historial", status_code=303)


@router.get("/{carga_id}/rechazos.csv")
def rechazos(carga_id: int, ctx: Historica, db: Db) -> Response:
    """Rechazos y avisos de la carga en CSV."""
    carga = _carga(db, carga_id)
    contenido = cargas_service.rechazos_csv(db, carga)
    return Response(
        content="﻿" + contenido,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="carga_{carga.id}_rechazos.csv"'},
    )
