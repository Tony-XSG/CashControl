"""Edición de un registro: clasificación (asignación), Por confirmar, datos del banco (B8.5),
eliminar y restaurar (B8.6). Cada operación deja su auditoría y no hace commit."""

from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import reloj
from app.models.catalogos import CatLob, CatReferenciaAdicional
from app.models.movimientos import VALORES_PRIMA, Asignacion, Movimiento
from app.models.usuarios import Usuario
from app.services import auditoria_service, prima_service, referencia_service
from app.services.auth_service import Cliente
from app.services.normalizacion import leer_monto_captura, texto_decimal
from app.services.validacion import (
    ErrorEdicion,
    diferencias,
    motivo,
    no_eliminado,
    nombre_catalogo,
    texto_opcional,
    valor_catalogo,
)

MSG_SIN_CAMBIOS = "No hay cambios que guardar."
MSG_MONTO = "Reabre la confirmación y reajusta la separación primero."


def _auditar(
    db: Session,
    accion: str,
    usuario: Usuario,
    entidad: str,
    entidad_id: int,
    movimiento_id: int,
    antes: dict[str, Any] | None,
    despues: dict[str, Any] | None,
    detalle: str | None,
    cliente: Cliente | None,
) -> None:
    auditoria_service.registrar(
        db,
        accion,
        usuario=usuario,
        entidad=entidad,
        entidad_id=entidad_id,
        movimiento_id=movimiento_id,
        antes=antes,
        despues=despues,
        detalle=detalle,
        ip=cliente.ip if cliente else None,
        user_agent=cliente.user_agent if cliente else None,
    )


# --- Clasificación ---------------------------------------------------------------------


@dataclass
class DatosClasificacion:
    """Campos de clasificación de una asignación.

    Additional Reference y sin comprobante ya no se clasifican aquí: solo el administrador
    los cambia con cambiar_referencia (Cambio 1, R1).
    """

    lob_id: int | None = None
    es_prima: str | None = None
    policy_number: str | None = None
    insured: str | None = None


def _foto_asignacion(db: Session, a: Asignacion) -> dict[str, Any]:
    return {
        "lob": nombre_catalogo(db, CatLob, a.lob_id),
        "es_prima": a.es_prima,
        "referencia_adicional": nombre_catalogo(
            db, CatReferenciaAdicional, a.referencia_adicional_id
        ),
        "sin_comprobante": a.sin_comprobante,
        "policy_number": a.policy_number,
        "insured": a.insured,
    }


def editar_clasificacion(
    db: Session,
    asignacion_id: int,
    datos: DatosClasificacion,
    usuario: Usuario,
    cliente: Cliente | None = None,
    puede_aprobar_prima: bool = True,
) -> Asignacion:
    """LoB, Prima, póliza y asegurado (ASIG_EDITAR).

    Sin prima.aprobar, un cambio de Prima que requiere aprobación no se aplica: queda una
    solicitud pendiente (PRIMA_SOLICITADA) y el resto de los campos sí se guarda.
    """
    asignacion = db.get(Asignacion, asignacion_id)
    if asignacion is None:
        raise ErrorEdicion("El registro no existe")
    movimiento = db.get_one(Movimiento, asignacion.movimiento_id)
    no_eliminado(movimiento)
    errores = [
        e
        for e in (
            valor_catalogo(db, CatLob, datos.lob_id, asignacion.lob_id, "LoB"),
            referencia_service.validar_codigo(db, asignacion.referencia_adicional_id, datos.lob_id)
            if datos.lob_id != asignacion.lob_id
            else None,
        )
        if e
    ]
    if datos.es_prima not in (None, *VALORES_PRIMA):
        errores.append("Prima inválida.")
    try:
        policy = texto_opcional(datos.policy_number, 100, "Policy Number")
        insured = texto_opcional(datos.insured, 300, "Insured")
    except ErrorEdicion as error:
        errores.extend(error.errores)
        policy = insured = None
    num_partes = db.scalar(select(func.count()).where(Asignacion.movimiento_id == movimiento.id))
    if (num_partes or 0) >= 2 and (datos.lob_id is None or insured is None):
        errores.append("En un movimiento separado, cada parte exige LoB e Insured.")
    if errores:
        raise ErrorEdicion(errores)
    antes = _foto_asignacion(db, asignacion)
    pedir_prima = not puede_aprobar_prima and prima_service.requiere_aprobacion(
        asignacion.es_prima, datos.es_prima
    )
    if datos.lob_id != asignacion.lob_id:
        asignacion.lob_id = datos.lob_id
        referencia_service.marcar_lob_asignada(asignacion, usuario)
    if not pedir_prima and datos.es_prima != asignacion.es_prima:
        prima_service.cancelar_de(
            db, [asignacion.id], usuario, "Prima se cambió directamente", cliente
        )
        asignacion.es_prima = datos.es_prima
    asignacion.policy_number = policy
    asignacion.insured = insured
    viejo, nuevo = diferencias(antes, _foto_asignacion(db, asignacion))
    if not nuevo and not pedir_prima:
        raise ErrorEdicion(MSG_SIN_CAMBIOS)
    if nuevo:
        asignacion.actualizado_por_id = usuario.id
        db.flush()
        _auditar(
            db,
            "ASIG_EDITAR",
            usuario,
            "asignacion",
            asignacion.id,
            movimiento.id,
            viejo,
            nuevo,
            None,
            cliente,
        )
    if pedir_prima:
        prima_service.solicitar(db, asignacion, datos.es_prima, usuario, cliente)
    return asignacion


