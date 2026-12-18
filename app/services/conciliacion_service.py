"""Conciliar una lista de montos contra los registros (ajuste del Cambio 1, 2026-12-18).

Al administrador de bancos le mandan una lista de Post Date y Amount de distintos meses y años
y debe asignarles a todos la misma Additional Reference (un cierre de una línea, p. ej.
«CPE B89 12-26»). Aquí se busca cada renglón en todos los registros (todas las líneas, todos
los años), se clasifica y la persona decide renglón por renglón:

- asignar el registro encontrado (si ya es de la línea del cierre);
- pasarlo a la línea del cierre y asignarlo (si está en otra línea o sin LoB);
- no incluirlo.

La referencia es siempre una sola, la del cierre; nunca se reparte por línea. La escritura usa
las mismas reglas del cierre (bloqueo, V6, V10, contraseña, auditoría por movimiento).
"""

import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.catalogos import CatLob, CatReferenciaAdicional
from app.models.movimientos import Asignacion, Movimiento
from app.models.usuarios import Usuario
from app.services import cierres_service, referencia_service, registro_service
from app.services.auth_service import Cliente
from app.services.cierres_service import DatosCierre, Esperado, Resultado, Totales
from app.services.normalizacion import formatear_monto, leer_monto_captura
from app.services.validacion import ErrorEdicion, texto_opcional

A = Asignacion
M = Movimiento
R = CatReferenciaAdicional

MAX_RENGLONES = 2000
TAMANO_LOTE = 500
NO_INCLUIR = "x"
_SEPARADOR = re.compile(r"\t|\||;")
_PATRON_ID = re.compile(r"^(\d{1,12})(?:\.(\d{1,3}))?$")
_FORMATOS_FECHA = ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y")

ESTADOS = {
    "listo": "Encontrado",
    "otra_linea": "Encontrado en otra línea o sin LoB",
    "varias": "Varias coincidencias",
    "con_referencia": "Ya tiene Additional Reference",
    "repetido": "Repetido en la lista",
    "no_existe": "No existe",
    "invalido": "Renglón inválido",
}
MSG_VACIA = "Pega la lista: una fila por monto con Post Date y Amount (el ID es opcional)."
MSG_ENCABEZADO = "El encabezado de la lista debe tener las columnas Post Date y Amount."
MSG_CAMBIO = (
    "Renglón {numero}: la búsqueda cambió desde que la revisaste. Vuelve a dar clic en Buscar."
)


# --- Lectura de la lista --------------------------------------------------------------------


@dataclass
class Renglon:
    """Una fila de la lista pegada (numerada desde 1, sin contar el encabezado)."""

    numero: int
    texto: str
    post_date: date | None = None
    monto: int | None = None
    movimiento_id: int | None = None
    orden: int | None = None
    error: str | None = None


def _celdas(linea: str) -> list[str]:
    return [c.strip() for c in _SEPARADOR.split(linea)]


def _leer_fecha(texto: str) -> date | None:
    texto = texto.split(" ")[0].strip()
    for formato in _FORMATOS_FECHA:
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    return None


def _leer_monto(texto: str) -> int | None:
    limpio = texto.replace("$", "").replace(" ", "").strip()
    negativo = limpio.startswith("(") and limpio.endswith(")")
    if negativo:
        limpio = limpio[1:-1]
    try:
        centavos = leer_monto_captura(limpio)
    except ValueError:
        return None
    return -centavos if negativo else centavos


def _es_encabezado(celdas: Sequence[str]) -> bool:
    return all(_leer_fecha(c) is None for c in celdas) and any(
        re.search(r"[A-Za-z]", c) for c in celdas
    )


def _mapear_encabezado(celdas: Sequence[str]) -> dict[str, int]:
    columnas: dict[str, int] = {}
    for indice, celda in enumerate(celdas):
        nombre = celda.lower()
        if "post" in nombre or "fecha" in nombre or "date" in nombre:
            columnas.setdefault("fecha", indice)
        elif "amount" in nombre or "monto" in nombre or "importe" in nombre:
            columnas.setdefault("monto", indice)
        elif nombre.startswith("id"):
            columnas.setdefault("id", indice)
    if "fecha" not in columnas or "monto" not in columnas:
        raise ErrorEdicion(MSG_ENCABEZADO)
    return columnas


