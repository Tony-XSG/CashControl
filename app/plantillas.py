"""Motor de plantillas Jinja2 con autoescape y contexto común (barra según permisos)."""

from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.templating import Jinja2Templates
from jinja2 import Environment, FileSystemLoader
from starlette.responses import Response

from app.security.permisos import Contexto

DIRECTORIO = Path(__file__).resolve().parent / "templates"

# Enlaces de la barra superior: (texto, ruta, permiso). Solo rutas que ya existen.
# TODO fases siguientes: Registros, Cargas, Catálogos y Auditoría.
ENLACES: tuple[tuple[str, str, str], ...] = (
    ("Inicio", "/", "registros.ver"),
    ("Usuarios", "/usuarios", "usuarios.administrar"),
    ("Mi cuenta", "/cuenta", "cuenta.propia"),
)

_entorno = Environment(loader=FileSystemLoader(DIRECTORIO), autoescape=True)
plantillas = Jinja2Templates(env=_entorno)


def enlaces_para(contexto: Contexto | None) -> list[tuple[str, str]]:
    """Enlaces que el usuario puede usar."""
    if contexto is None or contexto.usuario.debe_cambiar_password:
        return []
    return [(texto, ruta) for texto, ruta, permiso in ENLACES if contexto.puede(permiso)]


def render(
    request: Request,
    nombre: str,
    datos: dict[str, Any] | None = None,
    status_code: int = 200,
    csrf: str | None = None,
) -> Response:
    """Renderiza una plantilla con usuario, enlaces y token CSRF."""
    contexto: Contexto | None = getattr(request.state, "contexto", None)
    token = csrf or (contexto.sesion.csrf_token if contexto else "")
    valores = {
        "ctx": contexto,
        "enlaces": enlaces_para(contexto),
        "csrf": token,
        "ruta_actual": request.url.path,
        **(datos or {}),
    }
    return plantillas.TemplateResponse(request, nombre, valores, status_code=status_code)