# --- Por confirmar (K7) ----------------------------------------------------------------


def cambiar_por_confirmar(
    db: Session,
    movimiento_id: int,
    valor: bool,
    usuario: Usuario,
    cliente: Cliente | None = None,
) -> Movimiento:
    """Activa o quita la bandera Por Confirmar mientras el monto no esté confirmado."""
    movimiento = db.get(Movimiento, movimiento_id)
    if movimiento is None:
        raise ErrorEdicion("El movimiento no existe")
    no_eliminado(movimiento)
    if movimiento.monto_confirmado:
        raise ErrorEdicion("El monto ya fue confirmado: la bandera Por Confirmar no se cambia.")
    if movimiento.por_confirmar == valor:
        raise ErrorEdicion(MSG_SIN_CAMBIOS)
    antes = {"por_confirmar": movimiento.por_confirmar}
    movimiento.por_confirmar = valor
    movimiento.actualizado_por_id = usuario.id
    db.flush()
    _auditar(
        db,
        "MOV_POR_CONFIRMAR",
        usuario,
        "movimiento",
        movimiento.id,
        movimiento.id,
        antes,
        {"por_confirmar": valor},
        None,
        cliente,
    )
    return movimiento


# --- Datos del banco (B8.5) -------------------------------------------------------------

# Campo del formulario: (atributo, máximo, título).
CAMPOS_TEXTO_BANCO: tuple[tuple[str, int, str], ...] = (
    ("trc_number", 50, "TRC Number"),
    ("account_number", 40, "Account Number"),
    ("account_type", 60, "Account Type"),
    ("account_name", 200, "Account Name"),
    ("reference", 500, "Reference"),
    ("descripcion_banco", 4000, "Description"),
    ("tipo_banco", 500, "Type"),
    ("texto_banco", 4000, "Text"),
)


@dataclass
class DatosBanco:
    """Campos del banco tal como llegan del formulario (texto)."""

    account: str = ""
    post_date: str = ""
    monto: str = ""
    trc_number: str | None = None
    account_number: str | None = None
    account_type: str | None = None
    account_name: str | None = None
    reference: str | None = None
    descripcion_banco: str | None = None
    tipo_banco: str | None = None
    texto_banco: str | None = None
    motivo: str = ""
    mi_password: str = ""


def _foto_banco(m: Movimiento) -> dict[str, Any]:
    foto: dict[str, Any] = {campo: getattr(m, campo) for campo, _, _ in CAMPOS_TEXTO_BANCO}
    foto["account"] = m.account
    foto["post_date"] = m.post_date.isoformat()
    foto["monto_original"] = texto_decimal(m.monto_original_centavos)
    return foto


def _leer_banco(datos: DatosBanco, hoy: date) -> tuple[dict[str, Any], int, list[str]]:
    """Valida los campos. Devuelve (valores, monto en centavos, errores)."""
    errores: list[str] = []
    valores: dict[str, Any] = {}
    for campo, maximo, titulo in CAMPOS_TEXTO_BANCO:
        try:
            valores[campo] = texto_opcional(getattr(datos, campo), maximo, titulo)
        except ErrorEdicion as error:
            errores.extend(error.errores)
    texto_account = datos.account.strip()
    if texto_account == "":
        valores["account"] = None
    elif texto_account.isdigit() and len(texto_account) <= 4:
        valores["account"] = int(texto_account)
    else:
        errores.append("Account debe tener hasta 4 dígitos.")
    try:
        fecha = date.fromisoformat(datos.post_date.strip())
        if fecha > hoy:
            errores.append("Post Date no puede ser futura.")
        valores["post_date"] = fecha
    except ValueError:
        errores.append("Post Date inválida (usa AAAA-MM-DD).")
    try:
        centavos = leer_monto_captura(datos.monto)
        if centavos == 0:
            errores.append("El monto no puede ser cero.")
    except ValueError:
        errores.append("Monto inválido.")
        centavos = 0
    return valores, centavos, errores


