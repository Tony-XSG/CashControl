"""Punto de entrada de la aplicación FastAPI."""

import logging
import secrets
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import PlainTextResponse, Response

from app import __version__
from app.config import obtener_configuracion
from app.logs import configurar_logs
from app.plantillas import render
from app.routers import (
    auditoria,
    auth,
    cargas,
    catalogos,
    cierres,
    cuenta,
    edicion,
    registros,
    solicitudes_prima,
    tablero,
    usuarios,
)
from app.security import ratelimit
from app.security.headers import crear_middleware_encabezados
from app.security.limites import LimiteCuerpo
from app.security.permisos import (
    RUTA_CAMBIO_PASSWORD,
    CambioPasswordPendiente,
    NoAutenticado,
    ruta_publica,
    verificar_rutas,
)

DIRECTORIO_APP = Path(__file__).resolve().parent
logger = logging.getLogger("app")

TITULOS_ERROR = {
    400: "Solicitud inválida",
    403: "Acceso denegado",
    404: "Página no encontrada",
    405: "Método no permitido",
    413: "Archivo demasiado grande",
    429: "Demasiadas peticiones",
    500: "Error interno",
}


def _redirigir(request: Request, destino: str) -> Response:
    """Redirige; con HTMX usa HX-Redirect para recargar la página completa."""
    if request.headers.get("HX-Request"):
        return Response(status_code=200, headers={"HX-Redirect": destino})
    return RedirectResponse(destino, status_code=303)


def _pagina_error(request: Request, codigo: int, detalle: str | None = None) -> Response:
    """Página de error genérica, sin detalles internos."""
    datos = {"codigo": codigo, "titulo": TITULOS_ERROR.get(codigo, "Error"), "detalle": detalle}
    plantilla = "errores/_error.html" if request.headers.get("HX-Request") else "errores/error.html"
    return render(request, plantilla, datos, status_code=codigo)


def registrar_manejadores(aplicacion: FastAPI) -> None:
    """Manejadores de errores: mensaje genérico al usuario y detalle solo en logs (B10.13)."""

    @aplicacion.exception_handler(NoAutenticado)
    async def no_autenticado(request: Request, _error: NoAutenticado) -> Response:
        return _redirigir(request, "/login")

    @aplicacion.exception_handler(CambioPasswordPendiente)
    async def cambio_pendiente(request: Request, _error: CambioPasswordPendiente) -> Response:
        return _redirigir(request, RUTA_CAMBIO_PASSWORD)

    @aplicacion.exception_handler(StarletteHTTPException)
    async def error_http(request: Request, error: StarletteHTTPException) -> Response:
        detalle = error.detail if error.status_code in (403, 429) else None
        return _pagina_error(request, error.status_code, detalle)

    @aplicacion.exception_handler(RequestValidationError)
    async def error_validacion(request: Request, _error: RequestValidationError) -> Response:
        return _pagina_error(request, 400)

    @aplicacion.exception_handler(Exception)
    async def error_interno(request: Request, error: Exception) -> Response:
        codigo = secrets.token_hex(4).upper()
        logger.error("Error %s en %s %s", codigo, request.method, request.url.path, exc_info=error)
        return _pagina_error(request, 500, f"Código de error: {codigo}")


def registrar_middlewares(
    aplicacion: FastAPI, es_produccion: bool, hosts: list[str], maximo_bytes: int
) -> None:
    """Tamaño del cuerpo, límite general por IP, encabezados de seguridad y hosts permitidos.
    Sin CORS."""
    aplicacion.add_middleware(LimiteCuerpo, maximo_bytes=maximo_bytes)

    @aplicacion.middleware("http")
    async def limite_general(request: Request, siguiente):  # type: ignore[no-untyped-def]
        ip = request.client.host if request.client else "desconocida"
        if not request.url.path.startswith("/static/") and not (
            ratelimit.limite_general_ip.permitir(ip)
        ):
            return PlainTextResponse("Demasiadas peticiones. Espera un minuto.", status_code=429)
        return await siguiente(request)

    aplicacion.middleware("http")(crear_middleware_encabezados(es_produccion))
    aplicacion.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)


def crear_aplicacion() -> FastAPI:
    """Construye la aplicación. Falla con mensaje claro si la configuración es inválida."""
    configuracion = obtener_configuracion()
    configurar_logs()
    aplicacion = FastAPI(
        title="Sistema de Seguimiento de Cash (Bancos)",
        version=__version__,
        debug=False,
        # Sin documentación interactiva: sus recursos vienen de un CDN (ver DECISIONES).
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    aplicacion.mount("/static", StaticFiles(directory=DIRECTORIO_APP / "static"), name="static")

    @aplicacion.get("/salud", dependencies=[Depends(ruta_publica())])
    def salud() -> dict[str, str]:
        """Indica que la aplicación está en marcha."""
        return {"estado": "ok"}

    for modulo in (
        auth,
        tablero,
        registros,
        edicion,
        cargas,
        catalogos,
        cierres,
        solicitudes_prima,
        cuenta,
        usuarios,
        auditoria,
    ):
        aplicacion.include_router(modulo.router)
    registrar_manejadores(aplicacion)
    registrar_middlewares(
        aplicacion,
        configuracion.es_produccion,
        configuracion.ALLOWED_HOSTS,
        configuracion.MAX_UPLOAD_MB * 1024 * 1024,
    )
    verificar_rutas(aplicacion)
    return aplicacion


app = crear_aplicacion()
