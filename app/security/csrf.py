"""Protección CSRF (B10.5): token por sesión en encabezado X-CSRF-Token o campo oculto."""

import hmac
import secrets

from fastapi import HTTPException, Request

CAMPO = "csrf_token"
ENCABEZADO = "X-CSRF-Token"
COOKIE_PREVIA = "csrf_previo"
METODOS_INSEGUROS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


async def token_enviado(request: Request) -> str | None:
    """Token que trae la petición: encabezado o campo oculto del formulario."""
    encabezado = request.headers.get(ENCABEZADO)
    if encabezado:
        return encabezado
    tipo = request.headers.get("content-type", "")
    if tipo.startswith(("application/x-www-form-urlencoded", "multipart/form-data")):
        formulario = await request.form()
        valor = formulario.get(CAMPO)
        return valor if isinstance(valor, str) else None
    return None


def coinciden(esperado: str | None, recibido: str | None) -> bool:
    """Compara en tiempo constante."""
    if not esperado or not recibido:
        return False
    return hmac.compare_digest(esperado.encode(), recibido.encode())


async def exigir(request: Request, esperado: str | None) -> None:
    """En métodos que modifican, exige el token. Si falta o no coincide: 403."""
    if request.method not in METODOS_INSEGUROS:
        return
    if not coinciden(esperado, await token_enviado(request)):
        raise HTTPException(status_code=403, detail="Token CSRF inválido o ausente.")


def nuevo_token_previo() -> str:
    """Token para formularios sin sesión (inicio de sesión), guardado en cookie."""
    return secrets.token_urlsafe(32)
