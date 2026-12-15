"""Pantalla de usuarios: alta, edición, desactivación, restablecimiento y auditoría."""

import re

from sqlalchemy import func, select

from app.models.auditoria import Auditoria
from app.models.usuarios import Usuario
from tests.conftest import PASSWORD_PRUEBA


def _contar(web, accion: str) -> int:
    with web.fabrica() as s:
        consulta = select(func.count()).select_from(Auditoria).where(Auditoria.accion == accion)
        return s.scalar(consulta)


def _usuario(web, username: str) -> Usuario | None:
    with web.fabrica() as s:
        return s.scalar(select(Usuario).where(Usuario.username == username))


def _admin(web):  # type: ignore[no-untyped-def]
    cliente = web.con_sesion("admin_bancos")
    return cliente, web.token_sesion(cliente)


def test_crear_usuario_muestra_temporal_una_vez_y_obliga_cambio(web) -> None:
    """El alta genera contraseña temporal, la muestra y fuerza el cambio al entrar."""
    cliente, token = _admin(web)
    datos = {
        "csrf_token": token,
        "username": "nuevo.analista",
        "nombre_completo": "Nuevo Analista",
        "email": "nuevo@ejemplo.com",
        "rol": "analista",
        "mi_password": PASSWORD_PRUEBA,
    }
    respuesta = cliente.post("/usuarios/nuevo", data=datos)
    assert respuesta.status_code == 200
    temporal = re.search(r"<code>([A-Za-z0-9]{16})</code>", respuesta.text).group(1)
    nuevo = _usuario(web, "nuevo.analista")
    assert nuevo.debe_cambiar_password and nuevo.rol_id == 2
    entrada = web.login(web.cliente(), "nuevo.analista", temporal)
    assert entrada.headers["location"] == "/cuenta/password"
    assert _contar(web, "USUARIO_CREAR") == 4  # 3 del fixture y este.


def test_crear_exige_la_contrasena_del_administrador(web) -> None:
    """B10.14: sin la contraseña correcta del administrador no se crea."""
    cliente, token = _admin(web)
    datos = {
        "csrf_token": token,
        "username": "otro",
        "nombre_completo": "Otro",
        "email": "otro@ejemplo.com",
        "rol": "lectura",
        "mi_password": "equivocada-123",
    }
    respuesta = cliente.post("/usuarios/nuevo", data=datos)
    assert respuesta.status_code == 400
    assert "Tu contraseña no es correcta." in respuesta.text
    assert _usuario(web, "otro") is None


def test_editar_audita_antes_y_despues(web) -> None:
    """Editar guarda solo lo que cambió en USUARIO_EDITAR."""
    cliente, token = _admin(web)
    datos = {
        "csrf_token": token,
        "nombre_completo": "Lectura Renombrado",
        "email": "lectura@ejemplo.com",
        "rol": "analista",
    }
    assert cliente.post("/usuarios/3", data=datos).status_code == 303
    with web.fabrica() as s:
        fila = s.scalar(select(Auditoria).where(Auditoria.accion == "USUARIO_EDITAR"))
    assert '"rol": "analista"' in fila.despues and "email" not in fila.despues


def test_ultimo_administrador_no_se_desactiva_ni_cambia_de_rol(web) -> None:
    """Con un solo administrador activo, no puede desactivarse ni perder el rol."""
    cliente, token = _admin(web)
    estado = cliente.post(
        "/usuarios/1/estado", data={"csrf_token": token, "mi_password": PASSWORD_PRUEBA}
    )
    assert estado.status_code == 400
    assert "último administrador activo" in estado.text
    rol = cliente.post(
        "/usuarios/1",
        data={
            "csrf_token": token,
            "nombre_completo": "Admin",
            "email": "admin_bancos@ejemplo.com",
            "rol": "lectura",
        },
    )
    assert rol.status_code == 400
    assert _usuario(web, "u.admin_bancos").activo


def test_con_dos_administradores_si_se_puede_desactivar_uno(web) -> None:
    """Si hay otro administrador activo, se permite."""
    cliente, token = _admin(web)
    cliente.post(
        "/usuarios/2",
        data={
            "csrf_token": token,
            "nombre_completo": "Usuario analista",
            "email": "analista@ejemplo.com",
            "rol": "admin_bancos",
        },
    )
    respuesta = cliente.post(
        "/usuarios/2/estado", data={"csrf_token": token, "mi_password": PASSWORD_PRUEBA}
    )
    assert respuesta.status_code == 303
    assert not _usuario(web, "u.analista").activo
    assert _contar(web, "USUARIO_DESACTIVAR") == 1


def test_restablecer_password(web) -> None:
    """Restablecer da una temporal, fuerza el cambio, quita el bloqueo y audita."""
    cliente, token = _admin(web)
    respuesta = cliente.post(
        "/usuarios/3/password", data={"csrf_token": token, "mi_password": PASSWORD_PRUEBA}
    )
    temporal = re.search(r"<code>([A-Za-z0-9]{16})</code>", respuesta.text).group(1)
    assert _usuario(web, "u.lectura").debe_cambiar_password
    assert web.login(web.cliente(), "u.lectura", temporal).status_code == 303
    assert _contar(web, "USUARIO_RESET_PASSWORD") == 1


def test_no_existe_ruta_para_borrar_usuarios(web) -> None:
    """Los usuarios no se borran."""
    cliente, token = _admin(web)
    respuesta = cliente.delete("/usuarios/3", headers={"X-CSRF-Token": token})
    assert respuesta.status_code == 405
