"""Única utilidad de conversión de dinero (B4.3): centavos enteros y Decimal, nunca float."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENTAVO = Decimal("0.01")


def a_centavos(valor: Decimal | int | str) -> int:
    """Convierte un importe a centavos enteros con ROUND_HALF_UP.

    Acepta Decimal, enteros o texto como 1,234.56, $1,234.56, -5 o (5.00).
    Lanza ValueError si no es numérico.
    """
    if isinstance(valor, bool):
        raise ValueError("Importe inválido.")
    if isinstance(valor, int):
        return valor * 100
    decimal = valor if isinstance(valor, Decimal) else _texto_a_decimal(valor)
    return int((decimal.quantize(CENTAVO, rounding=ROUND_HALF_UP) * 100).to_integral_value())


def _texto_a_decimal(texto: str) -> Decimal:
    limpio = texto.strip().replace("$", "").replace(",", "").replace(" ", "")
    negativo = limpio.startswith("(") and limpio.endswith(")")
    if negativo:
        limpio = limpio[1:-1]
    try:
        decimal = Decimal(limpio)
    except InvalidOperation as error:
        raise ValueError(f"Importe inválido: {texto}") from error
    if not decimal.is_finite():
        raise ValueError(f"Importe inválido: {texto}")
    return -decimal if negativo else decimal


def a_decimal(centavos: int) -> Decimal:
    """Centavos a Decimal con dos decimales."""
    return (Decimal(centavos) / 100).quantize(CENTAVO)


def formatear_monto(centavos: int | None) -> str:
    """Texto con separador de miles y dos decimales: 123456 -> 1,234.56."""
    if centavos is None:
        return ""
    return f"{a_decimal(centavos):,.2f}"


def texto_decimal(centavos: int | None) -> str | None:
    """Texto decimal sin separador para auditoría: 123456 -> 1234.56."""
    return None if centavos is None else f"{a_decimal(centavos):.2f}"
