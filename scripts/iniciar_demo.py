"""Arranca la demostración en la nube (Render + Neon): migra, prepara los datos y sirve la web.

Uso: python -m scripts.iniciar_demo  (lo ejecuta render.yaml; ver docs/DEMO_NUBE.md)

Todo va en un solo proceso porque el plan gratuito de Render no tiene consola ni tareas previas
al despliegue. Solo corre con MODO_DEMO=true. No es la forma de desplegar producción: para eso
está docker/docker-compose.yml.
"""

import os
import sys

import certifi
from sqlalchemy.engine import make_url

PUERTO_RENDER = 10000
DOMINIO_NEON = ".neon.tech"


def ajustar_url(url: str) -> str:
    """Adapta la cadena que copia Neon.

    Usa el controlador psycopg, la conexión directa (las migraciones no deben pasar por el
    pooler) y verifica el certificado del servidor (B10.17).
    """
    partes = make_url(url.strip().replace("postgres://", "postgresql://", 1))
    if partes.get_backend_name() != "postgresql":
        raise ValueError("DATABASE_URL debe ser una cadena de PostgreSQL (la que copia Neon).")
    partes = partes.set(drivername="postgresql+psycopg")
    servidor = partes.host or ""
    if servidor.endswith(DOMINIO_NEON):
        nombre, _, resto = servidor.partition(".")
        partes = partes.set(host=f"{nombre.removesuffix('-pooler')}.{resto}")
        partes = partes.update_query_dict(
            {"sslmode": "verify-full", "sslrootcert": certifi.where()}
        )
    return partes.render_as_string(hide_password=False)


def preparar_entorno() -> str:
    """Fija las variables que dependen de Render. Devuelve la contraseña de la demostración."""
    if os.environ.get("MODO_DEMO", "").lower() != "true":
        raise ValueError("iniciar_demo solo corre con MODO_DEMO=true.")
    password = os.environ.get("DEMO_PASSWORD", "")
    if not password:
        raise ValueError("Falta DEMO_PASSWORD (contraseña de los usuarios de demostración).")
    if not os.environ.get("DATABASE_URL"):
        raise ValueError("Falta DATABASE_URL (la cadena de conexión de Neon).")
    os.environ["DATABASE_URL"] = ajustar_url(os.environ["DATABASE_URL"])
    if "ALLOWED_HOSTS" not in os.environ:
        propio = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "localhost")
        os.environ["ALLOWED_HOSTS"] = f"{propio},127.0.0.1"
    return password


def migrar() -> None:
    """Aplica las migraciones. Sin alembic.ini para no cambiar la configuración de logs."""
    from alembic import command
    from alembic.config import Config

    configuracion = Config()
    configuracion.set_main_option("script_location", "migrations")
    command.upgrade(configuracion, "head")


def main() -> int:
    """Punto de entrada. Devuelve el código de salida."""
    try:
        password = preparar_entorno()
    except ValueError as error:
        print(f"No se inició la demostración: {error}", file=sys.stderr)
        return 2
    # Se importan aquí: app.config lee las variables que se acaban de fijar.
    import uvicorn

    from app.db import FabricaSesion
    from app.services.usuarios_service import ErrorValidacion
    from scripts.preparar_demo import preparar

    migrar()
    try:
        resumen = preparar(FabricaSesion, password)
    except ErrorValidacion as error:
        print(f"DEMO_PASSWORD no cumple la política: {error}", file=sys.stderr)
        return 2
    if resumen is None:
        print("La base ya estaba preparada; se conserva como está.", flush=True)
    else:
        print(
            f"Demostración lista: {resumen.registros} registros inventados y "
            f"{resumen.cierres} cierres.",
            flush=True,
        )
    # Render es el único que llega a este puerto, por eso se confía en sus X-Forwarded-*.
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", PUERTO_RENDER)),
        proxy_headers=True,
        forwarded_allow_ips="*",
        server_header=False,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
