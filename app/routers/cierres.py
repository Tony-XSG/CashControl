"""Pantallas del Cierre de bancos (Cambio 1, sección 7): resumen, asistente Asignar, detalle
del cierre y exportación. Todos los roles ven el módulo (cierres.ver); solo el administrador
de bancos (cierres.administrar y referencia_adicional.editar) crea, asigna, quita, cierra y
reabre."""

import os
import secrets
from datetime import date
from typing import Annotated, Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask
from starlette.datastructures import FormData, QueryParams
from starlette.responses import Response

from app import reloj
from app.config import obtener_configuracion
from app.exporters import excel_cierre, excel_conciliacion
from app.importers import excel_lector
from app.models.catalogos import CatReferenciaAdicional
from app.models.usuarios import Usuario
from app.plantillas import render
from app.security.entradas import tiene_caracteres_control
from app.security.permisos import Contexto, Db, requiere_permiso
from app.services import (
    auditoria_service,
    auth_service,
    cierres_service,
    conciliacion_service,
    referencias,
)
from app.services.cierres_service import (
    DatosCierre,
    Esperado,
    FiltroCandidatos,
    FiltroResumen,
    Seleccion,
)
from app.services.normalizacion import leer_monto_captura
from app.services.validacion import ErrorEdicion

router = APIRouter(prefix="/cierres")
Lector = Annotated[Contexto, Depends(requiere_permiso("cierres.ver"))]
Administrador = Annotated[Contexto, Depends(requiere_permiso("cierres.administrar"))]
Exportador = Annotated[Contexto, Depends(requiere_permiso("registros.exportar"))]
POR_PAGINA = 100
MAX_LISTA = 5000


def _exigir_admin(ctx: Contexto) -> None:
    """V1: además de cierres.administrar, el permiso de Additional Reference."""
    if not ctx.puede("referencia_adicional.editar"):
        raise HTTPException(status_code=403, detail="No tienes permiso para esta acción.")


# --- Lectura de parámetros ----------------------------------------------------------------


def _texto(datos: QueryParams | FormData, campo: str, maximo: int = 300) -> str:
    valor = datos.get(campo)
    texto = valor.strip()[:maximo] if isinstance(valor, str) else ""
    return "" if tiene_caracteres_control(texto) else texto


def _entero(datos: QueryParams | FormData, campo: str) -> int | None:
    texto = _texto(datos, campo, 12)
    return int(texto) if texto.isdigit() else None


def _fecha(datos: QueryParams | FormData, campo: str) -> date | None:
    try:
        return date.fromisoformat(_texto(datos, campo, 10)) or None
    except ValueError:
        return None


def _monto(datos: QueryParams | FormData, campo: str) -> int | None:
    texto = _texto(datos, campo, 30)
    if not texto:
        return None
    try:
        return leer_monto_captura(texto)
    except ValueError:
        return None


def _periodo(datos: QueryParams | FormData, campo: str = "periodo") -> str | None:
    texto = _texto(datos, campo, 7)
    try:
        referencias.validar_periodo(texto)
    except referencias.ErrorReferencia:
        return None
    return texto


def _si(datos: QueryParams | FormData, campo: str) -> bool:
    return _texto(datos, campo, 5) in ("1", "si", "on")


def _ids(texto: str) -> list[int]:
    """Lista «1,2,3» de id (selección del asistente)."""
    ids = [int(p) for p in texto.split(",") if p.strip().isdigit()]
    return list(dict.fromkeys(ids))[:MAX_LISTA]


# --- Resumen (7.1) ------------------------------------------------------------------------


def _filtro_resumen(q: QueryParams) -> FiltroResumen:
    periodo = _texto(q, "periodo", 7)
    return FiltroResumen(
        periodo=None if periodo == "todos" else (_periodo(q) or cierres_service.periodo_actual()),
        codigo=_texto(q, "linea", 30) or None,
        referencia=_texto(q, "ref", 60) or None,
        estado=_texto(q, "estado", 10) or None,
        extraordinario={"si": True, "no": False}.get(_texto(q, "extraordinario", 2)),
    )


