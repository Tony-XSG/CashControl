"""Logs de aplicación a la salida estándar (B10.11). No son la tabla auditoria."""

import logging
import sys

FORMATO = "%(asctime)s %(levelname)s %(name)s %(message)s"


def configurar_logs() -> None:
    """Envía los logs a stdout. Nunca se registran cuerpos de petición."""
    raiz = logging.getLogger()
    if not any(getattr(h, "_cash", False) for h in raiz.handlers):
        manejador = logging.StreamHandler(sys.stdout)
        manejador.setFormatter(logging.Formatter(FORMATO))
        manejador._cash = True  # type: ignore[attr-defined]
        raiz.addHandler(manejador)
    raiz.setLevel(logging.INFO)


def enmascarar_cuenta(numero: str | None) -> str:
    """Muestra solo los últimos 4 dígitos de un número de cuenta."""
    if not numero:
        return ""
    return f"****{numero[-4:]}"
