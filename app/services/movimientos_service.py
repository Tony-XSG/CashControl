"""Consulta de registros (B12 Registros): una fila por asignación, con filtros, orden,
paginación y campos calculados. Solo lectura; las ediciones están en otros servicios."""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from sqlalchemy import Select, and_, case, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.models.auditoria import Auditoria
from app.models.catalogos import (
    CatDependency,
    CatLob,
    CatNextAction,
    CatOwner,
    CatReferenciaAdicional,
    CatStatus,
    CatStopper,
)
from app.models.comentarios import Comentario
from app.models.movimientos import Asignacion, Movimiento
from app.models.usuarios import Usuario
from app.services import calculos
from app.services.calculos import Calculados, Parametros

TAMANOS_PAGINA = (25, 50, 100, 200)
TAMANO_PAGINA_DEFECTO = 50

# Alias de tablas usados en la consulta.
A = Asignacion
M = Movimiento
LobA = aliased(CatLob, name="lob_a")
RefA = aliased(CatReferenciaAdicional, name="ref_a")
UC = aliased(Comentario, name="uc")
StatusA = aliased(CatStatus, name="status_a")
StopperA = aliased(CatStopper, name="stopper_a")
DependencyA = aliased(CatDependency, name="dependency_a")
OwnerA = aliased(CatOwner, name="owner_a")
NextA = aliased(CatNextAction, name="next_a")
AutorA = aliased(Usuario, name="autor_a")
AudA = aliased(Auditoria, name="aud_a")
RefPorA = aliased(Usuario, name="ref_por_a")

# Columnas de la consulta de registros (ver _fila).
_COLUMNAS: list[Any] = [
    A,
    M,
    LobA.valor,
    RefA.valor,
    UC,
    StatusA.valor,
    StopperA.valor,
    DependencyA.valor,
    OwnerA.valor,
    NextA.valor,
    AutorA.username,
    AudA.ocurrido_en,
    AudA.username,
    RefPorA.username,
]

ESTADOS_CIERRE = ("abierto", "cerrado")


@dataclass
class Filtros:
    """Filtros de Registros. Todos opcionales; se leen de la URL."""

    texto: str | None = None
    desde: date | None = None
    hasta: date | None = None
    account: int | None = None
    # Rediseño 2026-12-18: búsqueda por importe (centavos; coincide con o sin signo).
    monto: int | None = None
    separacion: int | None = None
    lob_ids: list[int] = field(default_factory=list)
    prima: str | None = None
    estado: str | None = None
    banding: str | None = None
    obligatorio: str | None = None
    sin_comentario: bool = False
    seguimiento_vencido: bool = False
    status_id: int | None = None
    owner_id: int | None = None
    confirmado: bool | None = None
    por_confirmar: bool | None = None
    requiere_revision: bool | None = None
    mostrar_eliminados: bool = False
    # Cambio 1, sección 7.4: filtros del cierre de bancos.
    referencia_ids: list[int] = field(default_factory=list)
    periodo_cierre: str | None = None
    linea_cierre: str | None = None
    estado_cierre: str | None = None
    sin_cierre: bool = False
    extraordinario: bool | None = None
    orden: str = "post_date"
    descendente: bool = True
    pagina: int = 1
    por_pagina: int = TAMANO_PAGINA_DEFECTO


@dataclass(frozen=True)
class Fila:
    """Una fila de Registros lista para mostrar."""

    asignacion: Asignacion
    movimiento: Movimiento
    lob: str | None
    referencia_adicional: str | None
    num_asignaciones: int
    calculados: Calculados
    ultimo: dict[str, Any] | None
    modificado_en: datetime | None
    modificado_por: str | None
    ref_asignada_por: str | None = None