def _celda(celdas: Sequence[str], columnas: dict[str, int], clave: str) -> str:
    indice = columnas.get(clave)
    return celdas[indice] if indice is not None and indice < len(celdas) else ""


def _renglon(numero: int, linea: str, columnas: dict[str, int]) -> Renglon:
    celdas = _celdas(linea)
    r = Renglon(numero, linea.strip()[:200])
    texto_id = _celda(celdas, columnas, "id")
    texto_fecha = _celda(celdas, columnas, "fecha")
    texto_monto = _celda(celdas, columnas, "monto")
    errores = []
    if texto_id:
        coincidencia = _PATRON_ID.match(texto_id)
        if coincidencia is None:
            errores.append("ID inválido")
        else:
            r.movimiento_id = int(coincidencia.group(1))
            r.orden = int(coincidencia.group(2)) if coincidencia.group(2) else None
    if texto_fecha:
        r.post_date = _leer_fecha(texto_fecha)
        if r.post_date is None:
            errores.append("Post Date inválida (usa dd/mm/aaaa)")
    if texto_monto:
        r.monto = _leer_monto(texto_monto)
        if r.monto is None:
            errores.append("Amount inválido")
    if not errores and r.movimiento_id is None and (r.post_date is None or r.monto is None):
        errores.append("faltan Post Date o Amount")
    r.error = "; ".join(errores) or None
    return r


def leer_lista(texto: str | None) -> list[Renglon]:
    """Lista pegada desde Excel (columnas separadas por tabulador, «|» o «;»).

    Sin encabezado, el orden es Post Date, Amount y, opcional, ID. Con encabezado, las
    columnas se reconocen por nombre (Post Date/Fecha, Amount/Monto, ID).
    """
    lineas = [linea for linea in (texto or "").splitlines() if linea.strip()]
    if not lineas:
        raise ErrorEdicion(MSG_VACIA)
    columnas = {"fecha": 0, "monto": 1, "id": 2}
    primera = _celdas(lineas[0])
    if _es_encabezado(primera):
        columnas = _mapear_encabezado(primera)
        lineas = lineas[1:]
    if not lineas:
        raise ErrorEdicion(MSG_VACIA)
    if len(lineas) > MAX_RENGLONES:
        raise ErrorEdicion(
            f"La lista admite como máximo {MAX_RENGLONES} renglones; pegaste {len(lineas)}."
        )
    return [_renglon(n, linea, columnas) for n, linea in enumerate(lineas, start=1)]


# --- Búsqueda -------------------------------------------------------------------------------


@dataclass
class Opcion:
    """Un registro que coincide con un renglón."""

    asignacion_id: int
    movimiento_id: int
    orden: int
    partes: int
    post_date: date
    monto: int
    account: int | None
    reference: str | None
    insured: str | None
    lob_id: int | None
    lob: str | None
    codigo_cierre: str | None
    referencia: str | None
    sin_comprobante: bool

    @property
    def disponible(self) -> bool:
        return self.referencia is None and not self.sin_comprobante

    @property
    def id_visible(self) -> str:
        """El ID como se ve en Registros (movimiento.parte si está separado)."""
        return f"{self.movimiento_id}.{self.orden}" if self.partes > 1 else str(self.movimiento_id)

    @property
    def descripcion(self) -> str:
        lob = self.lob or "sin LoB"
        return f"ID {self.id_visible} · {self.post_date:%d/%m/%Y} · {lob}"


@dataclass
class Fila:
    """Resultado de un renglón."""

    renglon: Renglon
    estado: str
    opciones: list[Opcion] = field(default_factory=list)
    ocupadas: list[Opcion] = field(default_factory=list)
    decisiones: list[tuple[str, str]] = field(default_factory=list)
    predeterminada: str = NO_INCLUIR

    @property
    def texto_estado(self) -> str:
        return ESTADOS[self.estado]

    @property
    def detalle(self) -> str:
        if self.estado == "invalido":
            return self.renglon.error or ""
        if self.estado == "con_referencia":
            return "; ".join(
                f"ID {o.id_visible}: " + (o.referencia or "marcado sin comprobante")
                for o in self.ocupadas
            )
        if self.estado == "repetido":
            return "El mismo registro ya está en un renglón anterior."
        if self.estado == "no_existe" and self.renglon.movimiento_id is not None:
            return "No hay un registro con ese ID, Post Date y Amount."
        return ""

    def monto_de(self, decision: str) -> int:
        for opcion in self.opciones:
            if decision.split(":")[1:2] == [str(opcion.asignacion_id)]:
                return opcion.monto
        return 0


