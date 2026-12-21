"""Separación de cuentas (B8.2): reparte un movimiento en partes. La valida el servidor."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.catalogos import CatLob, CatReferenciaAdicional
from app.models.comentarios import Comentario
from app.models.movimientos import VALORES_PRIMA, Asignacion, Movimiento
from app.models.usuarios import Usuario
from app.services import auditoria_service, prima_service, referencia_service
from app.services.auth_service import Cliente
from app.services.normalizacion import formatear_monto, leer_monto_captura, texto_decimal
from app.services.validacion import (
    ErrorEdicion,
    motivo,
    no_eliminado,
    nombre_catalogo,
    texto_opcional,
    valor_catalogo,
)

MAX_PARTES = 50
MSG_S1 = "La separación debe tener entre 1 y 50 partes"
MSG_S3 = "Cada parte debe tener un monto distinto de cero"
MSG_S7 = (
    "Aviso: hay partes idénticas (misma LoB, Insured, Policy Number y monto). Se guardaron; "
    "revisa que no sea una captura duplicada."
)
MSG_S8 = "Elige referencia adicional o sin comprobante, no ambos"
MSG_S9 = (
    "El monto ya fue confirmado por correo. Reabre la confirmación para modificar la separación"
)
MSG_S10 = "Esta parte tiene comentarios: indica a qué parte moverlos"


@dataclass
class ParteEntrada:
    """Una parte tal como llega del formulario. id vacío es una parte nueva."""

    id: int | None = None
    lob_id: int | None = None
    es_prima: str | None = None
    referencia_adicional_id: int | None = None
    sin_comprobante: bool = False
    policy_number: str | None = None
    insured: str | None = None
    monto: str = ""


@dataclass
class _ParteValida:
    entrada: ParteEntrada
    centavos: int
    policy_number: str | None
    insured: str | None


def foto_partes(db: Session, partes: list[Asignacion]) -> list[dict[str, Any]]:
    """Estado de las partes para la auditoría (montos como texto decimal)."""
    return [
        {
            "id": a.id,
            "orden": a.orden,
            "lob": nombre_catalogo(db, CatLob, a.lob_id),
            "es_prima": a.es_prima,
            "referencia_adicional": nombre_catalogo(
                db, CatReferenciaAdicional, a.referencia_adicional_id
            ),
            "sin_comprobante": a.sin_comprobante,
            "policy_number": a.policy_number,
            "insured": a.insured,
            "monto": texto_decimal(a.monto_centavos),
        }
        for a in partes
    ]


def _partes_actuales(db: Session, movimiento_id: int) -> list[Asignacion]:
    consulta = select(Asignacion).where(Asignacion.movimiento_id == movimiento_id)
    return list(db.scalars(consulta.order_by(Asignacion.orden)))


def _validar(
    db: Session,
    movimiento: Movimiento,
    partes: list[ParteEntrada],
    actuales: dict[int, Asignacion],
) -> list[_ParteValida]:
    """Reglas S1 a S8. Lanza ErrorEdicion con todos los errores encontrados."""
    if not 1 <= len(partes) <= MAX_PARTES:
        raise ErrorEdicion(MSG_S1)
    errores: list[str] = []
    validas: list[_ParteValida] = []
    original = movimiento.monto_original_centavos
    for numero, parte in enumerate(partes, start=1):
        if parte.id is not None and parte.id not in actuales:
            errores.append(f"La parte {numero} no pertenece a este movimiento")
            continue
        try:
            centavos = leer_monto_captura(parte.monto)
        except ValueError:
            errores.append(f"Monto inválido en la parte {numero}")
            continue
        try:
            policy = texto_opcional(parte.policy_number, 100, f"Policy Number de la parte {numero}")
            insured = texto_opcional(parte.insured, 300, f"Insured de la parte {numero}")
        except ErrorEdicion as error:
            errores.extend(error.errores)
            continue
        actual = actuales.get(parte.id) if parte.id is not None else None
        for modelo, valor, previo, nombre in (
            (CatLob, parte.lob_id, actual.lob_id if actual else None, "LoB"),
            (
                CatReferenciaAdicional,
                parte.referencia_adicional_id,
                actual.referencia_adicional_id if actual else None,
                "Referencia adicional",
            ),
        ):
            error = valor_catalogo(db, modelo, valor, previo, f"{nombre} de la parte {numero}")
            if error:
                errores.append(error)
        if parte.es_prima not in (None, *VALORES_PRIMA):
            errores.append(f"Prima inválida en la parte {numero}")
        if parte.sin_comprobante and parte.referencia_adicional_id is not None:
            errores.append(f"{MSG_S8} (parte {numero})")
        validas.append(_ParteValida(parte, centavos, policy, insured))
    if errores:
        raise ErrorEdicion(errores)

    # S4 ya no aplica (Dani, 2026-12-21): una parte puede ser negativa aunque el original sea
    # positivo, y al revés; basta con que ninguna sea cero y la suma cuadre.
    if any(v.centavos == 0 for v in validas):
        errores.append(MSG_S3)
    suma = sum(v.centavos for v in validas)
    if suma != original:
        errores.append(
            f"La suma de las partes ({formatear_monto(suma)}) no coincide con el monto "
            f"original ({formatear_monto(original)}). "
            f"Diferencia: {formatear_monto(original - suma)}"
        )
    if len(validas) >= 2:
        for numero, v in enumerate(validas, start=1):
            if v.entrada.lob_id is None or v.insured is None:
                errores.append(f"Falta LoB o Insured en la parte {numero}")
    if errores:
        raise ErrorEdicion(errores)
    return validas


def hay_identicas(partes: list[Asignacion]) -> bool:
    """S7 como aviso (Dani, 2026-12-21): dos partes con la misma LoB, Insured, Policy Number y
    monto se guardan, pero se avisa porque suele ser una captura duplicada."""
    claves = [
        (a.lob_id, (a.insured or "").casefold(), a.policy_number or "", a.monto_centavos)
        for a in partes
    ]
    return len(set(claves)) != len(claves)


def _previo(actuales: dict[int, Asignacion], parte: ParteEntrada) -> tuple[int | None, bool]:
    """Referencia y sin comprobante que la parte tiene hoy (una parte nueva no tiene)."""
    actual = actuales.get(parte.id) if parte.id is not None else None
    if actual is None:
        return None, False
    return actual.referencia_adicional_id, bool(actual.sin_comprobante)


def _tocada(actual: Asignacion, entrada: ParteEntrada | None) -> bool:
    """Una parte con referencia o sin comprobante se quita o cambia LoB, monto o cierre."""
    if entrada is None:
        return True
    try:
        centavos = leer_monto_captura(entrada.monto)
    except ValueError:
        return True
    return (
        entrada.lob_id != actual.lob_id
        or centavos != actual.monto_centavos
        or entrada.referencia_adicional_id != actual.referencia_adicional_id
        or bool(entrada.sin_comprobante) != bool(actual.sin_comprobante)
    )


def protegidas_tocadas(
    partes: list[ParteEntrada], lista_actual: list[Asignacion]
) -> list[Asignacion]:
    """Partes con referencia o sin comprobante que esta separación quita o modifica."""
    por_id = {p.id: p for p in partes if p.id is not None}
    return [
        a
        for a in lista_actual
        if referencia_service.tiene_referencia(a) and _tocada(a, por_id.get(a.id))
    ]


def _proteger(
    db: Session,
    usuario: Usuario,
    partes: list[ParteEntrada],
    lista_actual: list[Asignacion],
    actuales: dict[int, Asignacion],
    puede_referencia: bool,
    password: str,
    texto_motivo: str | None,
    cliente: Cliente | None,
) -> str | None:
    """R1 y R4 (C8). Devuelve el motivo cuando la separación toca campos protegidos.

    Ajuste del 2026-12-21: las partes con referencia o sin comprobante que se dejan igual (misma
    LoB, monto y cierre) no bloquean; el analista puede seguir separando las partes abiertas.
    Quitar o modificar una parte con referencia es solo del administrador, con contraseña,
    motivo y esos cierres abiertos. Asignar una referencia nueva pide la contraseña. Cada parte
    con referencia debe tener una LoB con el código de ese cierre.
    """
    tocadas = protegidas_tocadas(partes, lista_actual)
    cambia = any(
        (p.referencia_adicional_id, bool(p.sin_comprobante)) != _previo(actuales, p) for p in partes
    )
    if not puede_referencia:
        if tocadas:
            raise referencia_service.ErrorPermisoCampo(referencia_service.MSG_SEPARAR_SOLO_ADMIN)
        if cambia:
            raise referencia_service.ErrorPermisoCampo(referencia_service.MSG_SOLO_ADMIN)
        return None
    if not tocadas and not cambia:
        return None
    referencia_service.reautenticar(db, usuario, password, cliente)
    errores: list[str] = []
    razon: str | None = None
    if tocadas or (texto_motivo or "").strip():
        try:
            razon = motivo(texto_motivo)
        except ErrorEdicion as error:
            errores.extend(error.errores)
    try:
        referencia_service.exigir_cierres_abiertos(db, tocadas)
    except ErrorEdicion as error:
        errores.extend(error.errores)
    for numero, p in enumerate(partes, start=1):
        if p.referencia_adicional_id is None or p.sin_comprobante:
            continue  # sin referencia, o con ambos campos (lo reporta S8)
        if p.referencia_adicional_id != _previo(actuales, p)[0]:
            problemas = referencia_service.validar_destino(db, p.referencia_adicional_id, p.lob_id)
        else:
            problema = referencia_service.validar_codigo(db, p.referencia_adicional_id, p.lob_id)
            problemas = [problema] if problema else []
        errores.extend(f"{texto} (parte {numero})" for texto in problemas)
    if errores:
        raise ErrorEdicion(list(dict.fromkeys(errores)))
    return razon


def guardar_separacion(
    db: Session,
    movimiento_id: int,
    partes: list[ParteEntrada],
    usuario: Usuario,
    *,
    mover_comentarios_a_asignacion_id: int | None = None,
    cliente: Cliente | None = None,
    puede_referencia: bool = False,
    password: str = "",
    texto_motivo: str | None = None,
    puede_aprobar_prima: bool = True,
) -> list[Asignacion]:
    """Guarda la separación de forma atómica (no hace commit). Devuelve las partes en orden.

    puede_referencia indica si el usuario tiene referencia_adicional.editar (R1 y R4).
    Sin puede_aprobar_prima, los cambios de Prima que requieren aprobación quedan como
    solicitudes y la parte conserva su valor (una parte nueva queda vacía).
    """
    movimiento = db.get(Movimiento, movimiento_id)
    if movimiento is None:
        raise ErrorEdicion("El movimiento no existe")
    no_eliminado(movimiento)
    if movimiento.monto_confirmado:
        raise ErrorEdicion(MSG_S9)
    lista_actual = _partes_actuales(db, movimiento_id)
    actuales = {a.id: a for a in lista_actual}
    razon = _proteger(
        db,
        usuario,
        partes,
        lista_actual,
        actuales,
        puede_referencia,
        password,
        texto_motivo,
        cliente,
    )
    validas = _validar(db, movimiento, partes, actuales)
    antes = foto_partes(db, lista_actual)

    # S10: las partes que se quitan no pueden llevarse comentarios.
    conservadas = {v.entrada.id for v in validas if v.entrada.id is not None}
    quitadas = [a for a in lista_actual if a.id not in conservadas]
    movidos = 0
    for quitada in quitadas:
        con_comentarios = db.scalar(
            select(func.count())
            .select_from(Comentario)
            .where(Comentario.asignacion_id == quitada.id)
        )
        if not con_comentarios:
            continue
        if mover_comentarios_a_asignacion_id not in conservadas:
            raise ErrorEdicion(f"{MSG_S10} (parte {quitada.orden})")
        db.execute(
            update(Comentario)
            .where(Comentario.asignacion_id == quitada.id)
            .values(asignacion_id=mover_comentarios_a_asignacion_id)
        )
        movidos += con_comentarios
    prima_service.cancelar_de(
        db, [q.id for q in quitadas], usuario, "La parte se quitó al separar", cliente
    )
    for quitada in quitadas:
        db.delete(quitada)
    db.flush()

    # S11: orden 1 a n. Primero órdenes negativos para no chocar con la restricción única.
    for i, asignacion in enumerate(a for a in lista_actual if a.id in conservadas):
        asignacion.orden = -(i + 1)
    db.flush()
    resultado: list[Asignacion] = []
    pedidas: list[tuple[Asignacion, str | None]] = []
    for orden, v in enumerate(validas, start=1):
        e = v.entrada
        asignacion = actuales[e.id] if e.id is not None else Asignacion(movimiento_id=movimiento.id)
        asignacion.orden = orden
        if e.id is None or asignacion.lob_id != e.lob_id:
            asignacion.lob_id = e.lob_id
            referencia_service.marcar_lob_asignada(asignacion, usuario)
        anterior = asignacion.es_prima if e.id is not None else None
        if not puede_aprobar_prima and prima_service.requiere_aprobacion(anterior, e.es_prima):
            asignacion.es_prima = anterior
            pedidas.append((asignacion, e.es_prima))
        else:
            if e.id is not None and anterior != e.es_prima:
                prima_service.cancelar_de(
                    db, [e.id], usuario, "Prima se cambió directamente", cliente
                )
            asignacion.es_prima = e.es_prima
        if asignacion.referencia_adicional_id != e.referencia_adicional_id:
            referencia_service.marcar_ref_asignada(asignacion, usuario)
        asignacion.referencia_adicional_id = e.referencia_adicional_id
        asignacion.sin_comprobante = e.sin_comprobante
        asignacion.policy_number = v.policy_number
        asignacion.insured = v.insured
        asignacion.monto_centavos = v.centavos
        asignacion.actualizado_por_id = usuario.id
        if e.id is None:
            db.add(asignacion)
        resultado.append(asignacion)
    movimiento.actualizado_por_id = usuario.id
    db.flush()
    for asignacion, nuevo in pedidas:
        prima_service.solicitar(db, asignacion, nuevo, usuario, cliente)

    detalle = f"{len(antes)} a {len(resultado)} partes"
    if movidos:
        detalle += (
            f"; {movidos} comentarios movidos a la asignación {mover_comentarios_a_asignacion_id}"
        )
    if razon:
        detalle += f". Motivo: {razon}"
    auditoria_service.registrar(
        db,
        "ASIG_SEPARAR",
        usuario=usuario,
        entidad="movimiento",
        entidad_id=movimiento.id,
        movimiento_id=movimiento.id,
        antes={"partes": antes},
        despues={"partes": foto_partes(db, resultado)},
        detalle=detalle,
        ip=cliente.ip if cliente else None,
        user_agent=cliente.user_agent if cliente else None,
    )
    return resultado
