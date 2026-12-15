"""Ayudas comunes para validar ediciones de registros (B8.2 a B8.6)."""

from typing import Any

from sqlalchemy.orm import Session

from app.models.catalogos import CatalogoBase
from app.models.movimientos import Movimiento
from app.security.entradas import limpiar_texto

MOTIVO_MIN = 10
MOTIVO_MAX = 300
MENSAJE_ELIMINADO = "El movimiento está eliminado"


class ErrorEdicion(ValueError):
    """Una o más reglas de negocio no se cumplen. Nada se guarda."""

    def __init__(self, errores: list[str] | str) -> None:
        self.errores = [errores] if isinstance(errores, str) else list(errores)
        super().__init__("; ".join(self.errores))


def texto_opcional(valor: str | None, maximo: int, nombre: str) -> str | None:
    """Recorta el texto; vacío pasa a None. Lanza ErrorEdicion si no es válido."""
    if valor is None:
        return None
    try:
        limpio = limpiar_texto(valor, maximo, nombre=nombre)
    except ValueError as error:
        raise ErrorEdicion(str(error)) from error
    return limpio or None


def motivo(valor: str | None) -> str:
    """Motivo obligatorio de 10 a 300 caracteres (B8.5, B8.6, C11)."""
    try:
        return limpiar_texto(valor or "", MOTIVO_MAX, MOTIVO_MIN, nombre="El motivo")
    except ValueError as error:
        raise ErrorEdicion(str(error)) from error


def valor_catalogo(
    db: Session,
    modelo: type[CatalogoBase],
    valor_id: int | None,
    actual: int | None,
    nombre: str,
) -> str | None:
    """Valida un valor de catálogo. Devuelve el error o None.

    Solo se aceptan valores activos; el valor que el registro ya tiene se conserva aunque se
    haya desactivado después.
    """
    if valor_id is None or valor_id == actual:
        return None
    fila = db.get(modelo, valor_id)
    if fila is None or not fila.activo:
        return f"{nombre}: elige un valor activo del catálogo."
    return None


def nombre_catalogo(db: Session, modelo: type[CatalogoBase], valor_id: int | None) -> str | None:
    """Valor de texto de un catálogo, para auditoría."""
    if valor_id is None:
        return None
    fila = db.get(modelo, valor_id)
    return fila.valor if fila else None


def no_eliminado(movimiento: Movimiento) -> None:
    """S13 y C9: no se modifica un movimiento eliminado."""
    if movimiento.eliminado:
        raise ErrorEdicion(MENSAJE_ELIMINADO)


def diferencias(antes: dict[str, Any], despues: dict[str, Any]) -> tuple[dict, dict]:  # type: ignore[type-arg]
    """Solo los campos que cambiaron (B13)."""
    claves = [k for k in despues if antes.get(k) != despues.get(k)]
    return {k: antes.get(k) for k in claves}, {k: despues[k] for k in claves}
