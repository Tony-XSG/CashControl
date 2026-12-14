"""Crea el primer administrador de bancos pidiendo los datos por terminal.

Uso: python -m scripts.crear_admin
La contraseña se pide sin eco y debe cumplir la política B10.1.
"""

import getpass
import sys

from app.db import FabricaSesion
from app.services.usuarios_service import DatosUsuario, ErrorValidacion, crear_usuario
from seeds.roles_permisos import ADMIN, sembrar_roles_permisos


def pedir_datos() -> DatosUsuario:
    """Pide los datos por terminal; la contraseña dos veces y sin eco."""
    username = input("Usuario (a-z, 0-9, . _ -): ")
    nombre = input("Nombre completo: ")
    email = input("Correo: ")
    password = getpass.getpass("Contraseña (mínimo 12, letras y números): ")
    if getpass.getpass("Repite la contraseña: ") != password:
        raise ErrorValidacion(["Las contraseñas no coinciden."])
    return DatosUsuario(
        username=username,
        nombre_completo=nombre,
        email=email,
        password=password,
        rol_codigo=ADMIN,
        debe_cambiar_password=False,
    )


def main() -> int:
    """Crea el administrador en una transacción. Devuelve el código de salida."""
    try:
        datos = pedir_datos()
        with FabricaSesion.begin() as sesion:
            sembrar_roles_permisos(sesion)
            usuario = crear_usuario(sesion, datos)
            nombre_usuario = usuario.username
    except ErrorValidacion as error:
        print("No se creó el administrador:", file=sys.stderr)
        for mensaje in error.errores:
            print(f"  - {mensaje}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelado.", file=sys.stderr)
        return 1
    print(f"Administrador {nombre_usuario} creado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
