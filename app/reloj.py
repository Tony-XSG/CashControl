"""Reloj inyectable (B15): toda la aplicación pide la hora aquí y las pruebas la fijan."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

_fijado: datetime | None = None


def ahora() -> datetime:
    """Instante actual en UTC con zona horaria, o el fijado por las pruebas."""
    return _fijado if _fijado is not None else datetime.now(UTC)


def hoy() -> date:
    """Fecha de hoy en la zona APP_TIMEZONE."""
    from app.config import obtener_configuracion

    zona = ZoneInfo(obtener_configuracion().APP_TIMEZONE)
    return ahora().astimezone(zona).date()


def fijar(instante: datetime | None) -> None:
    """Fija el reloj (solo pruebas). None vuelve a la hora real."""
    global _fijado
    if instante is not None and instante.tzinfo is None:
        raise ValueError("El instante fijado debe llevar zona horaria.")
    _fijado = instante
