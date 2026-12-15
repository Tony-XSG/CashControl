"""Comentarios de seguimiento (B8.3). No se editan ni se borran; el administrador los anula."""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app import reloj
from app.importers.limpieza import clave_catalogo
from app.models.catalogos import (
    CatalogoBase,
    CatDependency,
    CatNextAction,
    CatOwner,
    CatStatus,
    CatStopper,
)
from app.models.comentarios import Comentario
from app.models.movimientos import Asignacion, Movimiento
from app.models.usuarios import Usuario
from app.security.entradas import limpiar_texto
from app.services import auditoria_service
from app.services.auth_service import Cliente
from app.services.validacion import (
    ErrorEdicion,
    motivo,
    no_eliminado,
    texto_opcional,
)

# Status con reglas propias (se comparan sin mayúsculas, acentos ni espacios).
STATUS_CONCILIADO = "conciliado"
STATUS_STOPPED = "stopped"
COMENTARIO_MIN = 3
COMENTARIO_MAX = 4000
SOPORTE_MAX = 1000
DIAS_OBJETIVO_MAX = 365


@dataclass
class DatosComentario:
    """Lo que envía el formulario. Responsable y fecha los pone el servidor (C7)."""

    status_id: int | None = None
    stopper_id: int | None = None
    dependency_id: int | None = None
    owner_id: int | None = None
    next_action_id: int | None = None
    fecha_objetivo: date | None = None
    comentario: str = ""
    soporte: str | None = None


@dataclass(frozen=True)
class ComentarioVista:
    """Comentario con los nombres de catálogo y del autor, para la pantalla."""

    comentario: Comentario
    status: str | None
    stopper: str | None
    dependency: str | None
    owner: str | None
    next_action: str | None
    autor: str | None
    anulado_por: str | None


def _activo(db: Session, modelo: type[CatalogoBase], valor_id: int | None) -> CatalogoBase | None:
    """C8: solo valores activos. None si no se eligió."""
    if valor_id is None:
        return None
    fila = db.get(modelo, valor_id)
    if fila is None or not fila.activo:
        raise ErrorEdicion("Elige valores activos de los catálogos.")
    return fila


def validar(db: Session, datos: DatosComentario, hoy: date) -> dict[str, Any]:
    """Reglas C1 a C6 y C8. Devuelve los valores limpios o lanza ErrorEdicion."""
    errores: list[str] = []
    try:
        texto = limpiar_texto(
            datos.comentario, COMENTARIO_MAX, COMENTARIO_MIN, nombre="El comentario"
        )
    except ValueError as error:
        errores.append(str(error))
        texto = ""
    try:
        soporte = texto_opcional(datos.soporte, SOPORTE_MAX, "Subject/Support")
    except ErrorEdicion as error:
        errores.extend(error.errores)
        soporte = None
    try:
        status = _activo(db, CatStatus, datos.status_id)
        for modelo, valor in (
            (CatStopper, datos.stopper_id),
            (CatDependency, datos.dependency_id),
            (CatOwner, datos.owner_id),
            (CatNextAction, datos.next_action_id),
        ):
            _activo(db, modelo, valor)
    except ErrorEdicion as error:
        raise ErrorEdicion(errores + error.errores) from error
    if status is None:
        errores.append("El status es obligatorio.")
    clave = clave_catalogo(status.valor) if status else ""
    faltan = None in (datos.next_action_id, datos.owner_id, datos.fecha_objetivo)
    if status is not None and clave != STATUS_CONCILIADO and faltan:
        errores.append(
            "Si el status no es Conciliado, la siguiente acción, el owner y la fecha "
            "objetivo son obligatorios."
        )
    if clave == STATUS_STOPPED and (datos.stopper_id is None or datos.dependency_id is None):
        errores.append("Con status Stopped, el stopper y la dependencia son obligatorios.")
    elif datos.stopper_id is not None and datos.dependency_id is None:
        errores.append("Si eliges un stopper, la dependencia es obligatoria.")
    if datos.fecha_objetivo is not None and not (
        hoy <= datos.fecha_objetivo <= hoy + timedelta(days=DIAS_OBJETIVO_MAX)
    ):
        errores.append("La fecha objetivo debe estar entre hoy y un año a partir de hoy.")
    if errores:
        raise ErrorEdicion(errores)
    return {"comentario": texto, "soporte": soporte, "status": status}


