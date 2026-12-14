"""Punto de entrada de la aplicación FastAPI."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.config import obtener_configuracion

DIRECTORIO_APP = Path(__file__).resolve().parent


def crear_aplicacion() -> FastAPI:
    """Construye la aplicación. Falla con mensaje claro si la configuración es inválida."""
    obtener_configuracion()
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

    @aplicacion.get("/salud")
    def salud() -> dict[str, str]:
        """Indica que la aplicación está en marcha."""
        return {"estado": "ok"}

    # TODO fase 3: middlewares de seguridad (B10), TrustedHostMiddleware y routers.
    return aplicacion


app = crear_aplicacion()
