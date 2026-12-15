"""S5: montos capturados con máximo dos decimales (1234.56 o 1,234.56)."""

import pytest

from app.services.normalizacion import leer_monto_captura


@pytest.mark.parametrize(
    ("texto", "centavos"),
    [
        ("100", 10_000),
        ("80.00", 8_000),
        ("1234.56", 123_456),
        ("1,234.56", 123_456),
        ("1,234,567.5", 123_456_750),
        ("-20.1", -2_010),
        (" 0.05 ", 5),
    ],
)
def test_montos_validos(texto: str, centavos: int) -> None:
    assert leer_monto_captura(texto) == centavos


@pytest.mark.parametrize(
    "texto", ["", "abc", "1.234", "12,34.00", "1,2345.00", "1e3", "$100", "10.", ".5", "--1"]
)
def test_montos_invalidos(texto: str) -> None:
    with pytest.raises(ValueError):
        leer_monto_captura(texto)
