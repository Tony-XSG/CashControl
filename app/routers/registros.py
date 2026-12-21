"""Pantalla Registros, panel lateral del registro y lectura de filtros de la URL."""

import os
import secrets
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask
from starlette.datastructures import QueryParams
from starlette.responses import Response

from app import reloj
from app.config import obtener_configuracion
from app.exporters import excel_cc
from app.importers import excel_lector
from app.models.catalogos import CatLob, CatOwner, CatReferenciaAdicional, CatStatus
from app.models.usuarios import Usuario
from app.plantillas import render
from app.security.entradas import tiene_caracteres_control
from app.security.permisos import Contexto, Db, requiere_permiso
from app.services import (
    auditoria_service,
    auth_service,
    calculos,
    cierres_service,
    comentarios_service,
    confirmacion_service,
    movimientos_service,
    prima_service,
    referencia_service,
    referencias,
    registro_service,
)
from app.services.movimientos_service import CLAVES_ORDEN, TAMANOS_PAGINA, Filtros
from app.services.normalizacion import leer_monto_captura, texto_decimal

router = APIRouter(prefix="/registros")
Lector = Annotated[Contexto, Depends(requiere_permiso("registros.ver"))]
PERMISO_ELIMINADOS = "registros.eliminar"
PERMISO_EXPORTAR = "registros.exportar"
Exportador = Annotated[Contexto, Depends(requiere_permiso(PERMISO_EXPORTAR))]


@dataclass(frozen=True)
class Columna:
    """Columna de la tabla: clave, título, si se muestra por defecto y clave de orden."""

    clave: str
    titulo: str
    por_defecto: bool
    orden: str | None = None


COLUMNAS: tuple[Columna, ...] = (
    # Orden y columnas por defecto pedidos por Dani (rediseño 2026-12-18).
    Columna("id", "ID", True, "id"),
    Columna("prima", "Prima", True, "prima"),
    Columna("lob", "LoB", True, "lob"),
    Columna("reference", "Reference", True, "reference"),
    Columna("referencia_adicional", "Additional Reference", True, "referencia_adicional"),
    Columna("post_date", "Post Date", True, "post_date"),
    Columna("amount", "Amount", True, "amount"),
    Columna("separacion", "Separación de cuentas", True, "separacion"),
    Columna("policy_number", "Policy Number", True, "policy_number"),
    Columna("insured", "Insured", True, "insured"),
    Columna("estado", "Estado", True, "estado"),
    Columna("confirmado", "Confirmado", True, "confirmado"),
    Columna("ultimo_comentario", "Último comentario", True, "ultimo_comentario"),
    Columna("modificado", "Última modificación", True, "modificado"),
    Columna("account", "Account", False, "account"),
    Columna("dias", "Días", False, "dias"),
    Columna("banding", "Banding", False, "banding"),
    Columna("obligatorio", "Comentario obligatorio", False, "obligatorio"),
    Columna("por_confirmar", "Por Confirmar", False, "por_confirmar"),
    Columna("trc_number", "TRC Number", False, "trc_number"),
    Columna("account_number", "Account Number", False, "account_number"),
    Columna("account_type", "Account Type", False, "account_type"),
    Columna("account_name", "Account Name", False, "account_name"),
    Columna("descripcion", "Description", False),
    Columna("tipo", "Type", False),
    Columna("texto", "Text", False),
    Columna("ref_asignada_por", "Referencia asignada por", False, "ref_asignada_por"),
    Columna("ref_asignada_en", "Fecha de asignación", False, "ref_asignada_en"),
    Columna("correo", "Correo Monto de Confirmación", False),
    Columna("com_status", "Comentarios_ Status", False),
    Columna("com_stopper", "Comentarios_ Stopper", False),
    Columna("com_dependency", "Comentarios_ Dependency", False),
    Columna("com_owner", "Comentarios_ Owner", False),
    Columna("com_next_action", "Comentarios_ Next Action", False),
    Columna("com_responsable", "Comentarios_ Responsable", False),
    Columna("com_fecha", "Comentarios_ Follow up Date / Target", False),
    Columna("com_comentario", "Comentarios_ Comment", False),
    Columna("com_soporte", "Subject/Support", False),
)
CLAVES_COLUMNA = {c.clave for c in COLUMNAS}
OPCIONES_BANDING = (calculos.NA, *calculos.ETIQUETAS_BANDING)