def crear(
    db: Session,
    asignacion_id: int,
    datos: DatosComentario,
    usuario: Usuario,
    cliente: Cliente | None = None,
) -> Comentario:
    """Crea el comentario y su auditoría (no hace commit)."""
    asignacion = db.get(Asignacion, asignacion_id)
    if asignacion is None:
        raise ErrorEdicion("El registro no existe")
    no_eliminado(db.get_one(Movimiento, asignacion.movimiento_id))
    limpio = validar(db, datos, reloj.hoy())
    comentario = Comentario(
        asignacion_id=asignacion.id,
        status_id=datos.status_id,
        stopper_id=datos.stopper_id,
        dependency_id=datos.dependency_id,
        owner_id=datos.owner_id,
        next_action_id=datos.next_action_id,
        responsable_id=usuario.id,
        fecha_comentario=reloj.ahora(),
        fecha_objetivo=datos.fecha_objetivo,
        comentario=limpio["comentario"],
        soporte=limpio["soporte"],
    )
    db.add(comentario)
    db.flush()
    despues = {
        "status": limpio["status"].valor,
        "stopper": _nombre(db, CatStopper, datos.stopper_id),
        "dependency": _nombre(db, CatDependency, datos.dependency_id),
        "owner": _nombre(db, CatOwner, datos.owner_id),
        "next_action": _nombre(db, CatNextAction, datos.next_action_id),
        "fecha_objetivo": datos.fecha_objetivo.isoformat() if datos.fecha_objetivo else None,
        "comentario": limpio["comentario"],
        "soporte": limpio["soporte"],
    }
    auditoria_service.registrar(
        db,
        "COMENTARIO_CREAR",
        usuario=usuario,
        entidad="comentario",
        entidad_id=comentario.id,
        movimiento_id=asignacion.movimiento_id,
        despues={k: v for k, v in despues.items() if v is not None},
        detalle=f"Asignación {asignacion.id}",
        ip=cliente.ip if cliente else None,
        user_agent=cliente.user_agent if cliente else None,
    )
    return comentario


def anular(
    db: Session,
    comentario_id: int,
    asignacion_id: int,
    texto_motivo: str | None,
    usuario: Usuario,
    cliente: Cliente | None = None,
) -> Comentario:
    """C11: el administrador anula con motivo. El comentario se conserva."""
    comentario = db.get(Comentario, comentario_id)
    if comentario is None or comentario.asignacion_id != asignacion_id:
        raise ErrorEdicion("El comentario no existe")
    if comentario.anulado:
        raise ErrorEdicion("El comentario ya está anulado")
    razon = motivo(texto_motivo)
    comentario.anulado = True
    comentario.anulado_por_id = usuario.id
    comentario.anulado_en = reloj.ahora()
    comentario.motivo_anulacion = razon
    asignacion = db.get_one(Asignacion, comentario.asignacion_id)
    auditoria_service.registrar(
        db,
        "COMENTARIO_ANULAR",
        usuario=usuario,
        entidad="comentario",
        entidad_id=comentario.id,
        movimiento_id=asignacion.movimiento_id,
        antes={"anulado": False},
        despues={"anulado": True},
        detalle=razon,
        ip=cliente.ip if cliente else None,
        user_agent=cliente.user_agent if cliente else None,
    )
    return comentario


def _nombre(db: Session, modelo: type[CatalogoBase], valor_id: int | None) -> str | None:
    fila = db.get(modelo, valor_id) if valor_id is not None else None
    return fila.valor if fila else None


def listar(db: Session, asignacion_id: int, con_anulados: bool) -> list[ComentarioVista]:
    """C10: comentarios de la asignación, el más reciente primero, con autor."""
    autor = aliased(Usuario)
    anulador = aliased(Usuario)
    consulta = (
        select(
            Comentario,
            CatStatus.valor,
            CatStopper.valor,
            CatDependency.valor,
            CatOwner.valor,
            CatNextAction.valor,
            autor.nombre_completo,
            anulador.nombre_completo,
        )
        .join(CatStatus, CatStatus.id == Comentario.status_id)
        .outerjoin(CatStopper, CatStopper.id == Comentario.stopper_id)
        .outerjoin(CatDependency, CatDependency.id == Comentario.dependency_id)
        .outerjoin(CatOwner, CatOwner.id == Comentario.owner_id)
        .outerjoin(CatNextAction, CatNextAction.id == Comentario.next_action_id)
        .outerjoin(autor, autor.id == Comentario.responsable_id)
        .outerjoin(anulador, anulador.id == Comentario.anulado_por_id)
        .where(Comentario.asignacion_id == asignacion_id)
        .order_by(Comentario.fecha_comentario.desc(), Comentario.id.desc())
    )
    if not con_anulados:
        consulta = consulta.where(Comentario.anulado.is_(False))
    return [ComentarioVista(*fila) for fila in db.execute(consulta)]


def opciones(db: Session) -> dict[str, list[CatalogoBase]]:
    """Valores activos de cada catálogo del formulario (C8)."""

    def activos(modelo: type[CatalogoBase]) -> list[CatalogoBase]:
        consulta = select(modelo).where(modelo.activo.is_(True))
        return list(db.scalars(consulta.order_by(modelo.orden, modelo.valor)))

    return {
        "statuses": activos(CatStatus),
        "stoppers": activos(CatStopper),
        "dependencies": activos(CatDependency),
        "owners": activos(CatOwner),
        "next_actions": activos(CatNextAction),
    }
