"""Cierre de bancos (Cambio 1, secciones 6 y 8): crear un cierre, asignar montos en lote,
agregar a un cierre abierto, quitar, cerrar y reabrir.

Cada cierre es un valor de cat_referencia_adicional con origen cierre. Las operaciones que
escriben toman el bloqueo «cierre:<código>», vuelven a validar dentro de la transacción y hacen
commit (como la confirmación de cargas). La contraseña se verifica antes de escribir (R6).
Todo se hace con consultas parametrizadas y con UPDATE por listas de id en lotes de 500, sin
UPDATE con subconsulta sobre la misma tabla (P38).
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Select, and_, case, func, or_, select, update
from sqlalchemy.orm import Session, aliased

from app import reloj
from app.config import obtener_configuracion
from app.models.auditoria import Auditoria
from app.models.catalogos import CatLob, CatReferenciaAdicional
from app.models.movimientos import Asignacion, Movimiento
from app.models.usuarios import Usuario
from app.services import auditoria_service, bloqueos, referencia_service, referencias
from app.services.auth_service import Cliente
from app.services.normalizacion import formatear_monto, texto_decimal
from app.services.validacion import ErrorEdicion, motivo, texto_opcional

A = Asignacion
M = Movimiento
R = CatReferenciaAdicional

TAMANO_LOTE = 500
MAX_ERRORES_MOSTRADOS = 20
DURACION_BLOQUEO = timedelta(minutes=5)
MSG_SIN_CODIGO = "Define el código de cierre de esta línea en Catálogos"
MSG_OCUPADO = (
    "Hay otra operación de cierre en curso para la línea {codigo}. "
    "Espera unos segundos e inténtalo de nuevo."
)
MSG_CAMBIO_SELECCION = (
    "La selección cambió desde que la revisaste ({antes} registros por {suma_antes}; ahora "
    "{ahora} por {suma_ahora}). Actualiza la pantalla y vuelve a revisar."
)
MSG_NO_CONSECUTIVO = (
    "El número B{numero} no es el consecutivo propuesto (B{propuesto}). "
    "Marca «Confirmo que el número no es el consecutivo» para usarlo."
)
MSG_CERRADO = "El cierre {valor} está cerrado: primero hay que reabrirlo."


# --- Datos de entrada y resultados ------------------------------------------------------


@dataclass
class FiltroCandidatos:
    """Filtros del paso 2 del asistente (candidatos de una línea)."""

    codigo: str
    periodo: str
    incluir_todos: bool = False
    desde: date | None = None
    hasta: date | None = None
    account: int | None = None
    texto: str | None = None
    monto_min: int | None = None
    monto_max: int | None = None
    sin_advertencias: bool = False


@dataclass
class Seleccion:
    """Qué montos se asignan.

    modo «todo»: todo lo filtrado menos los id de la lista (excluidos).
    modo «ids»: solo los id de la lista.
    """

    modo: str = "todo"
    ids: list[int] = field(default_factory=list)


@dataclass
class DatosCierre:
    """Paso 1 del asistente."""

    periodo: str
    codigo: str
    numero_b: int | None = None
    confirmo_no_consecutivo: bool = False
    extraordinario: bool = False
    sufijo: str | None = None
    nota: str | None = None


@dataclass(frozen=True)
class Totales:
    """Cantidad y sumas algebraicas (en centavos)."""

    cantidad: int = 0
    neta: int = 0
    positivos: int = 0
    negativos: int = 0

    def __add__(self, otro: "Totales") -> "Totales":
        return Totales(
            self.cantidad + otro.cantidad,
            self.neta + otro.neta,
            self.positivos + otro.positivos,
            self.negativos + otro.negativos,
        )


@dataclass(frozen=True)
class Esperado:
    """Cantidad y suma que la persona vio al confirmar (V10)."""

    cantidad: int
    neta: int


@dataclass
class Resultado:
    """Resultado de una operación en lote."""

    cierre: CatReferenciaAdicional
    totales: Totales
    aviso: str | None = None


# --- Periodo y líneas ---------------------------------------------------------------------


def _zona() -> ZoneInfo:
    return ZoneInfo(obtener_configuracion().APP_TIMEZONE)


def periodo_actual() -> str:
    """Mes actual en APP_TIMEZONE, AAAA-MM."""
    hoy = reloj.hoy()
    return f"{hoy.year:04d}-{hoy.month:02d}"


def validar_periodo(periodo: str | None) -> str:
    """V2: AAAA-MM válido y no posterior al mes actual."""
    try:
        anio, mes = referencias.validar_periodo(periodo)
    except referencias.ErrorReferencia as error:
        raise ErrorEdicion(str(error)) from error
    texto = f"{anio:04d}-{mes:02d}"
    if texto > periodo_actual():
        raise ErrorEdicion("El periodo no puede ser posterior al mes actual.")
    return texto


def limites_periodo(periodo: str) -> tuple[datetime, datetime]:
    """Inicio y fin (exclusivo) del mes en APP_TIMEZONE, convertidos a UTC en Python."""
    anio, mes = referencias.validar_periodo(periodo)
    zona = _zona()
    inicio = datetime(anio, mes, 1, tzinfo=zona)
    siguiente = datetime(anio + (mes == 12), mes % 12 + 1, 1, tzinfo=zona)
    return inicio.astimezone(UTC), siguiente.astimezone(UTC)


def texto_periodo(periodo: str | None) -> str:
    """2026-12 a 12-26 (como en la referencia)."""
    if not periodo:
        return ""
    return f"{periodo[5:7]}-{periodo[2:4]}"


def codigos(db: Session) -> list[str]:
    """Códigos de cierre definidos en cat_lob, en orden alfabético."""
    consulta = select(CatLob.codigo_cierre).where(CatLob.codigo_cierre.is_not(None)).distinct()
    return sorted(c for c in db.scalars(consulta) if c)


def lob_ids_de(db: Session, codigo: str) -> list[int]:
    """LoB que comparten un código de cierre."""
    return list(db.scalars(select(CatLob.id).where(CatLob.codigo_cierre == codigo)))


def exigir_codigo(db: Session, codigo: str | None) -> str:
    """V3: la línea elegida debe tener código de cierre."""
    if not codigo or codigo not in codigos(db):
        raise ErrorEdicion(MSG_SIN_CODIGO)
    return codigo


def proponer_numero(db: Session, codigo: str) -> int:
    """Consecutivo B por código, a lo largo de todos los meses (históricos incluidos)."""
    maximo = db.scalar(select(func.max(R.numero_b)).where(R.lob_codigo == codigo))
    return (maximo or 0) + 1


def sufijo_de(datos: DatosCierre) -> str | None:
    """Sufijo extraordinario normalizado; vacío con la casilla marcada usa el predeterminado."""
    if not datos.extraordinario:
        return None
    try:
        sufijo = referencias.normalizar_sufijo(datos.sufijo)
    except referencias.ErrorReferencia as error:
        raise ErrorEdicion(str(error)) from error
    return sufijo or obtener_configuracion().SUFIJO_EXTRAORDINARIO


def referencia_propuesta(db: Session, datos: DatosCierre) -> tuple[str | None, int | None, str]:
    """Referencia que se generaría (V5): (valor o None, número propuesto, mensaje)."""
    if not datos.codigo or datos.codigo not in codigos(db):
        return None, None, MSG_SIN_CODIGO
    propuesto = proponer_numero(db, datos.codigo)
    numero = datos.numero_b or propuesto
    try:
        valor = referencias.formar(datos.codigo, numero, datos.periodo, sufijo_de(datos))
    except (referencias.ErrorReferencia, ErrorEdicion) as error:
        return None, propuesto, str(error)
    return valor, propuesto, ""


# --- Candidatos ---------------------------------------------------------------------------


def _condiciones_candidato(lob_ids: Sequence[int]) -> list[Any]:
    """Montos que se pueden asignar: no eliminados, con LoB de la línea, sin referencia."""
    return [
        M.eliminado.is_(False),
        A.lob_id.in_(list(lob_ids) or [-1]),
        A.referencia_adicional_id.is_(None),
        A.sin_comprobante.is_(False),
    ]


def _escapar_like(texto: str) -> str:
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _condiciones_filtro(db: Session, f: FiltroCandidatos) -> list[Any]:
    c = _condiciones_candidato(lob_ids_de(db, f.codigo))
    if not f.incluir_todos:
        inicio, fin = limites_periodo(f.periodo)
        c += [A.lob_asignado_en >= inicio, A.lob_asignado_en < fin]
    if f.desde:
        c.append(M.post_date >= f.desde)
    if f.hasta:
        c.append(M.post_date <= f.hasta)
    if f.account is not None:
        c.append(M.account == f.account)
    if f.texto:
        patron = f"%{_escapar_like(f.texto.lower())}%"
        columnas = (M.reference, A.insured, A.policy_number, M.account_number)
        c.append(or_(*(func.lower(col).like(patron, escape="\\") for col in columnas)))
    if f.monto_min is not None:
        c.append(A.monto_centavos >= f.monto_min)
    if f.monto_max is not None:
        c.append(A.monto_centavos <= f.monto_max)
    if f.sin_advertencias:
        c += [
            M.por_confirmar.is_(False),
            M.monto_confirmado.is_(True),
            M.requiere_revision.is_(False),
        ]
    return c


def _consulta_filtrada(db: Session, f: FiltroCandidatos, *columnas: Any) -> Select[Any]:
    return (
        select(*columnas)
        .select_from(A)
        .join(M, M.id == A.movimiento_id)
        .where(and_(*_condiciones_filtro(db, f)))
    )


def _columnas_totales() -> list[Any]:
    return [
        func.count(A.id),
        func.coalesce(func.sum(A.monto_centavos), 0),
        func.coalesce(func.sum(case((A.monto_centavos > 0, A.monto_centavos), else_=0)), 0),
        func.coalesce(func.sum(case((A.monto_centavos < 0, A.monto_centavos), else_=0)), 0),
    ]


def _totales(fila: Any) -> Totales:
    return Totales(int(fila[0]), int(fila[1]), int(fila[2]), int(fila[3]))


def totales_candidatos(db: Session, f: FiltroCandidatos) -> Totales:
    """N, neta, positivos y negativos de todo lo filtrado."""
    return _totales(db.execute(_consulta_filtrada(db, f, *_columnas_totales())).one())


def conteos(db: Session, codigo: str, periodo: str) -> tuple[int, int]:
    """(identificados en el periodo, otros pendientes de la línea)."""
    base = _condiciones_candidato(lob_ids_de(db, codigo))
    inicio, fin = limites_periodo(periodo)
    en_periodo = and_(A.lob_asignado_en >= inicio, A.lob_asignado_en < fin)
    fila = db.execute(
        select(
            func.coalesce(func.sum(case((en_periodo, 1), else_=0)), 0),
            func.count(A.id),
        )
        .select_from(A)
        .join(M, M.id == A.movimiento_id)
        .where(and_(*base))
    ).one()
    return int(fila[0]), int(fila[1]) - int(fila[0])


@dataclass
class Candidato:
    """Una fila del paso 2."""

    asignacion: Asignacion
    movimiento: Movimiento
    lob: str | None
    identificado_por: str | None

    @property
    def advertencias(self) -> list[str]:
        """Avisos visibles; no bloquean (sección 7.2)."""
        m = self.movimiento
        avisos = []
        if m.por_confirmar:
            avisos.append("Por confirmar")
        if not m.monto_confirmado:
            avisos.append("Monto sin confirmar")
        if m.requiere_revision:
            avisos.append("Requiere revisión")
        return avisos


def candidatos(
    db: Session, f: FiltroCandidatos, pagina: int = 1, por_pagina: int = 100
) -> list[Candidato]:
    """Una página de candidatos, del Post Date más antiguo al más reciente."""
    lob = aliased(CatLob)
    quien = aliased(Usuario)
    consulta = (
        _consulta_filtrada(db, f, A, M, lob.valor, quien.username)
        .outerjoin(lob, lob.id == A.lob_id)
        .outerjoin(quien, quien.id == A.lob_asignado_por_id)
        .order_by(M.post_date.asc(), M.id.asc(), A.orden.asc())
        .offset((max(pagina, 1) - 1) * por_pagina)
        .limit(por_pagina)
    )
    return [Candidato(a, m, nombre, usuario) for a, m, nombre, usuario in db.execute(consulta)]


def ids_filtrados(db: Session, f: FiltroCandidatos) -> list[int]:
    """Todos los id de lo filtrado (para «Seleccionar todo lo filtrado»)."""
    return list(db.scalars(_consulta_filtrada(db, f, A.id).order_by(A.id)))


def ids_de_seleccion(db: Session, f: FiltroCandidatos, seleccion: Seleccion) -> list[int]:
    """Recalcula la selección en el servidor: filtro menos excluidos, o la lista de id."""
    lista = list(dict.fromkeys(seleccion.ids))
    if seleccion.modo == "todo":
        excluidos = set(lista)
        return [i for i in ids_filtrados(db, f) if i not in excluidos]
    return lista


def _lotes(ids: Sequence[int]) -> Iterable[list[int]]:
    for inicio in range(0, len(ids), TAMANO_LOTE):
        yield list(ids[inicio : inicio + TAMANO_LOTE])


def totales_de_ids(db: Session, ids: Sequence[int]) -> Totales:
    """Totales de una lista de asignaciones (por lotes de 500)."""
    total = Totales()
    for lote in _lotes(ids):
        fila = db.execute(select(*_columnas_totales()).where(A.id.in_(lote))).one()
        total = total + _totales(fila)
    return total


def desglose_por_account(db: Session, ids: Sequence[int]) -> list[tuple[int | None, int, int]]:
    """(Account, cantidad, suma) de la selección, para el paso 3."""
    acumulado: dict[int | None, list[int]] = defaultdict(lambda: [0, 0])
    for lote in _lotes(ids):
        consulta = (
            select(M.account, func.count(A.id), func.coalesce(func.sum(A.monto_centavos), 0))
            .select_from(A)
            .join(M, M.id == A.movimiento_id)
            .where(A.id.in_(lote))
            .group_by(M.account)
        )
        for account, cantidad, suma in db.execute(consulta):
            acumulado[account][0] += int(cantidad)
            acumulado[account][1] += int(suma)
    return sorted(
        ((k, v[0], v[1]) for k, v in acumulado.items()), key=lambda x: (x[0] is None, x[0] or 0)
    )


# --- Validaciones del lote ----------------------------------------------------------------


def _validar_lote(db: Session, ids: Sequence[int], codigo: str) -> None:
    """V6: todo el lote cumple o se rechaza completo (con las primeras 20 fallas)."""
    if not ids:
        raise ErrorEdicion("Selecciona al menos un registro.")
    maximo = obtener_configuracion().CIERRE_MAX_LOTE
    if len(ids) > maximo:
        raise ErrorEdicion(
            f"Un lote admite como máximo {maximo} registros; seleccionaste {len(ids)}."
        )
    encontrados: dict[int, tuple[Any, ...]] = {}
    for lote in _lotes(ids):
        consulta = (
            select(
                A.id,
                M.id,
                M.eliminado,
                A.referencia_adicional_id,
                A.sin_comprobante,
                CatLob.codigo_cierre,
            )
            .select_from(A)
            .join(M, M.id == A.movimiento_id)
            .outerjoin(CatLob, CatLob.id == A.lob_id)
            .where(A.id.in_(lote))
        )
        for fila in db.execute(consulta):
            encontrados[fila[0]] = tuple(fila)
    errores: list[str] = []
    for asignacion_id in ids:
        fila = encontrados.get(asignacion_id)
        if fila is None:
            problema = "no existe"
        elif fila[2]:
            problema = "el movimiento está eliminado"
        elif fila[3] is not None:
            problema = "ya tiene Additional Reference"
        elif fila[4]:
            problema = "está marcado sin comprobante"
        elif fila[5] != codigo:
            problema = f"su LoB no tiene el código de cierre {codigo}"
        else:
            continue
        movimiento = f" (movimiento {fila[1]})" if fila else ""
        errores.append(f"Registro {asignacion_id}{movimiento}: {problema}.")
    if errores:
        total = len(errores)
        mostrados = errores[:MAX_ERRORES_MOSTRADOS]
        encabezado = f"Se rechazó todo el lote: {total} registros no se pueden asignar."
        if total > MAX_ERRORES_MOSTRADOS:
            encabezado += f" Se muestran los primeros {MAX_ERRORES_MOSTRADOS}."
        raise ErrorEdicion([encabezado, *mostrados])


def _comparar(esperado: Esperado | None, totales: Totales) -> None:
    """V10: lo que se guarda es lo que la persona vio."""
    if esperado is None:
        return
    if (esperado.cantidad, esperado.neta) != (totales.cantidad, totales.neta):
        raise ErrorEdicion(
            MSG_CAMBIO_SELECCION.format(
                antes=esperado.cantidad,
                suma_antes=formatear_monto(esperado.neta),
                ahora=totales.cantidad,
                suma_ahora=formatear_monto(totales.neta),
            )
        )


def _cierre(db: Session, cierre_id: int) -> CatReferenciaAdicional:
    cierre = db.get(R, cierre_id)
    if cierre is None:
        raise ErrorEdicion("El cierre no existe.")
    return cierre


def _exigir_abierto(cierre: CatReferenciaAdicional) -> None:
    """V7: solo se agrega o se quita en cierres abiertos."""
    if cierre.estado != "abierto":
        raise ErrorEdicion(MSG_CERRADO.format(valor=cierre.valor))


# --- Escritura y auditoría ----------------------------------------------------------------


def _auditar(
    db: Session,
    accion: str,
    usuario: Usuario,
    cliente: Cliente | None,
    **datos: Any,
) -> None:
    auditoria_service.registrar(
        db,
        accion,
        usuario=usuario,
        ip=cliente.ip if cliente else None,
        user_agent=cliente.user_agent if cliente else None,
        **datos,
    )


def _por_movimiento(db: Session, ids: Sequence[int]) -> dict[int, list[int]]:
    grupos: dict[int, list[int]] = defaultdict(list)
    for lote in _lotes(ids):
        for asignacion_id, movimiento_id in db.execute(
            select(A.id, A.movimiento_id).where(A.id.in_(lote))
        ):
            grupos[movimiento_id].append(asignacion_id)
    return grupos


def _filas_por_movimiento(
    db: Session,
    accion: str,
    usuario: Usuario,
    cliente: Cliente | None,
    cierre: CatReferenciaAdicional,
    ids: Sequence[int],
    antes: str | None,
    despues: str | None,
    detalle: str | None,
) -> None:
    """Sección 8: una fila por movimiento afectado, visible en su Historial."""
    ahora = reloj.ahora()
    filas = [
        Auditoria(
            usuario_id=usuario.id,
            username=usuario.username,
            accion=accion,
            entidad="asignacion",
            entidad_id=sorted(asignaciones)[0],
            movimiento_id=movimiento_id,
            antes=auditoria_service.a_json(
                {"referencia_adicional": antes, "asignaciones": sorted(asignaciones)}
            ),
            despues=auditoria_service.a_json(
                {"referencia_adicional": despues, "cierre_id": cierre.id}
            ),
            detalle=detalle[:500] if detalle else None,
            ip=cliente.ip if cliente else None,
            user_agent=cliente.user_agent if cliente else None,
            ocurrido_en=ahora,
        )
        for movimiento_id, asignaciones in sorted(_por_movimiento(db, ids).items())
    ]
    db.add_all(filas)


def _poner_referencia(
    db: Session, ids: Sequence[int], ref_id: int | None, usuario: Usuario
) -> None:
    """UPDATE por lista de id, en lotes de 500."""
    ahora = reloj.ahora()
    for lote in _lotes(ids):
        db.execute(
            update(A)
            .where(A.id.in_(lote))
            .values(
                referencia_adicional_id=ref_id,
                ref_asignada_en=ahora,
                ref_asignada_por_id=usuario.id,
                actualizado_por_id=usuario.id,
            )
            .execution_options(synchronize_session=False)
        )


def _resumen(totales: Totales, extra: str | None) -> str:
    texto = f"{totales.cantidad} registros por {formatear_monto(totales.neta)}"
    return f"{texto}. {extra}" if extra else texto


class _Bloqueo:
    """Toma «cierre:<código>» y lo libera al salir (V9)."""

    def __init__(self, db: Session, codigo: str, usuario: Usuario) -> None:
        self.db, self.nombre, self.usuario_id = db, f"cierre:{codigo}"[:50], usuario.id
        self.codigo = codigo

    def __enter__(self) -> None:
        try:
            bloqueos.tomar(self.db, self.nombre, self.usuario_id, DURACION_BLOQUEO)
        except bloqueos.BloqueoOcupado as error:
            raise ErrorEdicion(MSG_OCUPADO.format(codigo=self.codigo)) from error

    def __exit__(self, *_: object) -> None:
        bloqueos.liberar(self.db, self.nombre, self.usuario_id)


def _confirmar_transaccion(db: Session) -> None:
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise


# --- Operaciones --------------------------------------------------------------------------


def preparar_referencia(
    db: Session, datos: DatosCierre, codigo: str, periodo: str, sufijo: str | None
) -> tuple[int, str]:
    """Número B y valor de un cierre nuevo (V4 y V5). Se llama con el bloqueo tomado."""
    propuesto = proponer_numero(db, codigo)
    numero = datos.numero_b if datos.numero_b is not None else propuesto
    if numero < 1:
        raise ErrorEdicion("El número B debe ser un entero positivo.")
    repetido = db.scalar(select(func.count()).where(R.lob_codigo == codigo, R.numero_b == numero))
    if repetido:
        raise ErrorEdicion(f"Ya existe un cierre {codigo} B{numero}.")
    if numero != propuesto and not datos.confirmo_no_consecutivo:
        raise ErrorEdicion(MSG_NO_CONSECUTIVO.format(numero=numero, propuesto=propuesto))
    try:
        valor = referencias.formar(codigo, numero, periodo, sufijo)
    except referencias.ErrorReferencia as error:
        raise ErrorEdicion(str(error)) from error
    if db.scalar(select(func.count()).where(R.valor == valor)):
        raise ErrorEdicion(f"La referencia {valor} ya existe.")
    return numero, valor


def crear_cierre(
    db: Session,
    usuario: Usuario,
    cliente: Cliente | None,
    datos: DatosCierre,
    codigo: str,
    periodo: str,
    numero: int,
    valor: str,
    sufijo: str | None,
    nota: str | None,
) -> CatReferenciaAdicional:
    """Da de alta el cierre abierto y audita CIERRE_CREAR (sin commit)."""
    cierre = R(
        valor=valor,
        periodo=periodo,
        lob_codigo=codigo,
        numero_b=numero,
        es_extraordinario=datos.extraordinario,
        sufijo_extraordinario=sufijo,
        estado="abierto",
        origen="cierre",
        nota=nota,
        creado_por_id=usuario.id,
    )
    db.add(cierre)
    db.flush()
    _auditar(
        db,
        "CIERRE_CREAR",
        usuario,
        cliente,
        entidad="cierre",
        entidad_id=cierre.id,
        despues={
            "referencia": valor,
            "periodo": periodo,
            "linea": codigo,
            "numero_b": numero,
            "sufijo": sufijo,
        },
        detalle=nota,
    )
    return cierre


def crear_y_asignar(
    db: Session,
    usuario: Usuario,
    datos: DatosCierre,
    filtro: FiltroCandidatos,
    seleccion: Seleccion,
    esperado: Esperado | None,
    password: str,
    cliente: Cliente | None = None,
) -> Resultado:
    """Crea el cierre y le asigna el lote (una contraseña por lote). Hace commit."""
    referencia_service.reautenticar(db, usuario, password, cliente)
    periodo = validar_periodo(datos.periodo)
    codigo = exigir_codigo(db, datos.codigo)
    if filtro.codigo != codigo or filtro.periodo != periodo:
        raise ErrorEdicion("La línea o el periodo de los candidatos no coinciden con el cierre.")
    nota = texto_opcional(datos.nota, 300, "La nota")
    sufijo = sufijo_de(datos)
    with _Bloqueo(db, codigo, usuario):
        try:
            numero, valor = preparar_referencia(db, datos, codigo, periodo, sufijo)
            ids = ids_de_seleccion(db, filtro, seleccion)
            _validar_lote(db, ids, codigo)
            totales = totales_de_ids(db, ids)
            _comparar(esperado, totales)
            cierre = crear_cierre(
                db, usuario, cliente, datos, codigo, periodo, numero, valor, sufijo, nota
            )
            _asignar(db, usuario, cliente, cierre, ids, totales, nota)
            _confirmar_transaccion(db)
        except Exception:
            db.rollback()
            raise
    return Resultado(cierre, totales)


def _asignar(
    db: Session,
    usuario: Usuario,
    cliente: Cliente | None,
    cierre: CatReferenciaAdicional,
    ids: Sequence[int],
    totales: Totales,
    nota: str | None,
) -> None:
    _poner_referencia(db, ids, cierre.id, usuario)
    _auditar(
        db,
        "CIERRE_ASIGNAR",
        usuario,
        cliente,
        entidad="cierre",
        entidad_id=cierre.id,
        despues={
            "referencia": cierre.valor,
            "cantidad": totales.cantidad,
            "suma": texto_decimal(totales.neta),
        },
        detalle=_resumen(totales, nota),
    )
    _filas_por_movimiento(
        db, "CIERRE_ASIGNAR", usuario, cliente, cierre, ids, None, cierre.valor, nota
    )


def agregar(
    db: Session,
    usuario: Usuario,
    cierre_id: int,
    filtro: FiltroCandidatos,
    seleccion: Seleccion,
    esperado: Esperado | None,
    password: str,
    nota: str | None = None,
    cliente: Cliente | None = None,
) -> Resultado:
    """Agrega montos a un cierre abierto (sin motivo, con contraseña). Hace commit."""
    referencia_service.reautenticar(db, usuario, password, cliente)
    cierre = _cierre(db, cierre_id)
    if cierre.origen != "cierre" or not cierre.lob_codigo:
        raise ErrorEdicion("Solo se agregan montos a cierres creados en Cierre de bancos.")
    if filtro.codigo != cierre.lob_codigo:
        raise ErrorEdicion("La línea de los candidatos no coincide con la del cierre.")
    texto_nota = texto_opcional(nota, 300, "La nota")
    with _Bloqueo(db, cierre.lob_codigo, usuario):
        try:
            db.refresh(cierre)
            _exigir_abierto(cierre)
            ids = ids_de_seleccion(db, filtro, seleccion)
            _validar_lote(db, ids, cierre.lob_codigo)
            totales = totales_de_ids(db, ids)
            _comparar(esperado, totales)
            _asignar(db, usuario, cliente, cierre, ids, totales, texto_nota)
            _confirmar_transaccion(db)
        except Exception:
            db.rollback()
            raise
    return Resultado(cierre, totales)


def quitar(
    db: Session,
    usuario: Usuario,
    cierre_id: int,
    asignacion_ids: Sequence[int],
    texto_motivo: str | None,
    password: str,
    cliente: Cliente | None = None,
) -> Resultado:
    """V12: devuelve montos de un cierre abierto a pendientes, con motivo. Hace commit."""
    referencia_service.reautenticar(db, usuario, password, cliente)
    cierre = _cierre(db, cierre_id)
    razon = motivo(texto_motivo)
    ids = list(dict.fromkeys(asignacion_ids))
    if not ids:
        raise ErrorEdicion("Selecciona al menos un registro para quitar.")
    with _Bloqueo(db, cierre.lob_codigo or f"id{cierre.id}", usuario):
        try:
            db.refresh(cierre)
            _exigir_abierto(cierre)
            propios = set()
            for lote in _lotes(ids):
                propios.update(
                    db.scalars(
                        select(A.id).where(A.id.in_(lote), A.referencia_adicional_id == cierre.id)
                    )
                )
            ajenos = [i for i in ids if i not in propios]
            if ajenos:
                lista = ", ".join(str(i) for i in ajenos[:MAX_ERRORES_MOSTRADOS])
                raise ErrorEdicion(
                    f"Estos registros no están en el cierre {cierre.valor}: {lista}."
                )
            totales = totales_de_ids(db, ids)
            _poner_referencia(db, ids, None, usuario)
            _auditar(
                db,
                "CIERRE_QUITAR",
                usuario,
                cliente,
                entidad="cierre",
                entidad_id=cierre.id,
                antes={
                    "referencia": cierre.valor,
                    "cantidad": totales.cantidad,
                    "suma": texto_decimal(totales.neta),
                },
                detalle=_resumen(totales, f"Motivo: {razon}"),
            )
            _filas_por_movimiento(
                db, "CIERRE_QUITAR", usuario, cliente, cierre, ids, cierre.valor, None, razon
            )
            _confirmar_transaccion(db)
        except Exception:
            db.rollback()
            raise
    return Resultado(cierre, totales)


def totales_cierre(db: Session, cierre_id: int) -> Totales:
    """Totales de un cierre (sin movimientos eliminados), calculados al consultar (C7)."""
    consulta = (
        select(*_columnas_totales())
        .select_from(A)
        .join(M, M.id == A.movimiento_id)
        .where(A.referencia_adicional_id == cierre_id, M.eliminado.is_(False))
    )
    return _totales(db.execute(consulta).one())


def pendientes_del_periodo(db: Session, codigo: str, periodo: str) -> int:
    """Montos identificados en el periodo para la línea que siguen sin referencia (V11)."""
    filtro = FiltroCandidatos(codigo=codigo, periodo=periodo)
    return totales_candidatos(db, filtro).cantidad


def cerrar(
    db: Session,
    usuario: Usuario,
    cierre_id: int,
    password: str,
    cliente: Cliente | None = None,
) -> Resultado:
    """Cierra el bordero (contraseña, sin motivo). V11: al menos un registro. Hace commit."""
    referencia_service.reautenticar(db, usuario, password, cliente)
    cierre = _cierre(db, cierre_id)
    with _Bloqueo(db, cierre.lob_codigo or f"id{cierre.id}", usuario):
        try:
            db.refresh(cierre)
            _exigir_abierto(cierre)
            totales = totales_cierre(db, cierre.id)
            if totales.cantidad == 0:
                raise ErrorEdicion("No se puede cerrar un cierre sin registros.")
            aviso = None
            if cierre.lob_codigo and cierre.periodo:
                pendientes = pendientes_del_periodo(db, cierre.lob_codigo, cierre.periodo)
                if pendientes:
                    aviso = (
                        f"Quedan {pendientes} montos identificados en "
                        f"{texto_periodo(cierre.periodo)} para la línea {cierre.lob_codigo} "
                        "sin referencia."
                    )
            cierre.estado = "cerrado"
            cierre.cerrado_en = reloj.ahora()
            cierre.cerrado_por_id = usuario.id
            db.flush()
            _auditar(
                db,
                "CIERRE_CERRAR",
                usuario,
                cliente,
                entidad="cierre",
                entidad_id=cierre.id,
                antes={"estado": "abierto"},
                despues={"estado": "cerrado"},
                detalle=_resumen(totales, aviso),
            )
            _confirmar_transaccion(db)
        except Exception:
            db.rollback()
            raise
    return Resultado(cierre, totales, aviso)


def reabrir(
    db: Session,
    usuario: Usuario,
    cierre_id: int,
    texto_motivo: str | None,
    password: str,
    cliente: Cliente | None = None,
) -> Resultado:
    """V13: reabre un cierre cerrado con motivo y contraseña. Hace commit."""
    referencia_service.reautenticar(db, usuario, password, cliente)
    cierre = _cierre(db, cierre_id)
    razon = motivo(texto_motivo)
    with _Bloqueo(db, cierre.lob_codigo or f"id{cierre.id}", usuario):
        try:
            db.refresh(cierre)
            if cierre.estado != "cerrado":
                raise ErrorEdicion("El cierre ya está abierto.")
            cierre.estado = "abierto"
            cierre.cerrado_en = None
            cierre.cerrado_por_id = None
            db.flush()
            totales = totales_cierre(db, cierre.id)
            _auditar(
                db,
                "CIERRE_REABRIR",
                usuario,
                cliente,
                entidad="cierre",
                entidad_id=cierre.id,
                antes={"estado": "cerrado"},
                despues={"estado": "abierto"},
                detalle=razon,
            )
            _confirmar_transaccion(db)
        except Exception:
            db.rollback()
            raise
    return Resultado(cierre, totales)


# --- Resumen (sección 7.1) ----------------------------------------------------------------


@dataclass
class FiltroResumen:
    """Filtros de la pantalla Cierre de bancos."""

    periodo: str | None = None
    codigo: str | None = None
    referencia: str | None = None
    estado: str | None = None
    extraordinario: bool | None = None


@dataclass
class FilaCierre:
    """Una fila de la tabla Por Additional Reference."""

    cierre: CatReferenciaAdicional
    totales: Totales
    creado_por: str | None


@dataclass
class FilaLinea:
    """Una fila de la tabla Por línea de negocio."""

    codigo: str
    cierres: int
    totales: Totales


@dataclass
class FilaPendiente:
    """Pendientes de cierre de una línea."""

    codigo: str
    totales: Totales
    en_periodo: int
    mas_antiguo: date | None

    @property
    def antiguedad(self) -> int | None:
        """Días desde el Post Date más antiguo."""
        return (reloj.hoy() - self.mas_antiguo).days if self.mas_antiguo else None


def _condiciones_resumen(f: FiltroResumen) -> list[Any]:
    c: list[Any] = []
    if f.periodo:
        c.append(R.periodo == f.periodo)
    if f.codigo:
        c.append(R.lob_codigo == f.codigo)
    if f.referencia:
        c.append(func.lower(R.valor).like(f"%{_escapar_like(f.referencia.lower())}%", escape="\\"))
    if f.estado in ("abierto", "cerrado"):
        c.append(R.estado == f.estado)
    if f.extraordinario is not None:
        c.append(R.es_extraordinario.is_(f.extraordinario))
    return c


def resumen(db: Session, f: FiltroResumen) -> list[FilaCierre]:
    """Cierres filtrados con sus totales (una agregación SQL por referencia)."""
    creador = aliased(Usuario)
    monto = A.monto_centavos
    agregado = (
        select(
            A.referencia_adicional_id.label("rid"),
            func.count(A.id).label("n"),
            func.sum(monto).label("neta"),
            func.sum(case((monto > 0, monto), else_=0)).label("pos"),
            func.sum(case((monto < 0, monto), else_=0)).label("neg"),
        )
        .join(M, M.id == A.movimiento_id)
        .where(M.eliminado.is_(False), A.referencia_adicional_id.is_not(None))
        .group_by(A.referencia_adicional_id)
        .subquery()
    )
    consulta = (
        select(
            R,
            creador.username,
            func.coalesce(agregado.c.n, 0),
            func.coalesce(agregado.c.neta, 0),
            func.coalesce(agregado.c.pos, 0),
            func.coalesce(agregado.c.neg, 0),
        )
        .outerjoin(agregado, agregado.c.rid == R.id)
        .outerjoin(creador, creador.id == R.creado_por_id)
        .where(*_condiciones_resumen(f))
        .order_by(R.periodo.desc(), R.lob_codigo.asc(), R.numero_b.asc(), R.valor.asc())
    )
    return [FilaCierre(fila[0], _totales(fila[2:]), fila[1]) for fila in db.execute(consulta).all()]


def por_linea(filas: Sequence[FilaCierre]) -> list[FilaLinea]:
    """Agrupa los cierres por código de cierre."""
    grupos: dict[str, FilaLinea] = {}
    for fila in filas:
        codigo = fila.cierre.lob_codigo or "(sin línea)"
        actual = grupos.setdefault(codigo, FilaLinea(codigo, 0, Totales()))
        actual.cierres += 1
        actual.totales = actual.totales + fila.totales
    return [grupos[c] for c in sorted(grupos)]


def total_general(filas: Sequence[FilaCierre]) -> Totales:
    """Suma de todos los cierres filtrados."""
    total = Totales()
    for fila in filas:
        total = total + fila.totales
    return total


def pendientes(db: Session, periodo: str, codigo: str | None = None) -> list[FilaPendiente]:
    """Por código: pendientes, suma, identificados en el periodo y Post Date más antiguo."""
    inicio, fin = limites_periodo(periodo)
    en_periodo = and_(A.lob_asignado_en >= inicio, A.lob_asignado_en < fin)
    consulta = (
        select(
            CatLob.codigo_cierre,
            *_columnas_totales(),
            func.coalesce(func.sum(case((en_periodo, 1), else_=0)), 0),
            func.min(M.post_date),
        )
        .select_from(A)
        .join(M, M.id == A.movimiento_id)
        .join(CatLob, CatLob.id == A.lob_id)
        .where(
            M.eliminado.is_(False),
            A.referencia_adicional_id.is_(None),
            A.sin_comprobante.is_(False),
            CatLob.codigo_cierre.is_not(None),
        )
        .group_by(CatLob.codigo_cierre)
        .order_by(CatLob.codigo_cierre)
    )
    if codigo:
        consulta = consulta.where(CatLob.codigo_cierre == codigo)
    return [
        FilaPendiente(fila[0], _totales(fila[1:5]), int(fila[5]), fila[6])
        for fila in db.execute(consulta).all()
    ]


def cierres_abiertos(
    db: Session, codigo: str, periodo: str | None = None
) -> list[CatReferenciaAdicional]:
    """Cierres abiertos de una línea (para «Agregar a un cierre abierto»)."""
    consulta = select(R).where(R.origen == "cierre", R.estado == "abierto", R.lob_codigo == codigo)
    if periodo:
        consulta = consulta.where(R.periodo == periodo)
    return list(db.scalars(consulta.order_by(R.numero_b)))


def registros_del_cierre(
    db: Session, cierre_id: int, pagina: int = 1, por_pagina: int = 100
) -> list[tuple[Asignacion, Movimiento, str | None, str | None]]:
    """Registros de un cierre: asignación, movimiento, LoB y quién asignó."""
    lob = aliased(CatLob)
    quien = aliased(Usuario)
    consulta = (
        select(A, M, lob.valor, quien.username)
        .select_from(A)
        .join(M, M.id == A.movimiento_id)
        .outerjoin(lob, lob.id == A.lob_id)
        .outerjoin(quien, quien.id == A.ref_asignada_por_id)
        .where(A.referencia_adicional_id == cierre_id, M.eliminado.is_(False))
        .order_by(M.post_date.asc(), M.id.asc(), A.orden.asc())
        .offset((max(pagina, 1) - 1) * por_pagina)
        .limit(por_pagina)
    )
    return [(a, m, lb, q) for a, m, lb, q in db.execute(consulta).all()]


def montos_de_ids(db: Session, ids: Sequence[int]) -> dict[int, int]:
    """Monto de cada asignación de la lista (para el contador del asistente)."""
    montos: dict[int, int] = {}
    for lote in _lotes(ids):
        for asignacion_id, monto in db.execute(
            select(A.id, A.monto_centavos).where(A.id.in_(lote))
        ):
            montos[asignacion_id] = int(monto)
    return montos