def lobs_de(db: Session, codigo: str) -> list[tuple[int, str]]:
    """LoB que comparten el código de cierre (destino de «Pasar a la línea»)."""
    consulta = (
        select(CatLob.id, CatLob.valor).where(CatLob.codigo_cierre == codigo).order_by(CatLob.valor)
    )
    return [(i, v) for i, v in db.execute(consulta)]


def _lotes(valores: Sequence[object]) -> Iterable[list[object]]:
    for inicio in range(0, len(valores), TAMANO_LOTE):
        yield list(valores[inicio : inicio + TAMANO_LOTE])


def _consultar(db: Session, condicion: object) -> list[Opcion]:
    consulta = (
        select(
            A.id,
            M.id,
            A.orden,
            M.post_date,
            A.monto_centavos,
            M.account,
            M.reference,
            A.insured,
            A.lob_id,
            CatLob.valor,
            CatLob.codigo_cierre,
            R.valor,
            A.sin_comprobante,
        )
        .select_from(A)
        .join(M, M.id == A.movimiento_id)
        .outerjoin(CatLob, CatLob.id == A.lob_id)
        .outerjoin(R, R.id == A.referencia_adicional_id)
        .where(M.eliminado.is_(False), condicion)  # type: ignore[arg-type]
        .order_by(M.post_date, M.id, A.orden)
    )
    return [
        Opcion(f[0], f[1], f[2], 1, f[3], f[4], f[5], f[6], f[7], f[8], f[9], f[10], f[11], f[12])
        for f in db.execute(consulta)
    ]


def _con_partes(db: Session, opciones: list[Opcion]) -> list[Opcion]:
    movimientos = sorted({o.movimiento_id for o in opciones})
    partes: dict[int, int] = {}
    for lote in _lotes(movimientos):
        consulta = (
            select(A.movimiento_id, func.count(A.id))
            .where(A.movimiento_id.in_(lote))
            .group_by(A.movimiento_id)
        )
        partes.update({m: int(n) for m, n in db.execute(consulta)})
    for opcion in opciones:
        opcion.partes = partes.get(opcion.movimiento_id, 1)
    return opciones


def _coincidencias(db: Session, renglones: Sequence[Renglon]) -> dict[int, list[Opcion]]:
    """Registros no eliminados que coinciden con cada renglón (por número de renglón)."""
    validos = [r for r in renglones if r.error is None]
    por_par = [r for r in validos if r.movimiento_id is None]
    por_id = [r for r in validos if r.movimiento_id is not None]
    encontradas: list[Opcion] = []
    fechas = sorted({r.post_date for r in por_par if r.post_date})
    montos = sorted({r.monto for r in por_par if r.monto is not None})
    for lote_fechas in _lotes(fechas):
        for lote_montos in _lotes(montos):
            encontradas += _consultar(
                db, M.post_date.in_(lote_fechas) & A.monto_centavos.in_(lote_montos)
            )
    for lote in _lotes(sorted({r.movimiento_id for r in por_id if r.movimiento_id})):
        encontradas += _consultar(db, M.id.in_(lote))
    _con_partes(db, encontradas)
    por_clave: dict[tuple[date, int], list[Opcion]] = defaultdict(list)
    por_mov: dict[int, list[Opcion]] = defaultdict(list)
    vistas: set[int] = set()
    for o in encontradas:
        if o.asignacion_id in vistas:
            continue
        vistas.add(o.asignacion_id)
        por_clave[(o.post_date, o.monto)].append(o)
        por_mov[o.movimiento_id].append(o)
    resultado: dict[int, list[Opcion]] = {}
    for r in validos:
        if r.movimiento_id is None:
            resultado[r.numero] = list(por_clave.get((r.post_date, r.monto), []))  # type: ignore[arg-type]
            continue
        opciones = por_mov.get(r.movimiento_id, [])
        resultado[r.numero] = [
            o
            for o in opciones
            if (r.orden is None or o.orden == r.orden)
            and (r.post_date is None or o.post_date == r.post_date)
            and (r.monto is None or o.monto == r.monto)
        ]
    return resultado


