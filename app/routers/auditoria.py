"""Pantalla Auditoría (B12): bitácora global con IP y navegador. Solo administrador."""

import csv
import io
from datetime import date
from typing import Annotated
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from starlette.datastructures import QueryParams
from starlette.responses import Response

from app import reloj
from app.config import obtener_configuracion
from app.exporters.excel_cc import texto_seguro
from app.models.usuarios import Usuario
from app.plantillas import hora_local, render
from app.security.permisos import Contexto, Db, requiere_permiso
from app.services import auditoria_consulta, auditoria_service, auth_service
from app.services.auditoria_consulta import FiltrosAuditoria
from app.services.auditoria_service import ETIQUETAS_ACCION

router = APIRouter(prefix="/auditoria")
Auditor = Annotated[Contexto, Depends(requiere_permiso("auditoria.ver_global"))]
COLUMNAS_CSV = (
    "fecha_hora",
    "usuario",
    "accion",
    "entidad",
    "entidad_id",
    "movimiento_id",
    "detalle",
    "antes",
    "despues",
    "ip",
    "navegador",
)


def _entero(valor: str | None) -> int | None:
    texto = (valor or "").strip()
    return int(texto) if texto.isdigit() and len(texto) <= 10 else None


def _fecha(valor: str | None) -> date | None:
    try:
        return date.fromisoformat(valor) if valor else None
    except ValueError:
        return None


def leer_filtros(q: QueryParams) -> FiltrosAuditoria:
    """Filtros de la URL; los valores inválidos se ignoran."""
    accion = q.get("accion")
    return FiltrosAuditoria(
        usuario_id=_entero(q.get("usuario")),
        accion=accion if accion in ETIQUETAS_ACCION else None,
        desde=_fecha(q.get("desde")),
        hasta=_fecha(q.get("hasta")),
        movimiento_id=_entero(q.get("movimiento")),
        pagina=_entero(q.get("pagina")) or 1,
    )


def _parametros(q: QueryParams, **cambios: object) -> str:
    pares = [(k, v) for k, v in q.multi_items() if k not in cambios and k != "pagina"]
    pares += [(k, str(v)) for k, v in cambios.items() if v is not None]
    return urlencode(pares)


@router.get("")
def ver(request: Request, ctx: Auditor, db: Db) -> Response:
    """Tabla filtrable de la bitácora."""
    q = request.query_params
    f = leer_filtros(q)
    total = auditoria_consulta.contar(db, f)
    paginas = max(1, -(-total // auditoria_consulta.TAMANO_PAGINA))
    datos = {
        "f": f,
        "filas": auditoria_consulta.pagina(db, f),
        "total": total,
        "paginas": paginas,
        "usuarios": list(db.scalars(select(Usuario).order_by(Usuario.username))),
        "acciones": sorted(ETIQUETAS_ACCION.items()),
        "url_pagina": lambda n: "/auditoria?" + _parametros(q, pagina=n),
        "url_csv": "/auditoria/exportar?" + _parametros(q),
    }
    return render(request, "auditoria/index.html", datos)


@router.get("/exportar")
def exportar(request: Request, ctx: Auditor, db: Db) -> Response:
    """CSV con lo filtrado (máximo 100000 filas). Los textos no se interpretan como fórmulas."""
    f = leer_filtros(request.query_params)
    cliente = auth_service.cliente_de(request)
    auditoria_service.registrar(
        db,
        "EXPORTAR",
        usuario=ctx.usuario,
        entidad="auditoria",
        detalle=f"Auditoría en CSV; filtros: {_parametros(request.query_params)}",
        ip=cliente.ip,
        user_agent=cliente.user_agent,
    )
    db.commit()

    bufer = io.StringIO()
    bufer.write("\ufeff")  # BOM para que Excel abra el CSV en UTF-8.
    escritor = csv.writer(bufer)
    escritor.writerow(COLUMNAS_CSV)
    for a in auditoria_consulta.iterar(db, f):
        valores = [
            hora_local(a.ocurrido_en, "%Y-%m-%d %H:%M:%S"),
            a.username or "",
            a.accion,
            a.entidad or "",
            a.entidad_id if a.entidad_id is not None else "",
            a.movimiento_id if a.movimiento_id is not None else "",
            a.detalle or "",
            a.antes or "",
            a.despues or "",
            a.ip or "",
            a.user_agent or "",
        ]
        escritor.writerow([texto_seguro(v) if isinstance(v, str) else v for v in valores])

    zona = ZoneInfo(obtener_configuracion().APP_TIMEZONE)
    marca = reloj.ahora().astimezone(zona).strftime("%Y%m%d_%H%M%S")
    return Response(
        bufer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="auditoria_{marca}.csv"'},
    )