# --- Lectura de la URL ------------------------------------------------------------------


def _entero(valor: str | None, minimo: int = 0, maximo: int = 2_000_000_000) -> int | None:
    try:
        numero = int(valor) if valor not in (None, "") else None
    except ValueError:
        return None
    return numero if numero is not None and minimo <= numero <= maximo else None


def _fecha(valor: str | None) -> date | None:
    try:
        return date.fromisoformat(valor) if valor else None
    except ValueError:
        return None


def _si_no(valor: str | None) -> bool | None:
    return {"si": True, "no": False}.get(valor or "")


def _opcion(valor: str | None, opciones: tuple[str, ...] | frozenset[str]) -> str | None:
    return valor if valor in opciones else None


def _monto(valor: str | None) -> int | None:
    """Importe escrito por la persona (1234.56, 1,234.56 o $1,234.56) en centavos, sin signo."""
    texto = (valor or "").replace("$", "").replace(" ", "").strip()[:30]
    if not texto:
        return None
    try:
        return abs(leer_monto_captura(texto))
    except ValueError:
        return None


def _periodo(valor: str | None) -> str | None:
    """Periodo AAAA-MM (de un input type=month)."""
    texto = (valor or "").strip()
    try:
        referencias.validar_periodo(texto)
    except referencias.ErrorReferencia:
        return None
    return texto


def _codigo(valor: str | None) -> str | None:
    texto = (valor or "").strip()[:30]
    return texto if texto and not tiene_caracteres_control(texto) else None


def leer_filtros(q: QueryParams, puede_ver_eliminados: bool) -> Filtros:
    """Convierte la URL en filtros. Los valores inválidos se ignoran."""
    texto = (q.get("q") or "").strip()[:200]
    if tiene_caracteres_control(texto):
        texto = ""
    lobs = [n for n in (_entero(v, 1) for v in q.getlist("lob")) if n is not None]
    refs = [n for n in (_entero(v, 1) for v in q.getlist("ref")) if n is not None]
    return Filtros(
        texto=texto or None,
        desde=_fecha(q.get("desde")),
        hasta=_fecha(q.get("hasta")),
        account=_entero(q.get("account"), 0, 9999),
        monto=_monto(q.get("monto")),
        separacion=_monto(q.get("separacion")),
        lob_ids=lobs[:100],
        prima=_opcion(q.get("prima"), ("Prima", "No Prima", "vacio")),
        estado=_opcion(q.get("estado"), calculos.ESTADOS),
        banding=_opcion(q.get("banding"), OPCIONES_BANDING),
        obligatorio=_opcion(q.get("obligatorio"), (calculos.SI, calculos.NO, calculos.NA)),
        sin_comentario=q.get("sin_comentario") == "1",
        seguimiento_vencido=q.get("seguimiento_vencido") == "1",
        status_id=_entero(q.get("status"), 1),
        owner_id=_entero(q.get("owner"), 1),
        confirmado=_si_no(q.get("confirmado")),
        por_confirmar=_si_no(q.get("por_confirmar")),
        requiere_revision=_si_no(q.get("requiere_revision")),
        mostrar_eliminados=puede_ver_eliminados and q.get("eliminados") == "1",
        referencia_ids=refs[:200],
        periodo_cierre=_periodo(q.get("periodo_cierre")),
        linea_cierre=_codigo(q.get("linea_cierre")),
        estado_cierre=_opcion(q.get("estado_cierre"), movimientos_service.ESTADOS_CIERRE),
        sin_cierre=q.get("sin_cierre") == "1",
        extraordinario=_si_no(q.get("extraordinario")),
        orden=_opcion(q.get("orden"), CLAVES_ORDEN) or "post_date",
        descendente=q.get("dir") != "asc",
        pagina=_entero(q.get("pagina"), 1) or 1,
        por_pagina=_entero(q.get("por_pagina"), 1) or movimientos_service.TAMANO_PAGINA_DEFECTO,
    )