@dataclass(frozen=True)
class Pagina:
    """Resultado paginado."""

    filas: list[Fila]
    total: int
    pagina: int
    por_pagina: int

    @property
    def paginas(self) -> int:
        """Número total de páginas (al menos 1)."""
        return max(1, -(-self.total // self.por_pagina))


def _escapar_like(texto: str) -> str:
    """Escapa comodines para LIKE con el carácter de escape barra invertida."""
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _subconsultas() -> tuple[Any, Any, Any]:
    """Conteo de asignaciones, último comentario y última auditoría (correlacionadas)."""
    a2 = aliased(Asignacion)
    num = select(func.count(a2.id)).where(a2.movimiento_id == M.id).correlate(M).scalar_subquery()
    c2 = aliased(Comentario)
    ultimo = (
        select(c2.id)
        .where(c2.asignacion_id == A.id, c2.anulado.is_(False))
        .order_by(c2.fecha_comentario.desc(), c2.id.desc())
        .limit(1)
        .correlate(A)
        .scalar_subquery()
    )
    auditoria = (
        select(func.max(Auditoria.id))
        .where(Auditoria.movimiento_id == M.id, Auditoria.ocurrido_en >= M.creado_en)
        .correlate(M)
        .scalar_subquery()
    )
    return num, ultimo, auditoria


def _base(columnas: list[Any]) -> tuple[Select[Any], Any]:
    """SELECT con todos los joins necesarios. Devuelve también el conteo de asignaciones."""
    num, ultimo, auditoria = _subconsultas()
    consulta = (
        select(*columnas, num.label("num_asignaciones"))
        .select_from(A)
        .join(M, M.id == A.movimiento_id)
        .outerjoin(LobA, LobA.id == A.lob_id)
        .outerjoin(RefA, RefA.id == A.referencia_adicional_id)
        .outerjoin(UC, UC.id == ultimo)
        .outerjoin(StatusA, StatusA.id == UC.status_id)
        .outerjoin(StopperA, StopperA.id == UC.stopper_id)
        .outerjoin(DependencyA, DependencyA.id == UC.dependency_id)
        .outerjoin(OwnerA, OwnerA.id == UC.owner_id)
        .outerjoin(NextA, NextA.id == UC.next_action_id)
        .outerjoin(AutorA, AutorA.id == UC.responsable_id)
        .outerjoin(AudA, AudA.id == auditoria)
        .outerjoin(RefPorA, RefPorA.id == A.ref_asignada_por_id)
    )
    return consulta, num


def _condiciones(f: Filtros, p: Parametros) -> list[Any]:
    """Traduce los filtros a condiciones SQL parametrizadas."""
    applied = calculos.expr_es_applied(A.referencia_adicional_id, A.sin_comprobante)
    c: list[Any] = []
    if not f.mostrar_eliminados:
        c.append(M.eliminado.is_(False))
    if f.texto:
        patron = f"%{_escapar_like(f.texto.lower())}%"
        columnas = (
            M.reference,
            A.insured,
            M.account_number,
            M.descripcion_banco,
            A.policy_number,
            M.correo_confirmacion_asunto,
        )
        c.append(or_(*(func.lower(col).like(patron, escape="\\") for col in columnas)))
    if f.desde:
        c.append(M.post_date >= f.desde)
    if f.hasta:
        c.append(M.post_date <= f.hasta)
    if f.account is not None:
        c.append(M.account == f.account)
    if f.monto is not None:
        c.append(A.monto_centavos.in_(sorted({f.monto, -f.monto})))
    if f.separacion is not None:
        partes = aliased(Asignacion)
        separados = (
            select(partes.movimiento_id)
            .group_by(partes.movimiento_id)
            .having(func.count(partes.id) >= 2)
        )
        c.append(M.monto_original_centavos.in_(sorted({f.separacion, -f.separacion})))
        c.append(M.id.in_(separados))
    if f.lob_ids:
        c.append(A.lob_id.in_(f.lob_ids))
    if f.prima:
        c.append(A.es_prima.is_(None) if f.prima == "vacio" else A.es_prima == f.prima)
    if f.estado:
        c.append(
            calculos.expr_filtro_estado(
                f.estado, A.referencia_adicional_id, A.sin_comprobante, A.lob_id
            )
        )
    if f.banding:
        c.append(calculos.expr_filtro_banding(f.banding, M.post_date, applied, p))
    if f.obligatorio:
        c.append(calculos.expr_filtro_obligatorio(f.obligatorio, M.post_date, applied, p))
    if f.sin_comentario:
        c.append(calculos.expr_sin_comentario(M.post_date, applied, UC.id, p))
    if f.seguimiento_vencido:
        c.append(calculos.expr_seguimiento_vencido(applied, UC.fecha_comentario, p))
    if f.status_id is not None:
        c.append(UC.status_id == f.status_id)
    if f.owner_id is not None:
        c.append(UC.owner_id == f.owner_id)
    for valor, columna in (
        (f.confirmado, M.monto_confirmado),
        (f.por_confirmar, M.por_confirmar),
        (f.requiere_revision, M.requiere_revision),
    ):
        if valor is not None:
            c.append(columna.is_(valor))
    if f.referencia_ids:
        c.append(A.referencia_adicional_id.in_(f.referencia_ids))
    if f.periodo_cierre:
        c.append(RefA.periodo == f.periodo_cierre)
    if f.linea_cierre:
        c.append(RefA.lob_codigo == f.linea_cierre)
    if f.estado_cierre in ESTADOS_CIERRE:
        c.append(RefA.estado == f.estado_cierre)
    if f.sin_cierre:
        c.append(and_(A.referencia_adicional_id.is_(None), A.sin_comprobante.is_(False)))
    if f.extraordinario is not None:
        c.append(RefA.es_extraordinario.is_(f.extraordinario))
    return c


def _ordenes(p: Parametros, num: Any) -> dict[str, Any]:
    """Expresión de orden para cada columna."""
    applied = calculos.expr_es_applied(A.referencia_adicional_id, A.sin_comprobante)
    return {
        "id": M.id,
        "post_date": M.post_date,
        "account": M.account,
        "reference": M.reference,
        "insured": A.insured,
        "lob": LobA.valor,
        "prima": A.es_prima,
        "amount": A.monto_centavos,
        "separacion": num,
        "estado": calculos.expr_estado(A.referencia_adicional_id, A.sin_comprobante, A.lob_id),
        "dias": M.post_date,
        "banding": M.post_date,
        "obligatorio": calculos.expr_obligatorio(M.post_date, applied, p),
        "ultimo_comentario": UC.fecha_comentario,
        "confirmado": M.monto_confirmado,
        "modificado": AudA.ocurrido_en,
        "trc_number": M.trc_number,
        "account_number": M.account_number,
        "account_type": M.account_type,
        "account_name": M.account_name,
        "referencia_adicional": RefA.valor,
        "policy_number": A.policy_number,
        "por_confirmar": M.por_confirmar,
        "ref_asignada_por": RefPorA.username,
        "ref_asignada_en": A.ref_asignada_en,
    }


CLAVES_ORDEN = frozenset(
    {
        "id",
        "post_date",
        "account",
        "reference",
        "insured",
        "lob",
        "prima",
        "amount",
        "separacion",
        "estado",
        "dias",
        "banding",
        "obligatorio",
        "ultimo_comentario",
        "confirmado",
        "modificado",
        "trc_number",
        "account_number",
        "account_type",
        "account_name",
        "referencia_adicional",
        "policy_number",
        "por_confirmar",
        "ref_asignada_por",
        "ref_asignada_en",
    }
)

# Columnas cuyo orden natural es inverso al de su expresión (más días = fecha menor).
ORDEN_INVERSO = frozenset({"dias", "banding"})


def consultar(db: Session, f: Filtros, p: Parametros) -> Pagina:
    """Ejecuta la consulta paginada."""
    consulta, num = _base(_COLUMNAS)
    condiciones = _condiciones(f, p)
    if condiciones:
        consulta = consulta.where(and_(*condiciones))
    conteo, _ = _base([A.id])
    if condiciones:
        conteo = conteo.where(and_(*condiciones))
    total = db.scalar(select(func.count()).select_from(conteo.subquery())) or 0

    ordenes = _ordenes(p, num)
    expresion = ordenes.get(f.orden, M.post_date)
    descendente = f.descendente != (f.orden in ORDEN_INVERSO)
    principal = expresion.desc() if descendente else expresion.asc()
    consulta = consulta.order_by(principal, M.id.desc(), A.orden.asc())
    por_pagina = f.por_pagina if f.por_pagina in TAMANOS_PAGINA else TAMANO_PAGINA_DEFECTO
    pagina = max(1, f.pagina)
    consulta = consulta.limit(por_pagina).offset((pagina - 1) * por_pagina)
    filas = [_fila(r, p) for r in db.execute(consulta)]
    return Pagina(filas=filas, total=total, pagina=pagina, por_pagina=por_pagina)


def _fila(r: Any, p: Parametros) -> Fila:
    """Convierte un renglón de la consulta en Fila con sus calculados."""
    (asig, mov, lob, ref, uc, status, stopper, dependency, owner, siguiente, autor) = r[:11]
    modificado_en, modificado_por, ref_por, num = r[11], r[12], r[13], r[14]
    calc = calculos.calcular(
        p,
        referencia_adicional_id=asig.referencia_adicional_id,
        sin_comprobante=asig.sin_comprobante,
        lob_id=asig.lob_id,
        post_date=mov.post_date,
        monto_original_centavos=mov.monto_original_centavos,
        num_asignaciones=num,
        fecha_ultimo_comentario=uc.fecha_comentario if uc else None,
    )
    ultimo = None
    if uc is not None:
        ultimo = {
            "comentario": uc,
            "status": status,
            "stopper": stopper,
            "dependency": dependency,
            "owner": owner,
            "next_action": siguiente,
            "autor": autor,
        }
    return Fila(
        asignacion=asig,
        movimiento=mov,
        lob=lob,
        referencia_adicional=ref,
        num_asignaciones=num,
        calculados=calc,
        ultimo=ultimo,
        modificado_en=modificado_en,
        modificado_por=modificado_por,
        ref_asignada_por=ref_por,
    )


def obtener_fila(db: Session, asignacion_id: int, p: Parametros) -> Fila | None:
    """Una asignación con sus calculados (incluye eliminados)."""
    consulta, _ = _base(_COLUMNAS)
    renglon = db.execute(consulta.where(A.id == asignacion_id)).first()
    return _fila(renglon, p) if renglon else None


def partes_del_movimiento(db: Session, movimiento_id: int) -> list[Asignacion]:
    """Todas las asignaciones del movimiento en orden."""
    consulta = select(A).where(A.movimiento_id == movimiento_id).order_by(A.orden)
    return list(db.scalars(consulta))


def partes_con_comentarios(db: Session, movimiento_id: int) -> set[int]:
    """Ids de las asignaciones del movimiento que tienen comentarios (incluidos anulados)."""
    consulta = (
        select(Comentario.asignacion_id)
        .join(A, A.id == Comentario.asignacion_id)
        .where(A.movimiento_id == movimiento_id)
        .distinct()
    )
    return set(db.scalars(consulta))


def historial(db: Session, movimiento: Movimiento) -> list[Auditoria]:
    """Historial del movimiento (quién, qué, cuándo, antes y después). Sin IP.

    Solo filas posteriores a la creación del movimiento: tras reemplazar el histórico un id
    puede repetirse en SQLite y la auditoría anterior no debe mezclarse.
    """
    consulta = (
        select(Auditoria)
        .where(
            Auditoria.movimiento_id == movimiento.id,
            Auditoria.ocurrido_en >= movimiento.creado_en,
        )
        .order_by(Auditoria.ocurrido_en.desc(), Auditoria.id.desc())
    )
    return list(db.scalars(consulta))


@dataclass(frozen=True)
class TotalesRegistros:
    """Barra de totales de Registros (7.4): sobre todo el resultado, no la página."""

    cantidad: int
    neta: int
    positivos: int
    negativos: int


def totales(db: Session, f: Filtros, p: Parametros) -> TotalesRegistros:
    """N, suma neta, positivos y negativos con una agregación SQL sobre todo lo filtrado."""
    consulta, _ = _base([A.id, A.monto_centavos.label("monto")])
    condiciones = _condiciones(f, p)
    if condiciones:
        consulta = consulta.where(and_(*condiciones))
    sub = consulta.subquery()
    monto = sub.c.monto
    fila = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(monto), 0),
            func.coalesce(func.sum(case((monto > 0, monto), else_=0)), 0),
            func.coalesce(func.sum(case((monto < 0, monto), else_=0)), 0),
        ).select_from(sub)
    ).one()
    return TotalesRegistros(int(fila[0]), int(fila[1]), int(fila[2]), int(fila[3]))


