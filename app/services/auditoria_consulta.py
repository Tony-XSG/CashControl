"""Consulta de la bitácora global (B12 Auditoría, B13). Solo lectura."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.config import obtener_configuracion
from app.models.auditoria import Auditoria

TAMANO_PAGINA = 50
MAX_FILAS_CSV = 100_000


@dataclass
class FiltrosAuditoria:
    """Filtros de la bitácora: usuario, acción, fechas (zona APP_TIMEZONE) y movimiento."""

    usuario_id: int | None = None
    accion: str | None = None
    desde: date | None = None
    hasta: date | None = None
    movimiento_id: int | None = None
    pagina: int = 1


def _inicio_dia_utc(dia: date) -> datetime:
    zona = ZoneInfo(obtener_configuracion().APP_TIMEZONE)
    return datetime.combine(dia, time.min, tzinfo=zona)


def _consulta(f: FiltrosAuditoria) -> Select:  # type: ignore[type-arg]
    consulta = select(Auditoria)
    if f.usuario_id is not None:
        consulta = consulta.where(Auditoria.usuario_id == f.usuario_id)
    if f.accion:
        consulta = consulta.where(Auditoria.accion == f.accion)
    if f.desde:
        consulta = consulta.where(Auditoria.ocurrido_en >= _inicio_dia_utc(f.desde))
    if f.hasta:
        siguiente = _inicio_dia_utc(f.hasta + timedelta(days=1))
        consulta = consulta.where(Auditoria.ocurrido_en < siguiente)
    if f.movimiento_id is not None:
        consulta = consulta.where(Auditoria.movimiento_id == f.movimiento_id)
    return consulta


def contar(db: Session, f: FiltrosAuditoria) -> int:
    subconsulta = _consulta(f).subquery()
    return db.scalar(select(func.count()).select_from(subconsulta)) or 0


def pagina(db: Session, f: FiltrosAuditoria) -> list[Auditoria]:
    """Una página, lo más reciente primero."""
    numero = max(1, f.pagina)
    consulta = (
        _consulta(f)
        .order_by(Auditoria.ocurrido_en.desc(), Auditoria.id.desc())
        .limit(TAMANO_PAGINA)
        .offset((numero - 1) * TAMANO_PAGINA)
    )
    return list(db.scalars(consulta))


def iterar(db: Session, f: FiltrosAuditoria, limite: int = MAX_FILAS_CSV):  # type: ignore[no-untyped-def]
    """Todas las filas filtradas para el CSV, lo más reciente primero."""
    consulta = (
        _consulta(f)
        .order_by(Auditoria.ocurrido_en.desc(), Auditoria.id.desc())
        .limit(limite)
        .execution_options(yield_per=1000)
    )
    yield from db.scalars(consulta)