def _decisiones(
    opciones: Sequence[Opcion], codigo: str, lobs: Sequence[tuple[int, str]]
) -> list[tuple[str, str]]:
    decisiones: list[tuple[str, str]] = []
    for o in opciones:
        if o.codigo_cierre == codigo:
            decisiones.append((f"a:{o.asignacion_id}", f"Asignar {o.descripcion}"))
            continue
        for lob_id, lob in lobs:
            decisiones.append(
                (
                    f"p:{o.asignacion_id}:{lob_id}",
                    f"Pasar {o.descripcion} a la LoB {lob} y asignar",
                )
            )
    decisiones.append((NO_INCLUIR, "No incluir"))
    return decisiones


def buscar(db: Session, renglones: Sequence[Renglon], codigo: str) -> list[Fila]:
    """Clasifica cada renglón y arma las decisiones posibles para la línea del cierre."""
    lobs = lobs_de(db, codigo)
    coincidencias = _coincidencias(db, renglones)
    tomadas: set[int] = set()
    filas: list[Fila] = []
    for r in renglones:
        if r.error is not None:
            filas.append(Fila(r, "invalido"))
            continue
        todas = coincidencias.get(r.numero, [])
        disponibles = [o for o in todas if o.disponible]
        ocupadas = [o for o in todas if not o.disponible]
        if not todas:
            filas.append(Fila(r, "no_existe"))
            continue
        if not disponibles:
            filas.append(Fila(r, "con_referencia", ocupadas=ocupadas))
            continue
        if len(disponibles) == 1 and disponibles[0].asignacion_id in tomadas:
            filas.append(Fila(r, "repetido", ocupadas=ocupadas))
            continue
        fila = Fila(r, "varias", disponibles, ocupadas, _decisiones(disponibles, codigo, lobs))
        if len(disponibles) == 1:
            unica = disponibles[0]
            tomadas.add(unica.asignacion_id)
            if unica.codigo_cierre == codigo:
                fila.estado = "listo"
                fila.predeterminada = f"a:{unica.asignacion_id}"
            else:
                fila.estado = "otra_linea"
        filas.append(fila)
    return filas


def conteo_estados(filas: Sequence[Fila]) -> list[tuple[str, int]]:
    """(texto del estado, renglones) en el orden de ESTADOS, sin los que no aparecen."""
    cuenta: dict[str, int] = defaultdict(int)
    for fila in filas:
        cuenta[fila.estado] += 1
    return [(texto, cuenta[clave]) for clave, texto in ESTADOS.items() if cuenta[clave]]


def elegida(fila: Fila, decisiones: dict[int, str] | None) -> str:
    """Decisión vigente de un renglón: la que mandó la persona o la propuesta."""
    if decisiones is None:
        return fila.predeterminada
    valor = decisiones.get(fila.renglon.numero, NO_INCLUIR)
    return valor if valor in {v for v, _ in fila.decisiones} else NO_INCLUIR


def totales_elegidos(filas: Sequence[Fila], decisiones: dict[int, str] | None) -> Totales:
    """Totales de lo elegido en pantalla (sin las elecciones repetidas)."""
    total = Totales()
    vistos: set[str] = set()
    for fila in filas:
        decision = elegida(fila, decisiones)
        if decision == NO_INCLUIR:
            continue
        asignacion = decision.split(":")[1]
        if asignacion in vistos:
            continue
        vistos.add(asignacion)
        monto = fila.monto_de(decision)
        total = total + Totales(1, monto, max(monto, 0), min(monto, 0))
    return total


# --- Confirmación ---------------------------------------------------------------------------


@dataclass
class Plan:
    """Lo que se va a escribir: ids a asignar y LoB que se cambian (asignación, LoB)."""

    ids: list[int]
    mover: list[tuple[int, int, int]]  # (renglón, asignación, LoB destino)
    excluidos: int


def planear(filas: Sequence[Fila], decisiones: dict[int, str]) -> Plan:
    """Valida las decisiones contra la búsqueda vigente (sin escribir)."""
    ids: list[int] = []
    mover: list[tuple[int, int, int]] = []
    usado_en: dict[int, int] = {}
    errores: list[str] = []
    excluidos = 0
    for fila in filas:
        numero = fila.renglon.numero
        decision = decisiones.get(numero, NO_INCLUIR)
        if decision == NO_INCLUIR:
            excluidos += 1
            continue
        if decision not in {valor for valor, _ in fila.decisiones}:
            errores.append(MSG_CAMBIO.format(numero=numero))
            continue
        partes = decision.split(":")
        asignacion_id = int(partes[1])
        if asignacion_id in usado_en:
            errores.append(
                f"Renglones {usado_en[asignacion_id]} y {numero}: eligieron el mismo registro."
            )
            continue
        usado_en[asignacion_id] = numero
        ids.append(asignacion_id)
        if partes[0] == "p":
            mover.append((numero, asignacion_id, int(partes[2])))
    if errores:
        raise ErrorEdicion(errores[: cierres_service.MAX_ERRORES_MOSTRADOS])
    if not ids:
        raise ErrorEdicion("Elige al menos un renglón para asignar.")
    return Plan(ids, mover, excluidos)