def contar(db: Session, f: Filtros, p: Parametros) -> int:
    """Total de asignaciones que cumplen los filtros (para el tablero)."""
    consulta, _ = _base([A.id])
    condiciones = _condiciones(f, p)
    if condiciones:
        consulta = consulta.where(and_(*condiciones))
    return db.scalar(select(func.count()).select_from(consulta.subquery())) or 0


# --- Tablero ----------------------------------------------------------------------------

# Tarjetas del tablero (B12): (título, filtros, parámetros de la URL de Registros).
TARJETAS: tuple[tuple[str, dict[str, Any], str], ...] = (
    ("Sin comentario", {"sin_comentario": True}, "sin_comentario=1"),
    ("Por confirmar", {"por_confirmar": True}, "por_confirmar=si"),
    ("Sin clasificar", {"estado": calculos.UNALLOCATED}, "estado=Unallocated"),
    ("Sin Additional Reference", {"sin_cierre": True}, "sin_cierre=1"),
    ("Seguimiento vencido", {"seguimiento_vencido": True}, "seguimiento_vencido=1"),
    ("Con revisión pendiente", {"requiere_revision": True}, "requiere_revision=si"),
)


@dataclass(frozen=True)
class Actividad:
    """Un cambio reciente sobre un movimiento, con la asignación a la que enlaza."""

    auditoria: Auditoria
    asignacion_id: int | None


