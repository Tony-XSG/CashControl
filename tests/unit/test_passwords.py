"""Hash Argon2id y política de contraseñas (B10.1)."""

from app.security import passwords


def test_hash_y_verificacion() -> None:
    """El hash es Argon2id y verifica solo la contraseña correcta."""
    valor = passwords.hashear("Contrasena segura 2026")
    assert valor.startswith("$argon2id$")
    assert passwords.verificar(valor, "Contrasena segura 2026")
    assert not passwords.verificar(valor, "otra cosa 2026")
    assert not passwords.verificar("no-es-un-hash", "x")
    assert not passwords.necesita_rehash(valor)


def test_politica_acepta_una_buena() -> None:
    """Una contraseña larga con letras y números pasa."""
    assert passwords.validar_politica("tesoreria-2026-cash", "ana.perez", "ana@x.com") == []


def test_politica_rechaza_cada_caso() -> None:
    """Corta, sin números, igual al usuario o al correo, y común."""
    assert passwords.validar_politica("abc123", "u", "u@x.com")
    assert passwords.validar_politica("solamenteletras", "u", "u@x.com")
    assert passwords.validar_politica("usuario12345", "usuario12345", "u@x.com")
    assert passwords.validar_politica("ana12345@x.com", "ana", "ana12345@x.com")
    comunes = passwords.validar_politica("TrustNo1", "u", "u@x.com")
    assert "La contraseña es demasiado común." in comunes


def test_lista_de_comunes_tiene_1000() -> None:
    """La lista incluida tiene 1000 contraseñas."""
    assert len(passwords._passwords_comunes()) == 1000
