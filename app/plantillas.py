"""Motor de plantillas Jinja2 con autoescape y contexto común (barra según permisos)."""

from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import Request
from fastapi.templating import Jinja2Templates
from jinja2 import Environment, FileSystemLoader
from starlette.responses import Response

from app.config import obtener_configuracion
from app.security.permisos import Contexto
from app.services.auditoria_service import etiqueta_accion
from app.services.normalizacion import formatear_monto

DIRECTORIO = Path(__file__).resolve().parent / "templates"

# Enlaces de la barra superior: (texto, ruta, permiso). Solo rutas que ya existen.
ENLACES: tuple[tuple[str, str, str], ...] = (
    ("Tablero", "/", "registros.ver"),
    ("Registros", "/registros", "registros.ver"),
    ("Cierre de bancos", "/cierres", "cierres.ver"),
    ("Prima por aprobar", "/solicitudes-prima", "prima.aprobar"),
    ("Cargas", "/cargas", "cargas.diaria"),
    ("Catálogos", "/catalogos", "catalogos.editar"),
    ("Usuarios", "/usuarios", "usuarios.administrar"),
    ("Auditoría", "/auditoria", "auditoria.ver_global"),
    ("Mi cuenta", "/cuenta", "cuenta.propia"),
)

_entorno = Environment(loader=FileSystemLoader(DIRECTORIO), autoescape=True)
plantillas = Jinja2Templates(env=_entorno)


def hora_local(valor: datetime | None, formato: str = "%Y-%m-%d %H:%M") -> str:
    """Muestra una fecha y hora UTC en la zona APP_TIMEZONE."""
    if valor is None:
        return ""
    zona = ZoneInfo(obtener_configuracion().APP_TIMEZONE)
    return valor.astimezone(zona).strftime(formato)


_entorno.filters["hora_local"] = hora_local
_entorno.filters["monto"] = formatear_monto
_entorno.filters["accion"] = etiqueta_accion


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
        "modo_demo": obtener_configuracion().MODO_DEMO,
        **(datos or {}),
    }
    return plantillas.TemplateResponse(request, nombre, valores, status_code=status_code)
