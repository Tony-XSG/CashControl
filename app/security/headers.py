"""Encabezados de seguridad en todas las respuestas (B10.6)."""

from collections.abc import Awaitable, Callable

from starlette.requests import Request
from starlette.responses import Response

CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self'",
        "form-action 'self'",
        "img-src 'self' data:",
        "frame-ancestors 'none'",
        "base-uri 'self'",
    ]
)


def encabezados_seguridad(es_produccion: bool) -> dict[str, str]:
    """Encabezados fijos para toda respuesta."""
    encabezados = {
        "Content-Security-Policy": CSP,
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "same-origin",
        "Permissions-Policy": "",
    }
    if es_produccion:
        encabezados["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return encabezados


def crear_middleware_encabezados(
    es_produccion: bool,
) -> Callable[[Request, Callable[[Request], Awaitable[Response]]], Awaitable[Response]]:
    """Middleware que agrega los encabezados y no-store a todo lo que no sea /static."""
    fijos = encabezados_seguridad(es_produccion)

    async def middleware(
        request: Request, siguiente: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        respuesta = await siguiente(request)
        respuesta.headers.update(fijos)
        if not request.url.path.startswith("/static/"):
            respuesta.headers["Cache-Control"] = "no-store"
        return respuesta

    return middleware
