"""Limpieza y normalización de filas (B11.1)."""

from datetime import date, datetime

import pytest

from app.importers import limpieza
from app.importers.limpieza import (
    convertir_booleano,
    convertir_fecha,
    convertir_importe,
    limpiar_filas,
    limpiar_identificador,
    limpiar_texto,
    normalizar_prima,
)

HOY = date(2026, 6, 15)


@pytest.mark.parametrize(
    ("valor", "centavos"),
    [
        (1234.56, 123_456),
        (0.1 + 0.2, 30),
        (18, 1_800),
        ("1,234.56", 123_456),
        ("$ 1,234.56", 123_456),
        ("-25.5", -2_550),
        ("(25.50)", -2_550),
        (2.675, 268),
    ],
)
def test_importes(valor, centavos: int) -> None:
    assert convertir_importe(valor) == centavos


@pytest.mark.parametrize("valor", ["abc", "", None, True, "1.2.3"])
def test_importe_invalido(valor) -> None:
    with pytest.raises(ValueError):
        convertir_importe(valor)


@pytest.mark.parametrize(
    ("valor", "fecha"),
    [
        (datetime(2026, 1, 2, 0, 0), date(2026, 1, 2)),
        (date(2026, 1, 2), date(2026, 1, 2)),
        (46024, date(2026, 1, 2)),
        ("2026-01-02", date(2026, 1, 2)),
        ("02/01/2026", date(2026, 1, 2)),
        (" 2/1/2026 ", date(2026, 1, 2)),
    ],
)
def test_fechas(valor, fecha: date) -> None:
    assert convertir_fecha(valor, HOY) == fecha


@pytest.mark.parametrize("valor", ["01-02-2026", "2026/01/02", "31/02/2026", "ayer", None, True])
def test_fechas_invalidas(valor) -> None:
    with pytest.raises(ValueError):
        convertir_fecha(valor, HOY)


def test_fecha_posterior_a_hoy() -> None:
    with pytest.raises(ValueError, match="posterior a hoy"):
        convertir_fecha("2026-06-16", HOY)
    assert convertir_fecha("2026-06-15", HOY) == HOY


def test_texto() -> None:
    assert limpiar_texto("  a\xa0 b\n\nc  ") == "a b c"
    assert limpiar_texto("   ") is None
    assert limpiar_texto(12345) == "12345"
    assert limpiar_texto(12345.0) == "12345"
    assert limpiar_texto(12.5) == "12.5"


def test_identificadores() -> None:
    assert limpiar_identificador(123456789012) == ("123456789012", False)
    assert limpiar_identificador(9.87654321e9) == ("9876543210", False)
    assert limpiar_identificador(2.40128001287014e21) == ("2401280012870140000000", False)
    assert limpiar_identificador("2.40128001287014E+21") == ("2.40128001287014E+21", True)
    assert limpiar_identificador("") == (None, False)


def test_prima() -> None:
    assert normalizar_prima("Prima") == ("Prima", True)
    for variante in ("No prima", "no prima", "NO  PRIMA", "No Prima"):
        assert normalizar_prima(variante) == ("No Prima", True)
    assert normalizar_prima("Quizá") == (None, False)
    assert normalizar_prima(None) == (None, True)


def test_booleanos() -> None:
    assert convertir_booleano(True) is True
    assert convertir_booleano("Sí") is True
    assert convertir_booleano(None) is False
    assert convertir_booleano("no") is False
    assert convertir_booleano("tal vez") is None


def _columnas(*nombres: str) -> dict[str, int]:
    return {limpieza.normalizar_encabezado(n): i for i, n in enumerate(nombres)}


def test_filas_completas() -> None:
    columnas = _columnas(
        "Post Date",
        "Amount",
        "Account",
        "Account Number",
        "Account Type",
        "Status",
        "Additional Reference",
        "Prima",
        "Policy Number",
    )
    filas = [
        (
            3,
            (
                date(2026, 1, 2),
                10.5,
                None,
                9876541234,
                "Cheking",
                "Por confirmar",
                "SIN COMPROBANTE",
                "No prima",
                "",
            ),
        ),
        (4, (date(2026, 1, 3), 7, 12, None, None, None, "B86 09-26", "Prima", None)),
        (5, (None, None, None, None, None, None, None, None, None)),
        (6, (None, 999, None, None, None, None, None, None, None)),
    ]
    r = limpiar_filas(filas, columnas, HOY, usar_separacion=True)
    assert r.leidas == 2 and r.rechazadas == 0 and r.ignoradas == 1
    uno, dos = r.filas
    assert uno.account == 1234 and uno.account_number == "9876541234"
    assert uno.account_type == "Checking"
    assert uno.por_confirmar and uno.sin_comprobante and uno.referencia_adicional is None
    assert uno.es_prima == "No Prima" and uno.policy_number is None
    assert dos.account == 12 and dos.referencia_adicional == "B86 09-26"


def test_total_debajo_de_los_datos_se_ignora() -> None:
    columnas = _columnas("Post Date", "Amount")
    filas = [
        (3, (date(2026, 1, 2), 1)),
        (4, (None, 50)),
        (5, (date(2026, 1, 3), 2)),
        (9, (None, 3)),
    ]
    r = limpiar_filas(filas, columnas, HOY, usar_separacion=False)
    # La fila 4 tiene Amount sin fecha en medio de los datos: se rechaza; la 9 es un total.
    assert r.leidas == 3 and r.rechazadas == 1 and r.ignoradas == 1
    assert [f.fila for f in r.filas] == [3, 5]
