"""Pantalla Cargas (B12): pestañas Diaria, Histórica e Historial de cargas (B11).

Cada tipo tiene sus rutas bajo /cargas/diaria y /cargas/historica, con su propio permiso.
"""

from collections.abc import Awaitable, Callable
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
from app.services.cargas_service import DIARIA, HISTORICA, Confirmacion, ErrorCarga, Resultado
from app.services.usuarios_service import ErrorValidacion

router = APIRouter(prefix="/cargas")
PERMISOS = {DIARIA: "cargas.diaria", HISTORICA: "cargas.historica"}
Diaria = Annotated[Contexto, Depends(requiere_permiso(PERMISOS[DIARIA]))]
Historica = Annotated[Contexto, Depends(requiere_permiso(PERMISOS[HISTORICA]))]
MAX_FILAS_PREVIA = 50


def _pantalla(
    request: Request,
    db: Db,
    pestana: str,
    generales: list[str] | None = None,
    status: int = 200,
) -> Response:
    datos = {
        "pestana": pestana,
        "cargas": cargas_service.historial(db) if pestana == "historial" else [],
        "generales": generales or [],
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


def _carga(db: Db, tipo: str, carga_id: int) -> Carga:
    carga = cargas_service.obtener(db, carga_id)
    if carga is None or carga.tipo != tipo:
        raise HTTPException(status_code=404)
    return carga


async def _leer_subida(request: Request, ctx: Contexto) -> tuple[str, bytes, str | None]:
    """Lee el formulario de subida. Lanza ErrorCarga con un mensaje para la persona."""
    if not ratelimit.limite_subidas_usuario.permitir(str(ctx.usuario.id)):
        raise ErrorCarga("Demasiadas subidas. Espera un minuto.")
    formulario = await request.form()
    archivo = formulario.get("archivo")
    if not isinstance(archivo, UploadFile) or not archivo.filename:
        raise ErrorCarga("Elige un archivo .xlsx.")
    nombre = archivo.filename
    if tiene_caracteres_control(nombre) or len(nombre) > 255:
        raise ErrorCarga("Nombre de archivo inválido.")
    contenido = await archivo.read(excel_lector.limite_bytes() + 1)
    modo = formulario.get("modo")
    return nombre, contenido, modo if isinstance(modo, str) else None


@router.get("")
def inicio(request: Request, ctx: Diaria, db: Db) -> Response:
    """Pestaña Diaria."""
    cargas_service.expirar_previas(db)
    return _pantalla(request, db, DIARIA)


@router.get("/historica")
def inicio_historica(request: Request, ctx: Historica, db: Db) -> Response:
    """Pestaña Histórica."""
    cargas_service.expirar_previas(db)
    return _pantalla(request, db, HISTORICA)


@router.get("/historial")
def historial(request: Request, ctx: Diaria, db: Db) -> Response:
    """Historial de cargas (diarias e históricas)."""
    cargas_service.expirar_previas(db)
    return _pantalla(request, db, "historial")


@router.post("/diaria")
async def subir_diaria(request: Request, ctx: Diaria, db: Db) -> Response:
    """Sube el archivo de Tesorería y muestra la vista previa. No guarda movimientos."""
    try:
        nombre, contenido, _ = await _leer_subida(request, ctx)
        resultado = cargas_service.previa_diaria(
            db, ctx.usuario, nombre, contenido, auth_service.cliente_de(request)
        )
    except (ErrorArchivo, ErrorCarga) as error:
        db.rollback()
        codigo = 429 if "Demasiadas" in str(error) else 400
        return _pantalla(request, db, DIARIA, [str(error)], codigo)
    return _pantalla_carga(request, db, resultado)


@router.post("/historica")
async def subir_historica(request: Request, ctx: Historica, db: Db) -> Response:
    """Sube el histórico y muestra la vista previa. No guarda movimientos."""
    try:
        nombre, contenido, modo = await _leer_subida(request, ctx)
        if modo not in cargas_service.MODOS:
            raise ErrorCarga("Elige el modo de carga.")
        resultado = cargas_service.previa_historica(
            db, ctx.usuario, nombre, contenido, str(modo), auth_service.cliente_de(request)
        )
    except (ErrorArchivo, ErrorCarga) as error:
        db.rollback()
        codigo = 429 if "Demasiadas" in str(error) else 400
        return _pantalla(request, db, HISTORICA, [str(error)], codigo)
    return _pantalla_carga(request, db, resultado)


# --- Rutas de una carga (iguales para los dos tipos, cada una con su permiso) -----------


def _rutas_de_carga(tipo: str, Lector: type) -> None:  # noqa: N803  (alias de tipo)
    """Registra ver, confirmar, cancelar y CSV de rechazos para un tipo de carga."""

    def ver(carga_id: int, request: Request, ctx: Lector, db: Db) -> Response:  # type: ignore[valid-type]
        carga = _carga(db, tipo, carga_id)
        if cargas_service.caducada(carga):
            cargas_service.expirar_previas(db)
        return _pantalla_carga(request, db, Resultado(carga, cargas_service.plan_de(db, carga)))

    async def confirmar(carga_id: int, request: Request, ctx: Lector, db: Db) -> Response:  # type: ignore[valid-type]
        carga = _carga(db, tipo, carga_id)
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
        except (ErrorValidacion, ErrorCarga) as error:
            db.rollback()
            carga = _carga(db, tipo, carga_id)
            resultado = Resultado(carga, cargas_service.plan_de(db, carga))
            if isinstance(error, ErrorValidacion):
                return _pantalla_carga(request, db, resultado, error.errores, 400)
            return _pantalla_carga(request, db, resultado, [str(error)], 409)
        return RedirectResponse(f"/cargas/{tipo}/{carga.id}", status_code=303)

    def cancelar(carga_id: int, request: Request, ctx: Lector, db: Db) -> Response:  # type: ignore[valid-type]
        carga = _carga(db, tipo, carga_id)
        try:
            cargas_service.cancelar(db, carga, ctx.usuario, auth_service.cliente_de(request))
        except ErrorCarga as error:
            return _pantalla_carga(request, db, Resultado(carga, None), [str(error)], 409)
        return RedirectResponse("/cargas/historial", status_code=303)

    def rechazos(carga_id: int, ctx: Lector, db: Db) -> Response:  # type: ignore[valid-type]
        carga = _carga(db, tipo, carga_id)
        contenido = cargas_service.rechazos_csv(db, carga)
        nombre = f"carga_{carga.id}_rechazos.csv"
        return Response(
            content="﻿" + contenido,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
        )

    rutas: list[tuple[str, str, Callable[..., Response | Awaitable[Response]]]] = [
        ("GET", "/{carga_id}", ver),
        ("POST", "/{carga_id}/confirmar", confirmar),
        ("POST", "/{carga_id}/cancelar", cancelar),
        ("GET", "/{carga_id}/rechazos.csv", rechazos),
    ]
    for metodo, camino, funcion in rutas:
        funcion.__doc__ = f"{funcion.__name__.capitalize()} una carga {tipo}."
        router.add_api_route(
            f"/{tipo}{camino}", funcion, methods=[metodo], name=f"{funcion.__name__}_{tipo}"
        )


_rutas_de_carga(DIARIA, Diaria)
_rutas_de_carga(HISTORICA, Historica)
