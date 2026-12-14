"""Alta de usuarios y script crear_admin."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models.auditoria import Auditoria
from app.models.usuarios import Usuario
from app.security import passwords
from app.services.usuarios_service import DatosUsuario, ErrorValidacion, crear_usuario
from scripts import crear_admin
from seeds.roles_permisos import sembrar_roles_permisos

PASSWORD = "tesoreria-2026-cash"


def _datos(**cambios: object) -> DatosUsuario:
    base = {
        "username": " Ana.Perez ",
        "nombre_completo": "Ana  Pérez",
        "email": "Ana@Ejemplo.com",
        "password": PASSWORD,
        "rol_codigo": "admin_bancos",
        "debe_cambiar_password": False,
    }
    base.update(cambios)
    return DatosUsuario(**base)  # type: ignore[arg-type]


def test_crea_usuario_normalizado_y_auditado(sesion: Session) -> None:
    """Se guarda en minúsculas, con hash Argon2id y fila USUARIO_CREAR sin la contraseña."""
    sembrar_roles_permisos(sesion)
    usuario = crear_usuario(sesion, _datos())
    sesion.commit()
    assert (usuario.username, usuario.email) == ("ana.perez", "ana@ejemplo.com")
    assert usuario.nombre_completo == "Ana Pérez"
    assert usuario.debe_cambiar_password is False
    assert passwords.verificar(usuario.password_hash, PASSWORD)
    fila = sesion.scalar(select(Auditoria).where(Auditoria.accion == "USUARIO_CREAR"))
    assert fila is not None and fila.entidad_id == usuario.id
    assert PASSWORD not in (fila.despues or "") and "password" not in (fila.despues or "")


def test_rechaza_duplicados_y_datos_invalidos(sesion: Session) -> None:
    """Usuario o correo repetidos, formato inválido y contraseña débil se rechazan."""
    sembrar_roles_permisos(sesion)
    crear_usuario(sesion, _datos())
    sesion.commit()
    with pytest.raises(ErrorValidacion) as error:
        crear_usuario(sesion, _datos(email="ANA@ejemplo.com"))
    assert "Ese usuario ya existe." in error.value.errores
    assert "Ese correo ya está registrado." in error.value.errores
    with pytest.raises(ErrorValidacion):
        crear_usuario(sesion, _datos(username="a!", email="otro@x.com", password="corta"))


def test_script_crear_admin(
    fabrica_sesion: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    """El script pide datos, siembra roles si faltan y crea el administrador."""
    respuestas = iter(["admin.bancos", "Admin Bancos", "admin@ejemplo.com"])
    monkeypatch.setattr("builtins.input", lambda _texto: next(respuestas))
    monkeypatch.setattr(crear_admin.getpass, "getpass", lambda _texto: PASSWORD)
    monkeypatch.setattr(crear_admin, "FabricaSesion", fabrica_sesion)
    assert crear_admin.main() == 0
    with fabrica_sesion() as sesion:
        usuario = sesion.scalar(select(Usuario))
        assert usuario.username == "admin.bancos"
        assert usuario.rol.codigo == "admin_bancos"
        assert usuario.debe_cambiar_password is False


def test_script_crear_admin_rechaza_contrasena_debil(
    fabrica_sesion: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Con una contraseña que no cumple B10.1 no se crea nada."""
    respuestas = iter(["admin", "Admin", "admin@ejemplo.com"])
    monkeypatch.setattr("builtins.input", lambda _texto: next(respuestas))
    monkeypatch.setattr(crear_admin.getpass, "getpass", lambda _texto: "corta1")
    monkeypatch.setattr(crear_admin, "FabricaSesion", fabrica_sesion)
    assert crear_admin.main() == 1
    assert "al menos 12" in capsys.readouterr().err
    with fabrica_sesion() as sesion:
        assert sesion.scalar(select(Usuario)) is None
