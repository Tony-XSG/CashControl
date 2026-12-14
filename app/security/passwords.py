"""Hash de contraseñas con Argon2id y política de contraseñas (B10.1)."""

from functools import lru_cache
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

LONGITUD_MINIMA = 12
RUTA_COMUNES = Path(__file__).resolve().parents[2] / "seeds" / "passwords_comunes.txt"

# Parámetros por defecto de argon2-cffi (Argon2id).
_hasher = PasswordHasher()


def hashear(password: str) -> str:
    """Devuelve el hash Argon2id de la contraseña."""
    return _hasher.hash(password)


def verificar(password_hash: str, password: str) -> bool:
    """Indica si la contraseña coincide con el hash. Nunca lanza por un hash inválido."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def necesita_rehash(password_hash: str) -> bool:
    """Indica si el hash se creó con parámetros distintos de los actuales."""
    return _hasher.check_needs_rehash(password_hash)


@lru_cache
def _passwords_comunes() -> frozenset[str]:
    """Carga la lista de contraseñas comunes en minúsculas."""
    lineas = RUTA_COMUNES.read_text(encoding="utf-8").splitlines()
    return frozenset(
        linea.strip().lower() for linea in lineas if linea.strip() and not linea.startswith("#")
    )


def validar_politica(password: str, username: str, email: str) -> list[str]:
    """Devuelve la lista de incumplimientos de la política. Vacía si es válida."""
    errores: list[str] = []
    if len(password) < LONGITUD_MINIMA:
        errores.append(f"La contraseña debe tener al menos {LONGITUD_MINIMA} caracteres.")
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        errores.append("La contraseña debe tener letras y números.")
    minuscula = password.lower()
    if minuscula in {username.strip().lower(), email.strip().lower()}:
        errores.append("La contraseña debe ser distinta del usuario y del correo.")
    if minuscula in _passwords_comunes():
        errores.append("La contraseña es demasiado común.")
    return errores
