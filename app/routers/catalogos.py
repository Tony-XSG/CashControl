"""Pantalla Catálogos (B12): los siete catálogos. Solo con el permiso catalogos.editar."""

from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from starlette.datastructures import FormData
from starlette.responses import Response

from app.plantillas import render
from app.security.permisos import Contexto, Db, requiere_permiso
from app.services import auth_service, catalogos_service
from app.services.catalogos_service import DEFINICION, REFERENCIAS
from app.services.validacion import ErrorEdicion

router = APIRouter(prefix="/catalogos")
Editor = Annotated[Contexto, Depends(requiere_permiso("catalogos.editar"))]


def _tabla(tabla: str) -> str:
    if tabla not in DEFINICION:
        raise HTTPException(status_code=404)
    return tabla


def _texto(form: FormData, campo: str) -> str:
    valor = form.get(campo)
    return valor if isinstance(valor, str) else ""


def _pantalla(
    request: Request,
    db: Session,
    tabla: str,
    errores: list[str] | None = None,
    valores: dict[str, str] | None = None,
    status_code: int = 200,
) -> Response:
    datos = {
        "tabla": tabla,
        "titulo": catalogos_service.titulo_de(tabla),
        "catalogos": [(t, d[0]) for t, d in DEFINICION.items()],
        "valores": catalogos_service.listar(db, tabla),
        "con_periodo": tabla == REFERENCIAS,
        "mensaje": request.query_params.get("mensaje"),
        "generales": errores or [],
        "v": valores or {},
    }
    return render(request, "catalogos/index.html", datos, status_code=status_code)


def _ejecutar(request, db, tabla, accion, valores=None) -> Response:  # type: ignore[no-untyped-def]
    """Ejecuta en una transacción; éxito: redirección con mensaje; error: 400 con mensajes."""
    try:
        mensaje = accion()
        db.commit()
    except ErrorEdicion as error:
        db.rollback()
        return _pantalla(request, db, tabla, error.errores, valores, status_code=400)
    consulta = urlencode({"mensaje": mensaje or "Cambios guardados."})
    return RedirectResponse(f"/catalogos/{tabla}?{consulta}", status_code=303)


@router.get("")
def inicio(ctx: Editor) -> Response:
    """Abre el primer catálogo."""
    return RedirectResponse("/catalogos/cat_lob", status_code=303)


@router.get("/{tabla}")
def ver(tabla: str, request: Request, ctx: Editor, db: Db) -> Response:
    """Tabla de valores con activo, orden, periodo y usos."""
    return _pantalla(request, db, _tabla(tabla))


@router.post("/{tabla}")
async def agregar(tabla: str, request: Request, ctx: Editor, db: Db) -> Response:
    """Agrega un valor."""
    tabla = _tabla(tabla)
    form = await request.form()

    def accion() -> str:
        fila = catalogos_service.crear(
            db,
            tabla,
            _texto(form, "valor"),
            ctx.usuario,
            descripcion=_texto(form, "descripcion"),
            periodo=_texto(form, "periodo"),
            cliente=auth_service.cliente_de(request),
        )
        return f"Se agregó «{fila.valor}»."

    valores = {k: _texto(form, k) for k in ("valor", "descripcion", "periodo")}
    return _ejecutar(request, db, tabla, accion, valores)


@router.post("/cat_referencia_adicional/generar-mes")
async def generar_mes(request: Request, ctx: Editor, db: Db) -> Response:
    """Crea las referencias «LoB MM-AA» del mes elegido para cada LoB activa."""
    form = await request.form()

    def accion() -> str:
        creados, omitidos = catalogos_service.generar_mes(
            db, _texto(form, "mes"), ctx.usuario, auth_service.cliente_de(request)
        )
        return f"Se crearon {creados} referencias; {omitidos} ya existían."

    return _ejecutar(request, db, REFERENCIAS, accion, {"mes": _texto(form, "mes")})


@router.post("/{tabla}/{valor_id}")
async def renombrar(tabla: str, valor_id: int, request: Request, ctx: Editor, db: Db) -> Response:
    """Renombra el valor (y su descripción o periodo). Informa cuántos registros lo usan."""
    tabla = _tabla(tabla)
    form = await request.form()

    def accion() -> str:
        cantidad = catalogos_service.editar(
            db,
            tabla,
            valor_id,
            _texto(form, "valor"),
            ctx.usuario,
            descripcion=_texto(form, "descripcion"),
            periodo=_texto(form, "periodo"),
            cliente=auth_service.cliente_de(request),
        )
        return f"Cambios guardados. Este valor lo usan {cantidad} registros."

    return _ejecutar(request, db, tabla, accion)


@router.post("/{tabla}/{valor_id}/estado")
async def cambiar_estado(
    tabla: str, valor_id: int, request: Request, ctx: Editor, db: Db
) -> Response:
    """Activa o desactiva el valor. Los valores no se borran."""
    tabla = _tabla(tabla)
    form = await request.form()

    def accion() -> str:
        fila = catalogos_service.cambiar_activo(
            db,
            tabla,
            valor_id,
            _texto(form, "activo") == "1",
            ctx.usuario,
            auth_service.cliente_de(request),
        )
        return f"«{fila.valor}» quedó {'activo' if fila.activo else 'inactivo'}."

    return _ejecutar(request, db, tabla, accion)


@router.post("/{tabla}/{valor_id}/mover")
async def mover(tabla: str, valor_id: int, request: Request, ctx: Editor, db: Db) -> Response:
    """Sube o baja un lugar."""
    tabla = _tabla(tabla)
    form = await request.form()

    def accion() -> str:
        catalogos_service.mover(
            db,
            tabla,
            valor_id,
            _texto(form, "direccion"),
            ctx.usuario,
            auth_service.cliente_de(request),
        )
        return "Orden actualizado."

    return _ejecutar(request, db, tabla, accion)
