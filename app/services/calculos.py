"""Campos calculados de B8.1. Nunca se guardan: se calculan al consultar.

Funciones puras para mostrar y constructores de expresiones SQLAlchemy para filtrar y
ordenar. Los umbrales de días se convierten en fechas límite de post_date calculadas en
Python y pasadas como parámetros (B4.8).
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, and_, case, literal, or_
from sqlalchemy.sql.elements import ColumnElement as Expr

APPLIED, UNAPPLIED, UNALLOCATED = "Applied", "Unapplied", "Unallocated"
ESTADOS = (APPLIED, UNAPPLIED, UNALLOCATED)
SI, NO, NA = "SI", "NO", "NA"

# (límite superior de días incluido, etiqueta). Lo que pasa de 1460 es "Más de 3 años".
BANDAS: tuple[tuple[int, str], ...] = (
    (30, "0-30 días"),
    (60, "31-60 días"),
    (90, "61-90 días"),
    (180, "91-180 días"),
    (365, "181-365 días"),
    (730, "1 año"),
    (1095, "2 años"),
    (1460, "3 años"),
)
BANDA_MAXIMA = "Más de 3 años"
ETIQUETAS_BANDING: tuple[str, ...] = tuple(e for _, e in BANDAS) + (BANDA_MAXIMA,)


# --- Funciones puras -------------------------------------------------------------------


def estado_aplicacion(
    referencia_adicional_id: int | None, sin_comprobante: bool, lob_id: int | None
) -> str:
    """Applied si hay referencia adicional o sin comprobante; Unapplied si hay LoB; si no,
    Unallocated (fórmula de la columna AC)."""
    if referencia_adicional_id is not None or sin_comprobante:
        return APPLIED
    if lob_id is not None:
        return UNAPPLIED
    return UNALLOCATED


def dias(post_date: date, hoy: date) -> int:
    """Días calendario enteros desde post_date hasta hoy."""
    return (hoy - post_date).days


def comentario_obligatorio(estado: str, dias_transcurridos: int, umbral: int) -> str:
    """NA si es Applied; SI si pasan más días que el umbral; NO en otro caso."""
    if estado == APPLIED:
        return NA
    return SI if dias_transcurridos > umbral else NO


def banding(estado: str, dias_transcurridos: int) -> str:
    """Banda de antigüedad; NA si es Applied."""
    if estado == APPLIED:
        return NA
    for limite, etiqueta in BANDAS:
        if dias_transcurridos <= limite:
            return etiqueta
    return BANDA_MAXIMA


def separacion_de_cuentas(monto_original_centavos: int, num_asignaciones: int) -> int | None:
    """Monto original si el movimiento tiene 2 o más asignaciones; si no, None."""
    return monto_original_centavos if num_asignaciones >= 2 else None


def sin_comentario(estado: str, obligatorio: str, tiene_comentario: bool) -> bool:
    """No Applied, comentario obligatorio SI y ningún comentario no anulado."""
    return estado != APPLIED and obligatorio == SI and not tiene_comentario


def seguimiento_vencido(
    estado: str, fecha_ultimo_comentario: datetime | None, limite: datetime
) -> bool:
    """No Applied y el último comentario es anterior a hoy menos DIAS_SEGUIMIENTO_MAX."""
    return (
        estado != APPLIED
        and fecha_ultimo_comentario is not None
        and fecha_ultimo_comentario < limite
    )


@dataclass(frozen=True)
class Calculados:
    """Valores calculados de una asignación."""

    estado: str
    dias: int
    comentario_obligatorio: str
    banding: str
    separacion_centavos: int | None
    sin_comentario: bool
    seguimiento_vencido: bool


@dataclass(frozen=True)
class Parametros:
    """Fechas de referencia de un cálculo: hoy en APP_TIMEZONE y umbrales."""

    hoy: date
    umbral_comentario: int
    limite_seguimiento: datetime

    @classmethod
    def crear(
        cls, hoy: date, zona: str, umbral_comentario: int, dias_seguimiento: int
    ) -> "Parametros":
        """Calcula el límite de seguimiento: inicio del día (hoy - N) en la zona, en UTC."""
        inicio = datetime.combine(hoy - timedelta(days=dias_seguimiento), time.min)
        limite = inicio.replace(tzinfo=ZoneInfo(zona))
        return cls(hoy=hoy, umbral_comentario=umbral_comentario, limite_seguimiento=limite)

    def fecha_para_dias(self, n: int) -> date:
        """post_date que corresponde a n días antes de hoy."""
        return self.hoy - timedelta(days=n)


def calcular(
    p: Parametros,
    *,
    referencia_adicional_id: int | None,
    sin_comprobante: bool,
    lob_id: int | None,
    post_date: date,
    monto_original_centavos: int,
    num_asignaciones: int,
    fecha_ultimo_comentario: datetime | None,
) -> Calculados:
    """Calcula todos los campos de B8.1 para una asignación."""
    estado = estado_aplicacion(referencia_adicional_id, sin_comprobante, lob_id)
    d = dias(post_date, p.hoy)
    obligatorio = comentario_obligatorio(estado, d, p.umbral_comentario)
    return Calculados(
        estado=estado,
        dias=d,
        comentario_obligatorio=obligatorio,
        banding=banding(estado, d),
        separacion_centavos=separacion_de_cuentas(monto_original_centavos, num_asignaciones),
        sin_comentario=sin_comentario(estado, obligatorio, fecha_ultimo_comentario is not None),
        seguimiento_vencido=seguimiento_vencido(
            estado, fecha_ultimo_comentario, p.limite_seguimiento
        ),
    )


# --- Expresiones SQL -----------------------------------------------------------------


def expr_es_applied(referencia_adicional_id: Expr, sin_comprobante: Expr) -> ColumnElement[bool]:
    """Condición SQL de Applied."""
    return or_(referencia_adicional_id.is_not(None), sin_comprobante.is_(True))


def expr_estado(
    referencia_adicional_id: Expr, sin_comprobante: Expr, lob_id: Expr
) -> ColumnElement[str]:
    """CASE con el estado de aplicación (para ordenar)."""
    return case(
        (expr_es_applied(referencia_adicional_id, sin_comprobante), literal(APPLIED)),
        (lob_id.is_not(None), literal(UNAPPLIED)),
        else_=literal(UNALLOCATED),
    )


def expr_filtro_estado(
    estado: str, referencia_adicional_id: Expr, sin_comprobante: Expr, lob_id: Expr
) -> ColumnElement[bool]:
    """Condición SQL para un estado de aplicación."""
    applied = expr_es_applied(referencia_adicional_id, sin_comprobante)
    if estado == APPLIED:
        return applied
    if estado == UNAPPLIED:
        return and_(~applied, lob_id.is_not(None))
    return and_(~applied, lob_id.is_(None))


def expr_mas_de_n_dias(post_date: Expr, p: Parametros, n: int) -> ColumnElement[bool]:
    """dias > n  equivale a  post_date < hoy - n."""
    return post_date < p.fecha_para_dias(n)


def expr_filtro_banding(
    etiqueta: str, post_date: Expr, applied: ColumnElement[bool], p: Parametros
) -> ColumnElement[bool]:
    """Condición SQL para una banda (NA es Applied)."""
    if etiqueta == NA:
        return applied
    anterior = 0
    for limite, nombre in BANDAS:
        if nombre == etiqueta:
            desde = post_date >= p.fecha_para_dias(limite)
            if anterior == 0:
                return and_(~applied, desde)
            return and_(~applied, desde, post_date <= p.fecha_para_dias(anterior + 1))
        anterior = limite
    if etiqueta == BANDA_MAXIMA:
        return and_(~applied, post_date < p.fecha_para_dias(BANDAS[-1][0]))
    raise ValueError(f"Banda desconocida: {etiqueta}")


def expr_filtro_obligatorio(
    valor: str, post_date: Expr, applied: ColumnElement[bool], p: Parametros
) -> ColumnElement[bool]:
    """Condición SQL para Comentario obligatorio SI, NO o NA."""
    if valor == NA:
        return applied
    vencido = expr_mas_de_n_dias(post_date, p, p.umbral_comentario)
    return and_(~applied, vencido if valor == SI else ~vencido)


def expr_obligatorio(
    post_date: Expr, applied: ColumnElement[bool], p: Parametros
) -> ColumnElement[str]:
    """CASE con Comentario obligatorio (para ordenar)."""
    return case(
        (applied, literal(NA)),
        (expr_mas_de_n_dias(post_date, p, p.umbral_comentario), literal(SI)),
        else_=literal(NO),
    )


def expr_sin_comentario(
    post_date: Expr, applied: ColumnElement[bool], id_ultimo_comentario: Expr, p: Parametros
) -> ColumnElement[bool]:
    """No Applied, obligatorio SI y sin comentarios no anulados."""
    return and_(
        ~applied,
        expr_mas_de_n_dias(post_date, p, p.umbral_comentario),
        id_ultimo_comentario.is_(None),
    )


def expr_seguimiento_vencido(
    applied: ColumnElement[bool], fecha_ultimo_comentario: Expr, p: Parametros
) -> ColumnElement[bool]:
    """No Applied y último comentario anterior al límite."""
    return and_(
        ~applied,
        fecha_ultimo_comentario.is_not(None),
        fecha_ultimo_comentario < p.limite_seguimiento,
    )


def parametros_actuales() -> Parametros:
    """Parámetros con el reloj inyectable y la configuración vigente."""
    from app import reloj
    from app.config import obtener_configuracion

    config = obtener_configuracion()
    return Parametros.crear(
        reloj.hoy(),
        config.APP_TIMEZONE,
        config.DIAS_COMENTARIO_OBLIGATORIO,
        config.DIAS_SEGUIMIENTO_MAX,
    )