@router.get("")
def resumen(request: Request, ctx: Lector, db: Db) -> Response:
    """Cierres del periodo con totales por referencia, por línea y pendientes por línea."""
    q = request.query_params
    f = _filtro_resumen(q)
    filas = cierres_service.resumen(db, f)
    periodo = f.periodo or cierres_service.periodo_actual()
    datos = {
        "f": f,
        "todos_los_periodos": f.periodo is None,
        "filas": filas,
        "lineas": cierres_service.por_linea(filas) if not f.codigo else [],
        "total": cierres_service.total_general(filas),
        "pendientes": cierres_service.pendientes(db, periodo, f.codigo),
        "periodo_pendientes": periodo,
        "codigos": cierres_service.codigos(db),
        "periodo_maximo": cierres_service.periodo_actual(),
        "es_admin": ctx.puede("cierres.administrar") and ctx.puede("referencia_adicional.editar"),
        "puede_exportar": ctx.puede("registros.exportar"),
        "url_exportar": "/cierres/exportar?" + urlencode(list(q.multi_items())),
        "texto_periodo": cierres_service.texto_periodo,
    }
    return render(request, "cierres/index.html", datos)


@router.get("/exportar")
def exportar(request: Request, ctx: Exportador, db: Db) -> Response:
    """Hoja Resumen (por referencia y por línea) y hoja Registros con el formato CC."""
    if not ctx.puede("cierres.ver"):
        raise HTTPException(status_code=403, detail="No tienes permiso para esta acción.")
    f = _filtro_resumen(request.query_params)
    ruta = excel_lector.directorio_temporal() / f"{secrets.token_hex(16)}.xlsx"
    try:
        cantidad = excel_cierre.exportar(db, ruta, f)
        os.chmod(ruta, 0o600)
        cliente = auth_service.cliente_de(request)
        auditoria_service.registrar(
            db,
            "EXPORTAR_CIERRE",
            usuario=ctx.usuario,
            detalle=f"{cantidad} registros; filtros: "
            f"{urlencode(list(request.query_params.multi_items()))}",
            ip=cliente.ip,
            user_agent=cliente.user_agent,
        )
        db.commit()
    except Exception:
        db.rollback()
        excel_lector.borrar_temporal(ruta)
        raise
    zona = ZoneInfo(obtener_configuracion().APP_TIMEZONE)
    marca = reloj.ahora().astimezone(zona).strftime("%Y%m%d_%H%M%S")
    return FileResponse(
        ruta,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"cierre_bancos_{marca}.xlsx",
        background=BackgroundTask(excel_lector.borrar_temporal, ruta),
    )


# --- Asistente Asignar (7.2) --------------------------------------------------------------


def _datos_cierre(d: QueryParams | FormData) -> DatosCierre:
    return DatosCierre(
        periodo=_periodo(d) or cierres_service.periodo_actual(),
        codigo=_texto(d, "codigo", 30),
        numero_b=_entero(d, "numero_b"),
        confirmo_no_consecutivo=_si(d, "confirmo_no_consecutivo"),
        extraordinario=_si(d, "extraordinario"),
        sufijo=_texto(d, "sufijo", 60) or None,
        nota=_texto(d, "nota", 300) or None,
    )


def _filtro_candidatos(d: QueryParams | FormData, codigo: str, periodo: str) -> FiltroCandidatos:
    return FiltroCandidatos(
        codigo=codigo,
        periodo=periodo,
        incluir_todos=_si(d, "incluir_todos"),
        desde=_fecha(d, "desde"),
        hasta=_fecha(d, "hasta"),
        account=_entero(d, "account"),
        texto=_texto(d, "texto", 200) or None,
        monto_min=_monto(d, "monto_min"),
        monto_max=_monto(d, "monto_max"),
        sin_advertencias=_si(d, "sin_advertencias"),
    )


def _seleccion(d: QueryParams | FormData) -> Seleccion:
    """Selección del asistente. «todo» y «ninguno» son los botones de selección rápida."""
    accion = _texto(d, "accion", 10)
    if accion == "todo":
        return Seleccion("todo", [])
    if accion == "ninguno":
        return Seleccion("ids", [])
    modo = "ids" if _texto(d, "sel_modo", 4) == "ids" else "todo"
    valor = d.get("sel_lista")
    return Seleccion(modo, _ids(valor if isinstance(valor, str) else ""))