def tarjetas(db: Session, p: Parametros) -> list[tuple[str, int, str]]:
    """Conteo de cada tarjeta del tablero con su enlace."""
    return [
        (titulo, contar(db, Filtros(**filtros), p), f"/registros?{parametros}")
        for titulo, filtros, parametros in TARJETAS
    ]


def por_estado(db: Session, p: Parametros) -> tuple[int, list[tuple[str, int, str]]]:
    """Total de registros activos y cuántos hay en cada estado, para la gráfica del tablero."""
    total = contar(db, Filtros(), p)
    estados = [
        (estado, contar(db, Filtros(estado=estado), p), f"/registros?estado={estado}")
        for estado in calculos.ESTADOS
    ]
    return total, estados


def actividad_reciente(
    db: Session, usuario_id: int | None = None, limite: int = 10
) -> list[Actividad]:
    """Últimos cambios sobre movimientos (de un usuario o de todos). Sin IP."""
    primera = (
        select(func.min(A.id))
        .join(M, M.id == A.movimiento_id)
        .where(A.movimiento_id == Auditoria.movimiento_id, M.creado_en <= Auditoria.ocurrido_en)
        .correlate(Auditoria)
        .scalar_subquery()
    )
    consulta = (
        select(Auditoria, primera)
        .where(Auditoria.movimiento_id.is_not(None))
        .order_by(Auditoria.ocurrido_en.desc(), Auditoria.id.desc())
        .limit(limite)
    )
    if usuario_id is not None:
        consulta = consulta.where(Auditoria.usuario_id == usuario_id)
    return [Actividad(auditoria=aud, asignacion_id=asig) for aud, asig in db.execute(consulta)]


def iterar_filas(db: Session, f: Filtros, p: Parametros, limite: int | None = None):  # type: ignore[no-untyped-def]
    """Todas las filas que cumplen los filtros, en orden de movimiento y parte (exportación)."""
    consulta, _ = _base(_COLUMNAS)
    condiciones = _condiciones(f, p)
    if condiciones:
        consulta = consulta.where(and_(*condiciones))
    consulta = consulta.order_by(M.id, A.orden)
    if limite is not None:
        consulta = consulta.limit(limite)
    for renglon in db.execute(consulta.execution_options(yield_per=1000)):
        yield _fila(renglon, p)
