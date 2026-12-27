"""Configuración de la aplicación leída del entorno y del archivo .env."""

from functools import lru_cache
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, ValidationError, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.services.referencias import ErrorReferencia, normalizar_sufijo

# Valor de ejemplo publicado en .env.example. En producción se rechaza.
SECRET_KEY_EJEMPLO = "cambia-esta-llave-por-una-aleatoria-de-32-bytes-o-mas"
LONGITUD_MINIMA_SECRET_KEY = 32


class Configuracion(BaseSettings):
    """Variables de configuración. Ningún secreto tiene valor por defecto en el código."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    ENTORNO: Literal["desarrollo", "produccion"] = "desarrollo"
    SECRET_KEY: str = ""
    DATABASE_URL: str = "sqlite:///./data/app.db"
    APP_TIMEZONE: str = "UTC"
    DIAS_COMENTARIO_OBLIGATORIO: int = Field(default=30, ge=0)
    DIAS_SEGUIMIENTO_MAX: int = Field(default=30, ge=0)
    SESION_INACTIVIDAD_MIN: int = Field(default=30, ge=1)
    MAX_UPLOAD_MB: int = Field(default=25, ge=1)
    ALLOWED_HOSTS: Annotated[list[str], NoDecode] = ["localhost", "127.0.0.1"]
    # Llave Fernet para cifrar respaldos (scripts/respaldar.py). Obligatoria en producción
    # solo para respaldar; la aplicación web no la usa.
    RESPALDO_CLAVE: str = ""
    # Cierre de bancos (Cambio 1): sufijo extraordinario por defecto y tamaño máximo de lote.
    SUFIJO_EXTRAORDINARIO: str = "EXT"
    CIERRE_MAX_LOTE: int = Field(default=5000, ge=1)
    # Muestra en todas las páginas el aviso de que es una demostración con datos inventados.
    MODO_DEMO: bool = False

    @field_validator("ALLOWED_HOSTS", mode="before")
    @classmethod
    def separar_hosts(cls, valor: object) -> object:
        """Acepta ALLOWED_HOSTS como texto separado por comas."""
        if isinstance(valor, str):
            return [h.strip() for h in valor.split(",") if h.strip()]
        return valor

    @field_validator("SUFIJO_EXTRAORDINARIO")
    @classmethod
    def validar_sufijo(cls, valor: str) -> str:
        """El sufijo por defecto debe poder formar parte de una referencia (EXT, EXT - 1)."""
        try:
            sufijo = normalizar_sufijo(valor)
        except ErrorReferencia as error:
            raise ValueError(str(error)) from error
        if not sufijo:
            raise ValueError("es obligatorio")
        return sufijo

    @field_validator("APP_TIMEZONE")
    @classmethod
    def validar_zona_horaria(cls, valor: str) -> str:
        """Verifica que la zona horaria exista en la base IANA."""
        try:
            ZoneInfo(valor)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError(f"zona horaria desconocida: {valor}") from error
        return valor

    @field_validator("SECRET_KEY")
    @classmethod
    def validar_secret_key(cls, valor: str, info: ValidationInfo) -> str:
        """Exige SECRET_KEY y, en producción, rechaza el valor de ejemplo."""
        llave = valor.strip()
        if not llave:
            raise ValueError("es obligatoria y está vacía")
        if len(llave) < LONGITUD_MINIMA_SECRET_KEY:
            raise ValueError(f"debe tener al menos {LONGITUD_MINIMA_SECRET_KEY} caracteres")
        if info.data.get("ENTORNO") == "produccion" and llave == SECRET_KEY_EJEMPLO:
            raise ValueError("no puede ser el valor de ejemplo en producción")
        return llave

    @property
    def es_produccion(self) -> bool:
        """Indica si la aplicación corre en producción."""
        return self.ENTORNO == "produccion"


def _resumir_errores(error: ValidationError) -> str:
    """Convierte los errores de validación en un mensaje legible sin mostrar valores."""
    lineas = []
    for detalle in error.errors(include_input=False, include_url=False):
        campo = ".".join(str(p) for p in detalle["loc"]) or "configuración"
        motivo = detalle["msg"].removeprefix("Value error, ")
        lineas.append(f"  - {campo}: {motivo}")
    return "\n".join(lineas)


@lru_cache
def obtener_configuracion() -> Configuracion:
    """Carga la configuración una sola vez. Si es inválida, detiene la aplicación."""
    try:
        return Configuracion()
    except ValidationError as error:
        mensaje = (
            "La aplicación no puede arrancar: la configuración es inválida.\n"
            f"{_resumir_errores(error)}\n"
            "Revisa tu archivo .env (usa .env.example como guía)."
        )
        raise SystemExit(mensaje) from None