def columnas_elegidas(q: QueryParams) -> list[Columna]:
    """Columnas del parámetro col; si no hay, las de por defecto."""
    elegidas = {c for c in q.getlist("col") if c in CLAVES_COLUMNA}
    if not elegidas:
        return [c for c in COLUMNAS if c.por_defecto]
    return [c for c in COLUMNAS if c.clave in elegidas]


def url_con(q: QueryParams, **cambios: object) -> str:
    """URL de Registros con los parámetros actuales y los cambios dados."""
    pares = [(k, v) for k, v in q.multi_items() if k not in cambios]
    for clave, valor in cambios.items():
        if valor is not None:
            pares.append((clave, str(valor)))
    return "/registros?" + urlencode(pares)


def _catalogo(db: Session, modelo: type) -> list:  # type: ignore[type-arg]
    """Valores de un catálogo para los filtros (incluye inactivos, que siguen en registros)."""
    return list(
        db.scalars(select(modelo).order_by(modelo.activo.desc(), modelo.orden, modelo.valor))
    )


# --- Rutas ------------------------------------------------------------------------------


def _pantalla_lista(
    request: Request,
    ctx: Contexto,
    db: Session,
    aviso: str | None = None,
    status_code: int = 200,
) -> Response:
    q = request.query_params
    filtros = leer_filtros(q, ctx.puede(PERMISO_ELIMINADOS))
    p = calculos.parametros_actuales()
    pagina = movimientos_service.consultar(db, filtros, p)
    datos = {
        "pagina": pagina,
        "totales": movimientos_service.totales(db, filtros, p),
        "referencias_cierre": _catalogo(db, CatReferenciaAdicional),
        "codigos_cierre": cierres_service.codigos(db),
        "f": filtros,
        "q": q,
        "columnas": columnas_elegidas(q),
        "todas_columnas": COLUMNAS,
        "url_con": url_con,
        "lobs": _catalogo(db, CatLob),
        "statuses": _catalogo(db, CatStatus),
        "owners": _catalogo(db, CatOwner),
        "estados": calculos.ESTADOS,
        "bandas": OPCIONES_BANDING,
        "tamanos": TAMANOS_PAGINA,
        "puede_eliminados": ctx.puede(PERMISO_ELIMINADOS),
        "puede_exportar": ctx.puede(PERMISO_EXPORTAR),
        "url_exportar": "/registros/exportar?" + urlencode(list(q.multi_items())),
        "aviso": aviso,
    }
    return render(request, "registros/lista.html", datos, status_code=status_code)


@router.get("")
def listar(request: Request, ctx: Lector, db: Db) -> Response:
    """Tabla de asignaciones con filtros, orden y paginación."""
    return _pantalla_lista(request, ctx, db)


@router.get("/exportar")
def exportar(request: Request, ctx: Exportador, db: Db) -> Response:
    """Exporta lo filtrado en el formato de la hoja CC (B7, B12), máximo 100000 filas."""
    q = request.query_params
    filtros = leer_filtros(q, ctx.puede(PERMISO_ELIMINADOS))
    p = calculos.parametros_actuales()
    total = movimientos_service.contar(db, filtros, p)
    if total > excel_cc.MAX_FILAS_EXPORTACION:
        aviso = (
            f"Hay {total:,} registros con estos filtros y el máximo para exportar es "
            f"{excel_cc.MAX_FILAS_EXPORTACION:,}. Agrega filtros e inténtalo otra vez."
        )
        return _pantalla_lista(request, ctx, db, aviso=aviso, status_code=400)
    ruta = excel_lector.directorio_temporal() / f"{secrets.token_hex(16)}.xlsx"
    try:
        filas = excel_cc.exportar(db, ruta, filtros, p)
        os.chmod(ruta, 0o600)
        cliente = auth_service.cliente_de(request)
        auditoria_service.registrar(
            db,
            "EXPORTAR",
            usuario=ctx.usuario,
            detalle=f"{filas} filas; filtros: {urlencode(list(q.multi_items()))}",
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
        filename=f"registros_{marca}.xlsx",
        background=BackgroundTask(excel_lector.borrar_temporal, ruta),
    )


PESTANAS = ("detalle", "separacion", "comentarios", "confirmacion", "historial")