def editar_banco(
    db: Session,
    movimiento_id: int,
    datos: DatosBanco,
    usuario: Usuario,
    cliente: Cliente | None = None,
) -> Movimiento:
    """Edita los campos del banco con motivo (MOV_EDITAR). hash_clave nunca se recalcula.

    R5: cambiar el monto de un movimiento con referencia o sin comprobante exige además la
    contraseña y que su cierre esté abierto.
    """
    movimiento = db.get(Movimiento, movimiento_id)
    if movimiento is None:
        raise ErrorEdicion("El movimiento no existe")
    no_eliminado(movimiento)
    valores, centavos, errores = _leer_banco(datos, reloj.hoy())
    try:
        razon = motivo(datos.motivo)
    except ErrorEdicion as error:
        errores.extend(error.errores)
    if errores:
        raise ErrorEdicion(errores)
    antes = _foto_banco(movimiento)
    partes: list[Asignacion] = list(movimiento.asignaciones)
    if centavos != movimiento.monto_original_centavos:
        if len(partes) != 1 or movimiento.monto_confirmado:
            raise ErrorEdicion(MSG_MONTO)
        if referencia_service.tiene_referencia(partes[0]):
            referencia_service.reautenticar(db, usuario, datos.mi_password, cliente)
            referencia_service.exigir_cierres_abiertos(db, partes)
        partes[0].monto_centavos = centavos
        partes[0].actualizado_por_id = usuario.id
        movimiento.monto_original_centavos = centavos
    for campo, valor in valores.items():
        setattr(movimiento, campo, valor)
    viejo, nuevo = diferencias(antes, _foto_banco(movimiento))
    if not nuevo:
        raise ErrorEdicion(MSG_SIN_CAMBIOS)
    movimiento.actualizado_por_id = usuario.id
    db.flush()
    _auditar(
        db,
        "MOV_EDITAR",
        usuario,
        "movimiento",
        movimiento.id,
        movimiento.id,
        viejo,
        nuevo,
        razon,
        cliente,
    )
    return movimiento


# --- Eliminar y restaurar (B8.6) --------------------------------------------------------


def eliminar(
    db: Session,
    movimiento_id: int,
    texto_motivo: str | None,
    usuario: Usuario,
    cliente: Cliente | None = None,
) -> Movimiento:
    """Eliminación lógica con motivo. Se conserva todo (MOV_ELIMINAR)."""
    movimiento = db.get(Movimiento, movimiento_id)
    if movimiento is None:
        raise ErrorEdicion("El movimiento no existe")
    if movimiento.eliminado:
        raise ErrorEdicion("El movimiento ya está eliminado")
    razon = motivo(texto_motivo)
    referencia_service.exigir_cierres_abiertos(db, movimiento.asignaciones)
    movimiento.eliminado = True
    movimiento.eliminado_en = reloj.ahora()
    movimiento.eliminado_por_id = usuario.id
    movimiento.motivo_eliminacion = razon
    movimiento.actualizado_por_id = usuario.id
    db.flush()
    _auditar(
        db,
        "MOV_ELIMINAR",
        usuario,
        "movimiento",
        movimiento.id,
        movimiento.id,
        {"eliminado": False},
        {"eliminado": True},
        razon,
        cliente,
    )
    return movimiento


def restaurar(
    db: Session,
    movimiento_id: int,
    usuario: Usuario,
    cliente: Cliente | None = None,
) -> Movimiento:
    """Quita la marca de eliminado (MOV_RESTAURAR). El motivo anterior queda en auditoría."""
    movimiento = db.get(Movimiento, movimiento_id)
    if movimiento is None:
        raise ErrorEdicion("El movimiento no existe")
    if not movimiento.eliminado:
        raise ErrorEdicion("El movimiento no está eliminado")
    referencia_service.exigir_cierres_abiertos(db, movimiento.asignaciones)
    antes = {"eliminado": True, "motivo_eliminacion": movimiento.motivo_eliminacion}
    movimiento.eliminado = False
    movimiento.eliminado_en = None
    movimiento.eliminado_por_id = None
    movimiento.motivo_eliminacion = None
    movimiento.actualizado_por_id = usuario.id
    db.flush()
    _auditar(
        db,
        "MOV_RESTAURAR",
        usuario,
        "movimiento",
        movimiento.id,
        movimiento.id,
        antes,
        {"eliminado": False},
        None,
        cliente,
    )
    return movimiento
