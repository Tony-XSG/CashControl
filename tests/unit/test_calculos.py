"""P01: campos calculados de B8.1 (funciones puras)."""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.services import calculos
from app.services.calculos import APPLIED, NA, NO, SI, UNALLOCATED, UNAPPLIED, Parametros

HOY = date(2026, 6, 15)


def _p(umbral: int = 30, seguimiento: int = 30) -> Parametros:
    return Parametros.crear(HOY, "UTC", umbral, seguimiento)


@pytest.mark.parametrize(
    ("referencia", "sin_comprobante", "lob", "esperado"),
    [
        (5, False, 1, APPLIED),
        (5, False, None, APPLIED),
        (None, True, None, APPLIED),
        (None, False, 1, UNAPPLIED),
        (None, False, None, UNALLOCATED),
    ],
)
def test_estado_de_aplicacion(referencia, sin_comprobante, lob, esperado) -> None:
    assert calculos.estado_aplicacion(referencia, sin_comprobante, lob) == esperado


def test_dias_desde_post_date() -> None:
    assert calculos.dias(HOY, HOY) == 0
    assert calculos.dias(HOY - timedelta(days=31), HOY) == 31
    assert calculos.dias(HOY + timedelta(days=2), HOY) == -2


@pytest.mark.parametrize(("dias", "esperado"), [(0, NO), (29, NO), (30, NO), (31, SI), (400, SI)])
def test_comentario_obligatorio_frontera_30_31(dias: int, esperado: str) -> None:
    assert calculos.comentario_obligatorio(UNAPPLIED, dias, 30) == esperado
    assert calculos.comentario_obligatorio(UNALLOCATED, dias, 30) == esperado
    assert calculos.comentario_obligatorio(APPLIED, dias, 30) == NA


def test_umbral_configurable() -> None:
    assert calculos.comentario_obligatorio(UNAPPLIED, 10, 7) == SI
    assert calculos.comentario_obligatorio(UNAPPLIED, 7, 7) == NO


@pytest.mark.parametrize(
    ("dias", "banda"),
    [
        (0, "0-30 días"),
        (30, "0-30 días"),
        (31, "31-60 días"),
        (60, "31-60 días"),
        (61, "61-90 días"),
        (90, "61-90 días"),
        (91, "91-180 días"),
        (180, "91-180 días"),
        (181, "181-365 días"),
        (365, "181-365 días"),
        (366, "1 año"),
        (730, "1 año"),
        (731, "2 años"),
        (1095, "2 años"),
        (1096, "3 años"),
        (1460, "3 años"),
        (1461, "Más de 3 años"),
        (5000, "Más de 3 años"),
    ],
)
def test_banding_en_cada_limite(dias: int, banda: str) -> None:
    assert calculos.banding(UNAPPLIED, dias) == banda
    assert calculos.banding(APPLIED, dias) == NA


def test_separacion_de_cuentas() -> None:
    assert calculos.separacion_de_cuentas(50_000, 1) is None
    assert calculos.separacion_de_cuentas(50_000, 2) == 50_000
    assert calculos.separacion_de_cuentas(50_000, 3) == 50_000


def test_sin_comentario() -> None:
    assert calculos.sin_comentario(UNAPPLIED, SI, False) is True
    assert calculos.sin_comentario(UNAPPLIED, SI, True) is False
    assert calculos.sin_comentario(UNAPPLIED, NO, False) is False
    assert calculos.sin_comentario(APPLIED, NA, False) is False


def test_seguimiento_vencido() -> None:
    p = _p()
    limite = p.limite_seguimiento
    assert limite == datetime(2026, 5, 16, tzinfo=UTC)
    antes = limite - timedelta(seconds=1)
    assert calculos.seguimiento_vencido(UNAPPLIED, antes, limite) is True
    assert calculos.seguimiento_vencido(UNAPPLIED, limite, limite) is False
    assert calculos.seguimiento_vencido(UNAPPLIED, None, limite) is False
    assert calculos.seguimiento_vencido(APPLIED, antes, limite) is False


def test_limite_de_seguimiento_respeta_la_zona() -> None:
    p = Parametros.crear(HOY, "America/Mexico_City", 30, 30)
    assert p.limite_seguimiento.astimezone(UTC) == datetime(2026, 5, 16, 6, tzinfo=UTC)


def test_calcular_reune_todo() -> None:
    c = calculos.calcular(
        _p(),
        referencia_adicional_id=None,
        sin_comprobante=False,
        lob_id=3,
        post_date=HOY - timedelta(days=45),
        monto_original_centavos=12_345,
        num_asignaciones=2,
        fecha_ultimo_comentario=None,
    )
    assert c.estado == UNAPPLIED
    assert c.dias == 45
    assert c.comentario_obligatorio == SI
    assert c.banding == "31-60 días"
    assert c.separacion_centavos == 12_345
    assert c.sin_comentario is True
    assert c.seguimiento_vencido is False


def test_reloj_inyectable_cambia_hoy() -> None:
    from app import reloj

    reloj.fijar(datetime(2030, 1, 2, 12, tzinfo=UTC))
    try:
        assert calculos.parametros_actuales().hoy == date(2030, 1, 2)
    finally:
        reloj.fijar(None)
