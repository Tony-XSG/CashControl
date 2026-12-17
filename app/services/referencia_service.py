"""Additional Reference y sin comprobante de una asignación (Cambio 1, sección 5).

Solo el administrador de bancos (permiso referencia_adicional.editar) los modifica, siempre con
su contraseña y, cuando se cambia un valor existente, con motivo (R1 a R7). Las funciones de este
módulo no hacen commit, salvo el registro de un fallo de contraseña, que va en una transacción
propia (ver auth_service.exigir_reautenticacion).
"""

from collections.abc import Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import reloj
from app.models.catalogos import CatLob, CatReferenciaAdicional
from app.models.movimientos import Asignacion, Movimiento
from app.models.usuarios import Usuario
from app.services import auditoria_service, auth_service
from app.services.auth_service import Cliente
from app.services.usuarios_service import ErrorValidacion
from app.services.validacion import ErrorEdicion, motivo, no_eliminado

PERMISO = "referencia_adicional.editar"
MSG_SOLO_ADMIN = "Solo el administrador de bancos puede modificar Additional Reference."
MSG_SEPARAR_SOLO_ADMIN = (
    "Solo el administrador de bancos puede separar un movimiento con Additional Reference "
    "o sin comprobante."
)
MSG_USA_CAMBIAR = "Additional Reference y sin comprobante se cambian con el botón Cambiar."
MSG_AMBOS = "Elige referencia adicional o sin comprobante, no ambos"
MSG_SIN_CAMBIOS = "No hay cambios que guardar."
MSG_SIN_LOB = "Primero asigna la LoB del registro."
MSG_SIN_CODIGO = "Define el código de cierre de esta línea en Catálogos"
MSG_DESTINO = "Elige un cierre abierto de la línea del registro."
MSG_CODIGO = "La LoB del registro no corresponde al código de cierre de {ref}."


class ErrorPermisoCampo(ErrorEdicion):
    """R1: el usuario no puede modificar Additional Reference ni sin comprobante (403)."""


def reautenticar(db: Session, usuario: Usuario, password: str, cliente: Cliente | None) -> None:
    """R6 con el error de edición. Llamar antes de cualquier escritura de la acción."""
    try:
        auth_service.exigir_reautenticacion(
            db, usuario, password, cliente or Cliente(ip=None, user_agent=None)
        )
    except ErrorValidacion as error:
        raise ErrorEdicion(error.errores) from error


def exigir_permiso_campo(
    puede: bool,
    actual_ref: int | None,
    actual_sin: bool,
    nuevo_ref: int | None,
    nuevo_sin: bool,
    mensaje: str = MSG_SOLO_ADMIN,
) -> None:
    """R1: sin permiso, un valor distinto del actual es 403; uno igual se ignora."""
    if puede:
        return
    if nuevo_ref != actual_ref or bool(nuevo_sin) != bool(actual_sin):
        raise ErrorPermisoCampo(mensaje)


def tiene_referencia(asignacion: Asignacion) -> bool:
    """Si la asignación tiene referencia o sin comprobante (campos protegidos)."""
    return asignacion.referencia_adicional_id is not None or bool(asignacion.sin_comprobante)


def _ref(db: Session, ref_id: int | None) -> CatReferenciaAdicional | None:
    return db.get(CatReferenciaAdicional, ref_id) if ref_id is not None else None


def mensaje_cerrado(ref: CatReferenciaAdicional) -> str:
    """Texto para un cierre cerrado."""
    return f"El cierre {ref.valor} está cerrado. Reábrelo primero."


def exigir_cierres_abiertos(db: Session, asignaciones: Iterable[Asignacion]) -> None:
    """R4 y R5: todos los cierres de estas asignaciones deben estar abiertos."""
    errores: list[str] = []
    for ref_id in sorted({a.referencia_adicional_id for a in asignaciones} - {None}):
        ref = _ref(db, ref_id)
        if ref is not None and ref.estado != "abierto":
            errores.append(mensaje_cerrado(ref))
    if errores:
        raise ErrorEdicion(errores)


def codigo_de_lob(db: Session, lob_id: int | None) -> str | None:
    """Código de cierre de una LoB (None si no tiene LoB o código)."""
    lob = db.get(CatLob, lob_id) if lob_id is not None else None
    return lob.codigo_cierre if lob is not None else None


def validar_codigo(db: Session, ref_id: int | None, lob_id: int | None) -> str | None:
    """Un cierre (origen cierre) solo acepta asignaciones cuya LoB tenga su código.

    Las referencias históricas no se revisan: su estructura puede no existir.
    Devuelve el error o None.
    """
    ref = _ref(db, ref_id)
    if ref is None or ref.origen != "cierre":
        return None
    if codigo_de_lob(db, lob_id) != ref.lob_codigo:
        return MSG_CODIGO.format(ref=ref.valor)
    return None


def validar_destino(db: Session, ref_id: int, lob_id: int | None) -> list[str]:
    """La referencia nueva debe ser un cierre abierto con el código de la LoB."""
    if lob_id is None:
        return [MSG_SIN_LOB]
    codigo = codigo_de_lob(db, lob_id)
    if not codigo:
        return [MSG_SIN_CODIGO]
    ref = _ref(db, ref_id)
    if ref is None or ref.origen != "cierre" or ref.estado != "abierto":
        return [MSG_DESTINO]
    if ref.lob_codigo != codigo:
        return [MSG_CODIGO.format(ref=ref.valor)]
    return []


