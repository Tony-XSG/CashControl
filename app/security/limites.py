"""Límite del tamaño del cuerpo de las peticiones (B10.8), antes de leer el formulario."""

from starlette.types import ASGIApp, Receive, Scope, Send

# Margen para los demás campos del formulario y los separadores de multipart.
MARGEN_BYTES = 1024 * 1024


class LimiteCuerpo:
    """Rechaza con 413 los cuerpos mayores al límite y con 411 los que no declaran tamaño."""

    def __init__(self, app: ASGIApp, maximo_bytes: int) -> None:
        self.app = app
        self.maximo = maximo_bytes + MARGEN_BYTES

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            await self.app(scope, receive, send)
            return
        encabezados = dict(scope.get("headers") or [])
        longitud = encabezados.get(b"content-length")
        if longitud is None:
            if encabezados.get(b"transfer-encoding"):
                await self._responder(send, 411, "Falta el tamaño de la petición.")
                return
        elif not longitud.isdigit() or int(longitud) > self.maximo:
            await self._responder(send, 413, "El archivo o la petición es demasiado grande.")
            return
        await self.app(scope, receive, send)

    @staticmethod
    async def _responder(send: Send, codigo: int, texto: str) -> None:
        cuerpo = texto.encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": codigo,
                "headers": [
                    (b"content-type", b"text/plain; charset=utf-8"),
                    (b"content-length", str(len(cuerpo)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": cuerpo})
