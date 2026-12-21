"""Cambios de Prima con aprobación del administrador (ajuste del 2026-12-20).

Quien no tiene el permiso prima.aprobar (el analista) no cambia Prima directamente cuando el
cambio la saca de un valor ya puesto o la deja en «No Prima»: se guarda una solicitud y el
valor de la asignación sigue igual hasta que el administrador la aprueba. Poner «Prima» en un
registro vacío sigue siendo directo (es la clasificación diaria). El administrador cambia
Prima directamente y aprueba o rechaza las solicitudes.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app import reloj
from app.models.catalogos import CatLob
from app.models.movimientos import Asignacion, Movimiento, SolicitudPrima
from app.models.usuarios import Usuario
from app.services import auditoria_service
from app.services.auth_service import Cliente
from app.services.validacion import texto_opcional

PERMISO = "prima.aprobar"
NO_PRIMA = "No Prima"
MSG_ENVIADA = (
    "El cambio de Prima quedó pendiente: se aplicará cuando el administrador de bancos lo apruebe."
)


def requiere_aprobacion(anterior: str | None, nuevo: str | None) -> bool:
    """Sale de un valor ya puesto o llega a «No Prima». Vacío a «Prima» es directo."""
    return anterior != nuevo and (nuevo == NO_PRIMA or anterior is not None)


def texto(valor: str | None) -> str:
    return valor or "(vacío)"


def _auditar(
    db: Session,
    accion: str,
    usuario: Usuario,
    s: SolicitudPrima,
    cliente: Cliente | None,
    detalle: str | None = None,
) -> None:
    auditoria_service.registrar(
        db,
        accion,
        usuario=usuario,
        entidad="asignacion",
        entidad_id=s.asignacion_id,
        movimiento_id=s.movimiento_id,
        antes={"es_prima": s.valor_anterior},
        despues={"es_prima": s.valor_nuevo, "solicitud": s.id, "estado": s.estado},
        detalle=detalle,
        ip=cliente.ip if cliente else None,
        user_agent=cliente.user_agent if cliente else None,
    )


def pendientes_de(db: Session, asignacion_ids: Sequence[int]) -> dict[int, SolicitudPrima]:
    """Solicitud pendiente de cada asignación (si la tiene)."""
    ids = list(asignacion_ids)
    if not ids:
        return {}
    consulta = select(SolicitudPrima).where(
        SolicitudPrima.estado == "pendiente", SolicitudPrima.asignacion_id.in_(ids)
    )
    return {s.asignacion_id: s for s in db.scalars(consulta) if s.asignacion_id is not None}


def pendiente(db: Session, asignacion_id: int) -> SolicitudPrima | None:
    return pendientes_de(db, [asignacion_id]).get(asignacion_id)


def _cerrar(s: SolicitudPrima, estado: str, usuario: Usuario, nota: str | None) -> None:
    s.estado = estado
    s.resuelto_por_id = usuario.id
    s.resuelto_en = reloj.ahora()
    s.nota_resolucion = nota[:300] if nota else None


def solicitar(
    db: Session,
    asignacion: Asignacion,
    nuevo: str | None,
    usuario: Usuario,
    cliente: Cliente | None = None,
) -> SolicitudPrima:
    """Guarda la solicitud (reemplaza la pendiente anterior de esa parte). Sin commit."""
    previa = pendiente(db, asignacion.id)
    if previa is not None and previa.valor_nuevo == nuevo:
        return previa
    if previa is not None:
        _cerrar(previa, "cancelada", usuario, "Reemplazada por una solicitud nueva")
        _auditar(db, "PRIMA_CANCELADA", usuario, previa, cliente, previa.nota_resolucion)
    s = SolicitudPrima(
        asignacion_id=asignacion.id,
        movimiento_id=asignacion.movimiento_id,
        valor_anterior=asignacion.es_prima,
        valor_nuevo=nuevo,
        estado="pendiente",
        solicitado_por_id=usuario.id,
    )
    db.add(s)
    db.flush()
    _auditar(
        db,
        "PRIMA_SOLICITADA",
        usuario,
        s,
        cliente,
        f"{texto(s.valor_anterior)} a {texto(s.valor_nuevo)}, pendiente de aprobación",
    )
    return s


def cancelar_de(
    db: Session,
    asignacion_ids: Sequence[int],
    usuario: Usuario,
    razon: str,
    cliente: Cliente | None = None,
) -> int:
    """Cancela las pendientes de esas partes (cambio directo del administrador o parte quitada)."""
    canceladas = 0
    for s in pendientes_de(db, asignacion_ids).values():
        _cerrar(s, "cancelada", usuario, razon)
        _auditar(db, "PRIMA_CANCELADA", usuario, s, cliente, razon)
        canceladas += 1
    return canceladas


@dataclass
class Resultado:
    hechas: int
    errores: list[str]


def _solicitudes(db: Session, ids: Sequence[int]) -> list[SolicitudPrima]:
    unicos = list(dict.fromkeys(ids))
    if not unicos:
        return []
    return list(db.scalars(select(SolicitudPrima).where(SolicitudPrima.id.in_(unicos))))


def aprobar(
    db: Session, ids: Sequence[int], usuario: Usuario, cliente: Cliente | None = None
) -> Resultado:
    """Aplica cada solicitud pendiente si el valor no cambió desde que se pidió. Sin commit."""
    hechas, errores = 0, []
    for s in _solicitudes(db, ids):
        if s.estado != "pendiente":
            errores.append(f"La solicitud {s.id} ya estaba {s.estado}.")
            continue
        a = db.get(Asignacion, s.asignacion_id) if s.asignacion_id is not None else None
        if a is None:
            errores.append(f"La solicitud {s.id}: la parte ya no existe.")
            continue
        if db.get_one(Movimiento, a.movimiento_id).eliminado:
            errores.append(f"La solicitud {s.id}: el movimiento está eliminado.")
            continue
        if a.es_prima != s.valor_anterior:
            errores.append(
                f"La solicitud {s.id}: Prima cambió desde que se pidió "
                f"(ahora {texto(a.es_prima)}). Recházala y que se pida de nuevo."
            )
            continue
        a.es_prima = s.valor_nuevo
        a.actualizado_por_id = usuario.id
        _cerrar(s, "aprobada", usuario, None)
        _auditar(
            db,
            "PRIMA_APROBADA",
            usuario,
            s,
            cliente,
            f"{texto(s.valor_anterior)} a {texto(s.valor_nuevo)}",
        )
        hechas += 1
    db.flush()
    return Resultado(hechas, errores)


def rechazar(
    db: Session,
    ids: Sequence[int],
    usuario: Usuario,
    nota: str | None = None,
    cliente: Cliente | None = None,
) -> Resultado:
    """Rechaza las pendientes; la asignación no cambia. Sin commit."""
    razon = texto_opcional(nota, 300, "La nota")
    hechas, errores = 0, []
    for s in _solicitudes(db, ids):
        if s.estado != "pendiente":
            errores.append(f"La solicitud {s.id} ya estaba {s.estado}.")
            continue
        _cerrar(s, "rechazada", usuario, razon)
        _auditar(db, "PRIMA_RECHAZADA", usuario, s, cliente, razon)
        hechas += 1
    db.flush()
    return Resultado(hechas, errores)


def contar_pendientes(db: Session) -> int:
    return db.scalar(select(func.count()).where(SolicitudPrima.estado == "pendiente")) or 0


@dataclass(frozen=True)
class FilaSolicitud:
    solicitud: SolicitudPrima
    asignacion_id: int | None
    movimiento_id: int
    orden: int | None
    post_date: date
    reference: str | None
    insured: str | None
    lob: str | None
    monto: int | None
    solicitante: str
    solicitado_en: datetime


def listar_pendientes(db: Session, limite: int = 500) -> list[FilaSolicitud]:
    """Pendientes de la más antigua a la más reciente, con los datos para decidir."""
    quien = aliased(Usuario)
    consulta = (
        select(
            SolicitudPrima,
            Asignacion.orden,
            Movimiento.post_date,
            Movimiento.reference,
            Asignacion.insured,
            CatLob.valor,
            Asignacion.monto_centavos,
            quien.username,
        )
        .join(Movimiento, Movimiento.id == SolicitudPrima.movimiento_id)
        .outerjoin(Asignacion, Asignacion.id == SolicitudPrima.asignacion_id)
        .outerjoin(CatLob, CatLob.id == Asignacion.lob_id)
        .join(quien, quien.id == SolicitudPrima.solicitado_por_id)
        .where(SolicitudPrima.estado == "pendiente")
        .order_by(SolicitudPrima.creado_en, SolicitudPrima.id)
        .limit(limite)
    )
    return [
        FilaSolicitud(
            s, s.asignacion_id, s.movimiento_id, orden, fecha, ref, ins, lob, monto, u, s.creado_en
        )
        for s, orden, fecha, ref, ins, lob, monto, u in db.execute(consulta)
    ]


def ultimo_id(db: Session) -> int:
    return db.scalar(select(func.max(SolicitudPrima.id))) or 0


def hay_nuevas(db: Session, movimiento_id: int, desde_id: int) -> bool:
    """¿Se creó una solicitud pendiente para el movimiento después de desde_id?"""
    consulta = select(SolicitudPrima.id).where(
        SolicitudPrima.movimiento_id == movimiento_id,
        SolicitudPrima.estado == "pendiente",
        SolicitudPrima.id > desde_id,
    )
    return db.scalar(consulta.limit(1)) is not None
