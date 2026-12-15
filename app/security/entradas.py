"""Validación común de texto de entrada (B10.7)."""

import unicodedata
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ValidationError


def tiene_caracteres_control(texto: str) -> bool:
    """Indica si el texto trae caracteres de control (salvo salto de línea y tabulador)."""
    return any(unicodedata.category(c) == "Cc" and c not in "\n\t" for c in texto)


def limpiar_texto(texto: str, maximo: int, minimo: int = 0, nombre: str = "El campo") -> str:
    """Recorta el texto y valida longitud y caracteres. Lanza ValueError con mensaje en español."""
    limpio = texto.strip()
    if tiene_caracteres_control(limpio):
        raise ValueError(f"{nombre} contiene caracteres no permitidos.")
    if len(limpio) < minimo:
        raise ValueError(f"{nombre} debe tener al menos {minimo} caracteres.")
    if len(limpio) > maximo:
        raise ValueError(f"{nombre} admite como máximo {maximo} caracteres.")
    return limpio


def validar_formulario[T: BaseModel](
    modelo: type[T], datos: dict[str, object]
) -> tuple[T | None, dict[str, str]]:
    """Valida un formulario con Pydantic. Devuelve (objeto, {}) o (None, errores por campo)."""
    try:
        return modelo.model_validate(datos), {}
    except ValidationError as error:
        errores: dict[str, str] = {}
        for detalle in error.errors(include_url=False, include_input=False):
            campo = str(detalle["loc"][0]) if detalle["loc"] else "general"
            errores.setdefault(campo, _mensaje(detalle))
        return None, errores


def _mensaje(detalle: Any) -> str:
    """Traduce un error de Pydantic a un mensaje en español."""
    tipo = detalle["type"]
    contexto = detalle.get("ctx") or {}
    if tipo == "string_too_long":
        return f"Admite como máximo {contexto.get('max_length')} caracteres."
    if tipo == "string_too_short":
        return f"Debe tener al menos {contexto.get('min_length')} caracteres."
    if tipo == "missing":
        return "Este campo es obligatorio."
    if tipo == "value_error":
        return str(contexto.get("error", "Valor inválido."))
    return "Valor inválido."


def sin_control(valor: str) -> str:
    """Validador para Pydantic: recorta y rechaza caracteres de control."""
    if tiene_caracteres_control(valor):
        raise ValueError("Contiene caracteres no permitidos.")
    return valor.strip()


TextoLimpio = Annotated[str, AfterValidator(sin_control)]
