"""Montos en centavos sin float (B4.4)."""

from decimal import Decimal
from pathlib import Path

import pytest

from app.services.normalizacion import a_centavos, formatear_monto


@pytest.mark.parametrize(
    ("entrada", "centavos"),
    [
        ("1,234.56", 123_456),
        ("$1,234.56", 123_456),
        ("(10.00)", -1_000),
        ("-0.005", -1),
        ("0.005", 1),
        (Decimal("2.345"), 235),
        (7, 700),
    ],
)
def test_a_centavos(entrada, centavos: int) -> None:
    assert a_centavos(entrada) == centavos


def test_formatear_monto() -> None:
    assert formatear_monto(123_456) == "1,234.56"
    assert formatear_monto(-1_000) == "-10.00"


def test_p24_sin_float_en_la_aplicacion() -> None:
    """P24: ningún módulo de app/ convierte a float."""
    raiz = Path(__file__).resolve().parents[2] / "app"
    for archivo in raiz.rglob("*.py"):
        assert "float(" not in archivo.read_text(encoding="utf-8"), archivo