def _mover(db: Session, plan: Plan, usuario: Usuario, cliente: Cliente | None) -> None:
    """Pasa a la LoB elegida (ASIG_EDITAR, con las mismas validaciones que la edición)."""
    for numero, asignacion_id, lob_id in plan.mover:
        a = db.get_one(A, asignacion_id)
        datos = registro_service.DatosClasificacion(
            lob_id=lob_id, es_prima=a.es_prima, policy_number=a.policy_number, insured=a.insured
        )
        try:
            registro_service.editar_clasificacion(db, asignacion_id, datos, usuario, cliente)
        except ErrorEdicion as error:
            raise ErrorEdicion([f"Renglón {numero}: {e}" for e in error.errores]) from error
    db.flush()


@dataclass
class ResultadoConciliacion:
    resultado: Resultado
    movidos: int
    excluidos: int
    renglones: int


def conciliar(
    db: Session,
    usuario: Usuario,
    datos: DatosCierre,
    cierre_id: int | None,
    texto_lista: str | None,
    decisiones: dict[int, str],
    esperado: Esperado | None,
    password: str,
    cliente: Cliente | None = None,
) -> ResultadoConciliacion:
    """Crea el cierre (o usa uno abierto) y le asigna lo elegido de la lista. Hace commit."""
    referencia_service.reautenticar(db, usuario, password, cliente)
    existente = cierres_service._cierre(db, cierre_id) if cierre_id is not None else None
    if existente is not None:
        if existente.origen != "cierre" or not existente.lob_codigo:
            raise ErrorEdicion("Solo se agregan montos a cierres creados en Cierre de bancos.")
        codigo, periodo = existente.lob_codigo, existente.periodo or datos.periodo
    else:
        periodo = cierres_service.validar_periodo(datos.periodo)
        codigo = cierres_service.exigir_codigo(db, datos.codigo)
    nota = texto_opcional(datos.nota, 300, "La nota")
    sufijo = cierres_service.sufijo_de(datos) if existente is None else None
    renglones = leer_lista(texto_lista)
    with cierres_service._Bloqueo(db, codigo, usuario):
        try:
            if existente is not None:
                db.refresh(existente)
                cierres_service._exigir_abierto(existente)
            else:
                numero, valor = cierres_service.preparar_referencia(
                    db, datos, codigo, periodo, sufijo
                )
            plan = planear(buscar(db, renglones, codigo), decisiones)
            _mover(db, plan, usuario, cliente)
            cierres_service._validar_lote(db, plan.ids, codigo)
            totales = cierres_service.totales_de_ids(db, plan.ids)
            cierres_service._comparar(esperado, totales)
            if existente is None:
                cierre = cierres_service.crear_cierre(
                    db, usuario, cliente, datos, codigo, periodo, numero, valor, sufijo, nota
                )
            else:
                cierre = existente
            detalle = (
                f"Conciliación por lista: {len(renglones)} renglones, "
                f"{len(plan.mover)} pasados a la línea {codigo}, {plan.excluidos} sin incluir."
            )
            if nota:
                detalle += f" {nota}"
            cierres_service._asignar(db, usuario, cliente, cierre, plan.ids, totales, detalle)
            cierres_service._confirmar_transaccion(db)
        except Exception:
            db.rollback()
            raise
    return ResultadoConciliacion(
        Resultado(cierre, totales), len(plan.mover), plan.excluidos, len(renglones)
    )


def texto_resumen(filas: Sequence[Fila]) -> str:
    """«N renglones: …» para auditoría de la exportación."""
    partes = ", ".join(f"{texto}: {n}" for texto, n in conteo_estados(filas))
    return f"{len(filas)} renglones ({partes})"


def monto_texto(centavos: int | None) -> str:
    return formatear_monto(centavos) if centavos is not None else ""