def _activos_y_usados(db: Session, modelo: type, usados: set[int | None]) -> list:  # type: ignore[type-arg]
    """Valores activos más los que el registro ya usa (aunque estén inactivos)."""
    condicion = modelo.activo.is_(True)
    ids = {u for u in usados if u is not None}
    if ids:
        condicion = condicion | modelo.id.in_(ids)
    return list(db.scalars(select(modelo).where(condicion).order_by(modelo.orden, modelo.valor)))


def mostrar_panel(
    request: Request,
    ctx: Contexto,
    db: Session,
    asignacion_id: int,
    pestana: str = "detalle",
    *,
    mensaje: str | None = None,
    errores: list[str] | None = None,
    valores: dict[str, Any] | None = None,
    status_code: int = 200,
) -> Response:
    """Panel del registro. Con HTMX devuelve solo el panel; si no, la página completa."""
    p = calculos.parametros_actuales()
    fila = movimientos_service.obtener_fila(db, asignacion_id, p)
    if fila is None or (fila.movimiento.eliminado and not ctx.puede(PERMISO_ELIMINADOS)):
        raise HTTPException(status_code=404)
    pestana = pestana if pestana in PESTANAS else "detalle"
    movimiento_id = fila.movimiento.id
    partes = movimientos_service.partes_del_movimiento(db, movimiento_id)
    con_anulados = request.query_params.get("anulados") == "1"
    datos: dict[str, Any] = {
        "fila": fila,
        "pestana": pestana,
        "partes": partes,
        "mensaje": mensaje,
        "errores": errores or [],
        "v": valores or {},
        "con_anulados": con_anulados,
        "prima_pendientes": prima_service.pendientes_de(db, [a.id for a in partes]),
        "campos_banco": registro_service.CAMPOS_TEXTO_BANCO,
        "historial": movimientos_service.historial(db, fila.movimiento)
        if pestana == "historial"
        else [],
    }
    if pestana in ("detalle", "separacion"):
        datos["lobs"] = _activos_y_usados(db, CatLob, {a.lob_id for a in partes})
        datos["referencias"] = _activos_y_usados(
            db, CatReferenciaAdicional, {a.referencia_adicional_id for a in partes}
        )
    if pestana == "detalle" and ctx.puede(referencia_service.PERMISO):
        datos["cierres_abiertos"] = referencia_service.cierres_abiertos_para(
            db, fila.asignacion.lob_id
        )
    if pestana == "separacion":
        datos["filas_separacion"] = (valores or {}).get("partes") or [
            {
                "parte_id": str(a.id),
                "lob_id": str(a.lob_id or ""),
                "es_prima": a.es_prima or "",
                "referencia_adicional_id": str(a.referencia_adicional_id or ""),
                "sin_comprobante": "1" if a.sin_comprobante else "0",
                "policy_number": a.policy_number or "",
                "insured": a.insured or "",
                "monto": texto_decimal(a.monto_centavos) or "",
            }
            for a in partes
        ]
        datos["con_comentarios"] = movimientos_service.partes_con_comentarios(db, movimiento_id)
    if pestana == "comentarios":
        datos["comentarios"] = comentarios_service.listar(db, asignacion_id, con_anulados)
        datos.update(comentarios_service.opciones(db))
    if pestana == "confirmacion":
        datos["plantilla"] = confirmacion_service.generar(db, fila.movimiento)
    confirmado_por = fila.movimiento.confirmado_por_id
    datos["confirmado_por"] = db.get(Usuario, confirmado_por) if confirmado_por else None
    plantilla = (
        "registros/panel.html" if request.headers.get("HX-Request") else "registros/detalle.html"
    )
    return render(request, plantilla, datos, status_code=status_code)


@router.get("/{asignacion_id}")
def panel(
    asignacion_id: int, request: Request, ctx: Lector, db: Db, pestana: str = "detalle"
) -> Response:
    """Panel del registro: Detalle, Separación, Comentarios e Historial."""
    mensaje = "Cambios guardados." if request.query_params.get("guardado") == "1" else None
    return mostrar_panel(request, ctx, db, asignacion_id, pestana, mensaje=mensaje)