def cierres_abiertos_para(db: Session, lob_id: int | None) -> list[CatReferenciaAdicional]:
    """Cierres abiertos cuyo código coincide con el de la LoB (para la ventana Cambiar)."""
    codigo = codigo_de_lob(db, lob_id)
    if not codigo:
        return []
    consulta = (
        select(CatReferenciaAdicional)
        .where(
            CatReferenciaAdicional.origen == "cierre",
            CatReferenciaAdicional.estado == "abierto",
            CatReferenciaAdicional.lob_codigo == codigo,
        )
        .order_by(CatReferenciaAdicional.periodo.desc(), CatReferenciaAdicional.numero_b.desc())
    )
    return list(db.scalars(consulta))


def marcar_ref_asignada(asignacion: Asignacion, usuario: Usuario) -> None:
    """Sección 4: quién y cuándo cambió referencia_adicional_id."""
    asignacion.ref_asignada_en = reloj.ahora()
    asignacion.ref_asignada_por_id = usuario.id


def marcar_lob_asignada(asignacion: Asignacion, usuario: Usuario) -> None:
    """Sección 4: quién y cuándo se identificó la LoB. Sin LoB, sin fecha."""
    if asignacion.lob_id is None:
        asignacion.lob_asignado_en = None
        asignacion.lob_asignado_por_id = None
    else:
        asignacion.lob_asignado_en = reloj.ahora()
        asignacion.lob_asignado_por_id = usuario.id


# --- Cambio individual (sección 7.5) ----------------------------------------------------


def _acciones(
    antes_ref: int | None, antes_sin: bool, nuevo_ref: int | None, nuevo_sin: bool
) -> list[str]:
    """Acciones de auditoría que produce el cambio, en orden."""
    acciones: list[str] = []
    if antes_sin and not nuevo_sin:
        acciones.append("SIN_COMPROBANTE_QUITADO")
    if antes_ref != nuevo_ref:
        if antes_ref is None:
            acciones.append("REFADIC_ASIGNADA")
        elif nuevo_ref is None:
            acciones.append("REFADIC_QUITADA")
        else:
            acciones.append("REFADIC_CAMBIADA")
    if nuevo_sin and not antes_sin:
        acciones.append("SIN_COMPROBANTE_MARCADO")
    return acciones


# Acciones que exigen motivo según la tabla de la sección 3.
ACCIONES_CON_MOTIVO = {"REFADIC_CAMBIADA", "REFADIC_QUITADA", "SIN_COMPROBANTE_QUITADO"}


def cambiar_referencia(
    db: Session,
    asignacion_id: int,
    nuevo_ref: int | None,
    nuevo_sin: bool,
    password: str,
    texto_motivo: str | None,
    usuario: Usuario,
    cliente: Cliente | None = None,
) -> Asignacion:
    """Asigna, cambia o quita la referencia, o marca o desmarca sin comprobante.

    Contraseña siempre (R6). Motivo al cambiar o quitar un valor existente (R7). El cierre
    actual y el nuevo deben estar abiertos y el nuevo debe tener el código de la LoB.
    Quien llama debe verificar el permiso referencia_adicional.editar.
    """
    asignacion = db.get(Asignacion, asignacion_id)
    if asignacion is None:
        raise ErrorEdicion("El registro no existe")
    reautenticar(db, usuario, password, cliente)
    movimiento = db.get_one(Movimiento, asignacion.movimiento_id)
    no_eliminado(movimiento)
    if nuevo_ref is not None and nuevo_sin:
        raise ErrorEdicion(MSG_AMBOS)
    antes_ref, antes_sin = asignacion.referencia_adicional_id, bool(asignacion.sin_comprobante)
    acciones = _acciones(antes_ref, antes_sin, nuevo_ref, nuevo_sin)
    if not acciones:
        raise ErrorEdicion(MSG_SIN_CAMBIOS)
    errores: list[str] = []
    actual = _ref(db, antes_ref)
    if actual is not None and nuevo_ref != antes_ref and actual.estado != "abierto":
        errores.append(mensaje_cerrado(actual))
    if nuevo_ref is not None and nuevo_ref != antes_ref:
        errores.extend(validar_destino(db, nuevo_ref, asignacion.lob_id))
    razon: str | None = None
    if ACCIONES_CON_MOTIVO & set(acciones):
        try:
            razon = motivo(texto_motivo)
        except ErrorEdicion as error:
            errores.extend(error.errores)
    elif (texto_motivo or "").strip():
        razon = motivo(texto_motivo)
    if errores:
        raise ErrorEdicion(errores)

    nueva = _ref(db, nuevo_ref)
    antes: dict[str, Any] = {
        "referencia_adicional": actual.valor if actual else None,
        "sin_comprobante": antes_sin,
    }
    despues: dict[str, Any] = {
        "referencia_adicional": nueva.valor if nueva else None,
        "sin_comprobante": nuevo_sin,
    }
    if nuevo_ref != antes_ref:
        asignacion.referencia_adicional_id = nuevo_ref
        marcar_ref_asignada(asignacion, usuario)
    asignacion.sin_comprobante = nuevo_sin
    asignacion.actualizado_por_id = usuario.id
    db.flush()
    for accion in acciones:
        auditoria_service.registrar(
            db,
            accion,
            usuario=usuario,
            entidad="asignacion",
            entidad_id=asignacion.id,
            movimiento_id=movimiento.id,
            antes=antes,
            despues=despues,
            detalle=razon,
            ip=cliente.ip if cliente else None,
            user_agent=cliente.user_agent if cliente else None,
        )
    return asignacion