def _cierre_existente(db: Session, d: QueryParams | FormData) -> CatReferenciaAdicional | None:
    cierre_id = _entero(d, "cierre_id")
    if cierre_id is None:
        return None
    cierre = db.get(CatReferenciaAdicional, cierre_id)
    if cierre is None or cierre.origen != "cierre":
        return None
    return cierre


def _pantalla_asistente(
    request: Request,
    db: Session,
    d: QueryParams | FormData,
    *,
    revisar: bool = False,
    errores: list[str] | None = None,
    status_code: int = 200,
) -> Response:
    cierre = _cierre_existente(db, d)
    datos_cierre = _datos_cierre(d)
    if cierre is not None:
        datos_cierre.codigo = cierre.lob_codigo or ""
        datos_cierre.periodo = cierre.periodo or datos_cierre.periodo
    codigos = cierres_service.codigos(db)
    contexto: dict[str, Any] = {
        "d": datos_cierre,
        "cierre": cierre,
        "codigos": codigos,
        "periodo_maximo": cierres_service.periodo_actual(),
        "errores": errores or [],
        "valores": d,
        "revisar": False,
        "hoy": reloj.hoy(),
    }
    if datos_cierre.codigo in codigos:
        valor, propuesto, mensaje = cierres_service.referencia_propuesta(db, datos_cierre)
        f = _filtro_candidatos(d, datos_cierre.codigo, datos_cierre.periodo)
        pagina = max(_entero(d, "pagina") or 1, 1)
        seleccion = _seleccion(d)
        totales_filtro = cierres_service.totales_candidatos(db, f)
        lista_totales = cierres_service.totales_de_ids(db, seleccion.ids)
        contexto.update(
            {
                "referencia": cierre.valor if cierre else valor,
                "propuesto": propuesto,
                "mensaje_referencia": mensaje,
                "abiertos": cierres_service.cierres_abiertos(
                    db, datos_cierre.codigo, datos_cierre.periodo
                ),
                "f": f,
                "conteos": cierres_service.conteos(db, datos_cierre.codigo, datos_cierre.periodo),
                "candidatos": cierres_service.candidatos(db, f, pagina, POR_PAGINA),
                "pagina": pagina,
                "paginas": max(1, -(-totales_filtro.cantidad // POR_PAGINA)),
                "totales_filtro": totales_filtro,
                "seleccion": seleccion,
                "lista_totales": lista_totales,
                "montos_lista": cierres_service.montos_de_ids(db, seleccion.ids),
            }
        )
        if revisar:
            ids = cierres_service.ids_de_seleccion(db, f, seleccion)
            contexto.update(
                {
                    "revisar": True,
                    "ids_revision": ids,
                    "totales_revision": cierres_service.totales_de_ids(db, ids),
                    "desglose": cierres_service.desglose_por_account(db, ids),
                }
            )
    return render(request, "cierres/asistente.html", contexto, status_code=status_code)


@router.get("/asignar")
def asistente(request: Request, ctx: Administrador, db: Db) -> Response:
    """Asistente Asignar: definir, candidatos y confirmar en una sola página."""
    _exigir_admin(ctx)
    return _pantalla_asistente(request, db, request.query_params)


@router.post("/asignar")
async def asistente_post(request: Request, ctx: Administrador, db: Db) -> Response:
    """Navegación del asistente que conserva la selección (no guarda nada)."""
    _exigir_admin(ctx)
    form = await request.form()
    return _pantalla_asistente(request, db, form, revisar=_texto(form, "accion") == "revisar")


@router.post("/asignar/confirmar")
async def confirmar(request: Request, ctx: Administrador, db: Db) -> Response:
    """Paso 3: crea el cierre (o agrega a uno abierto) y asigna el lote."""
    _exigir_admin(ctx)
    form = await request.form()
    cierre = _cierre_existente(db, form)
    datos = _datos_cierre(form)
    codigo = cierre.lob_codigo if cierre is not None and cierre.lob_codigo else datos.codigo
    periodo = cierre.periodo if cierre is not None and cierre.periodo else datos.periodo
    f = _filtro_candidatos(form, codigo, periodo)
    esperado = Esperado(_entero(form, "esperado_cantidad") or 0, _monto_entero(form))
    cliente = auth_service.cliente_de(request)
    try:
        if not _si(form, "revise"):
            raise ErrorEdicion("Marca «Revisé la selección» para continuar.")
        password = form.get("mi_password")
        clave = password if isinstance(password, str) else ""
        if cierre is not None:
            resultado = cierres_service.agregar(
                db,
                ctx.usuario,
                cierre.id,
                f,
                _seleccion(form),
                esperado,
                clave,
                datos.nota,
                cliente,
            )
        else:
            resultado = cierres_service.crear_y_asignar(
                db, ctx.usuario, datos, f, _seleccion(form), esperado, clave, cliente
            )
    except ErrorEdicion as error:
        db.rollback()
        return _pantalla_asistente(
            request, db, form, revisar=True, errores=error.errores, status_code=400
        )
    return render(
        request,
        "cierres/resultado.html",
        {"resultado": resultado, "agregado": cierre is not None},
    )


def _monto_entero(form: FormData) -> int:
    texto = _texto(form, "esperado_neta", 20)
    try:
        return int(texto)
    except ValueError:
        return 0


@router.get("/asignar/propuesta")
def propuesta(request: Request, ctx: Administrador, db: Db) -> Response:
    """Referencia propuesta en vivo (fragmento para HTMX)."""
    _exigir_admin(ctx)
    datos = _datos_cierre(request.query_params)
    valor, propuesto, mensaje = cierres_service.referencia_propuesta(db, datos)
    return render(
        request,
        "cierres/_propuesta.html",
        {"referencia": valor, "propuesto": propuesto, "mensaje_referencia": mensaje, "d": datos},
    )


# --- Conciliar lista de montos (ajuste del 2026-12-18) -------------------------------------

MAX_TEXTO_LISTA = 200_000


def _lista(d: QueryParams | FormData) -> str:
    valor = d.get("lista")
    return valor[:MAX_TEXTO_LISTA] if isinstance(valor, str) else ""


def _decisiones(form: FormData) -> dict[int, str]:
    """Campos d<renglón> con «a:<id>», «p:<id>:<LoB>» o «x»."""
    decisiones: dict[int, str] = {}
    for clave, valor in form.multi_items():
        if clave.startswith("d") and clave[1:].isdigit() and isinstance(valor, str):
            decisiones[int(clave[1:])] = valor[:40]
    return decisiones


def _pantalla_conciliar(
    request: Request,
    db: Session,
    d: QueryParams | FormData,
    *,
    buscar: bool = False,
    decisiones: dict[int, str] | None = None,
    errores: list[str] | None = None,
    status_code: int = 200,
) -> Response:
    cierre = _cierre_existente(db, d)
    datos_cierre = _datos_cierre(d)
    if cierre is not None:
        datos_cierre.codigo = cierre.lob_codigo or ""
        datos_cierre.periodo = cierre.periodo or datos_cierre.periodo
    codigos = cierres_service.codigos(db)
    lista = _lista(d)
    contexto: dict[str, Any] = {
        "d": datos_cierre,
        "cierre": cierre,
        "codigos": codigos,
        "periodo_maximo": cierres_service.periodo_actual(),
        "lista": lista,
        "errores": list(errores or []),
        "filas": None,
        "max_renglones": conciliacion_service.MAX_RENGLONES,
    }
    if datos_cierre.codigo in codigos:
        valor, propuesto, mensaje = cierres_service.referencia_propuesta(db, datos_cierre)
        contexto.update(
            {
                "referencia": cierre.valor if cierre else valor,
                "propuesto": propuesto,
                "mensaje_referencia": mensaje,
                "abiertos": cierres_service.cierres_abiertos(db, datos_cierre.codigo),
            }
        )
        if buscar and lista.strip():
            try:
                renglones = conciliacion_service.leer_lista(lista)
            except ErrorEdicion as error:
                contexto["errores"] += error.errores
            else:
                filas = conciliacion_service.buscar(db, renglones, datos_cierre.codigo)
                contexto.update(
                    {
                        "filas": filas,
                        "conteo": conciliacion_service.conteo_estados(filas),
                        "elegidas": {
                            f.renglon.numero: conciliacion_service.elegida(f, decisiones)
                            for f in filas
                        },
                        "totales": conciliacion_service.totales_elegidos(filas, decisiones),
                    }
                )
    elif buscar:
        contexto["errores"].append(cierres_service.MSG_SIN_CODIGO)
    return render(request, "cierres/conciliar.html", contexto, status_code=status_code)


@router.get("/conciliar")
def conciliar(request: Request, ctx: Administrador, db: Db) -> Response:
    """Conciliar lista de montos: pegar Post Date y Amount, buscar y asignar una referencia."""
    _exigir_admin(ctx)
    return _pantalla_conciliar(request, db, request.query_params)


@router.post("/conciliar")
async def conciliar_buscar(request: Request, ctx: Administrador, db: Db) -> Response:
    """Busca cada renglón de la lista (no guarda nada)."""
    _exigir_admin(ctx)
    form = await request.form()
    return _pantalla_conciliar(request, db, form, buscar=True)


@router.post("/conciliar/confirmar")
async def conciliar_confirmar(request: Request, ctx: Administrador, db: Db) -> Response:
    """Pasa a la línea lo que se eligió, crea el cierre (o usa el abierto) y asigna."""
    _exigir_admin(ctx)
    form = await request.form()
    cierre = _cierre_existente(db, form)
    decisiones = _decisiones(form)
    esperado = Esperado(_entero(form, "esperado_cantidad") or 0, _monto_entero(form))
    cliente = auth_service.cliente_de(request)
    try:
        if not _si(form, "revise"):
            raise ErrorEdicion("Marca «Revisé la lista» para continuar.")
        password = form.get("mi_password")
        r = conciliacion_service.conciliar(
            db,
            ctx.usuario,
            _datos_cierre(form),
            cierre.id if cierre is not None else None,
            _lista(form),
            decisiones,
            esperado,
            password if isinstance(password, str) else "",
            cliente,
        )
    except ErrorEdicion as error:
        db.rollback()
        return _pantalla_conciliar(
            request,
            db,
            form,
            buscar=True,
            decisiones=decisiones,
            errores=error.errores,
            status_code=400,
        )
    return render(
        request,
        "cierres/resultado.html",
        {
            "resultado": r.resultado,
            "agregado": cierre is not None,
            "conciliacion": r,
            "lista": _lista(form),
            "puede_exportar": ctx.puede("registros.exportar"),
        },
    )


@router.post("/conciliar/exportar")
async def conciliar_exportar(request: Request, ctx: Administrador, db: Db) -> Response:
    """Excel con el estado de cada renglón, para responder a quien mandó la lista."""
    _exigir_admin(ctx)
    if not ctx.puede("registros.exportar"):
        raise HTTPException(status_code=403, detail="No tienes permiso para esta acción.")
    form = await request.form()
    codigo = _texto(form, "codigo", 30)
    cierre = _cierre_existente(db, form)
    if cierre is not None and cierre.lob_codigo:
        codigo = cierre.lob_codigo
    try:
        codigo = cierres_service.exigir_codigo(db, codigo)
        filas = conciliacion_service.buscar(
            db, conciliacion_service.leer_lista(_lista(form)), codigo
        )
    except ErrorEdicion as error:
        return _pantalla_conciliar(request, db, form, errores=error.errores, status_code=400)
    ruta = excel_lector.directorio_temporal() / f"{secrets.token_hex(16)}.xlsx"
    try:
        excel_conciliacion.exportar(ruta, filas)
        os.chmod(ruta, 0o600)
        cliente = auth_service.cliente_de(request)
        auditoria_service.registrar(
            db,
            "EXPORTAR_CIERRE",
            usuario=ctx.usuario,
            detalle=f"Conciliación de lista, línea {codigo}: "
            + conciliacion_service.texto_resumen(filas),
            ip=cliente.ip,
            user_agent=cliente.user_agent,
        )
        db.commit()
    except Exception:
        db.rollback()
        excel_lector.borrar_temporal(ruta)
        raise
    zona = ZoneInfo(obtener_configuracion().APP_TIMEZONE)
    marca = reloj.ahora().astimezone(zona).strftime("%Y%m%d_%H%M%S")
    return FileResponse(
        ruta,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"conciliacion_{marca}.xlsx",
        background=BackgroundTask(excel_lector.borrar_temporal, ruta),
    )


# --- Detalle del cierre (7.3) -------------------------------------------------------------


def _pantalla_detalle(
    request: Request,
    ctx: Contexto,
    db: Session,
    cierre_id: int,
    *,
    errores: list[str] | None = None,
    mensaje: str | None = None,
    status_code: int = 200,
) -> Response:
    cierre = db.get(CatReferenciaAdicional, cierre_id)
    if cierre is None:
        raise HTTPException(status_code=404)
    pagina = max(_entero(request.query_params, "pagina") or 1, 1)
    totales = cierres_service.totales_cierre(db, cierre.id)
    datos = {
        "cierre": cierre,
        "totales": totales,
        "registros": cierres_service.registros_del_cierre(db, cierre.id, pagina, POR_PAGINA),
        "pagina": pagina,
        "paginas": max(1, -(-totales.cantidad // POR_PAGINA)),
        "creado_por": db.get(Usuario, cierre.creado_por_id) if cierre.creado_por_id else None,
        "cerrado_por": db.get(Usuario, cierre.cerrado_por_id) if cierre.cerrado_por_id else None,
        "es_admin": ctx.puede("cierres.administrar") and ctx.puede("referencia_adicional.editar"),
        "errores": errores or [],
        "mensaje": mensaje or request.query_params.get("mensaje"),
        "texto_periodo": cierres_service.texto_periodo,
    }
    return render(request, "cierres/detalle.html", datos, status_code=status_code)


@router.get("/{cierre_id}")
def detalle(cierre_id: int, request: Request, ctx: Lector, db: Db) -> Response:
    """Encabezado, totales y registros del cierre."""
    return _pantalla_detalle(request, ctx, db, cierre_id)


async def _accion_detalle(
    request: Request, ctx: Contexto, db: Session, cierre_id: int, nombre: str
) -> Response:
    _exigir_admin(ctx)
    if db.get(CatReferenciaAdicional, cierre_id) is None:
        raise HTTPException(status_code=404)
    form = await request.form()
    password = form.get("mi_password")
    clave = password if isinstance(password, str) else ""
    motivo = _texto(form, "motivo")
    cliente = auth_service.cliente_de(request)
    try:
        if nombre == "quitar":
            ids = [int(v) for v in form.getlist("asignacion_id") if str(v).isdigit()]
            r = cierres_service.quitar(db, ctx.usuario, cierre_id, ids, motivo, clave, cliente)
            mensaje = f"Se quitaron {r.totales.cantidad} registros del cierre."
        elif nombre == "cerrar":
            r = cierres_service.cerrar(db, ctx.usuario, cierre_id, clave, cliente)
            mensaje = "Cierre cerrado." + (f" Aviso: {r.aviso}" if r.aviso else "")
        else:
            cierres_service.reabrir(db, ctx.usuario, cierre_id, motivo, clave, cliente)
            mensaje = "Cierre reabierto."
    except ErrorEdicion as error:
        db.rollback()
        return _pantalla_detalle(
            request, ctx, db, cierre_id, errores=error.errores, status_code=400
        )
    consulta = urlencode({"mensaje": mensaje})
    return RedirectResponse(f"/cierres/{cierre_id}?{consulta}", status_code=303)


@router.post("/{cierre_id}/quitar")
async def quitar(cierre_id: int, request: Request, ctx: Administrador, db: Db) -> Response:
    """V12: quita los registros seleccionados (motivo y contraseña)."""
    return await _accion_detalle(request, ctx, db, cierre_id, "quitar")


@router.post("/{cierre_id}/cerrar")
async def cerrar(cierre_id: int, request: Request, ctx: Administrador, db: Db) -> Response:
    """Cierra el bordero (contraseña)."""
    return await _accion_detalle(request, ctx, db, cierre_id, "cerrar")


@router.post("/{cierre_id}/reabrir")
async def reabrir(cierre_id: int, request: Request, ctx: Administrador, db: Db) -> Response:
    """V13: reabre el cierre (motivo y contraseña)."""
    return await _accion_detalle(request, ctx, db, cierre_id, "reabrir")
