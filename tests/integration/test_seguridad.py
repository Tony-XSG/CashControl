"""P19 y B10.1 a B10.4: sesión, bloqueo, CSRF, encabezados y HTML sin código en línea."""

import re
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from argon2 import PasswordHasher
from sqlalchemy import func, select

from app import reloj
from app.models.auditoria import Auditoria
from app.models.usuarios import Sesion, Usuario
from app.security import ratelimit, sessions
from app.services import auth_service, usuarios_service
from tests.conftest import PASSWORD_PRUEBA

MENSAJE = "Usuario o contraseña incorrectos."


def _usuario(web, username: str) -> Usuario:
    with web.fabrica() as s:
        return s.scalar(select(Usuario).where(Usuario.username == username))


def _contar(web, accion: str) -> int:
    with web.fabrica() as s:
        consulta = select(func.count()).select_from(Auditoria).where(Auditoria.accion == accion)
        return s.scalar(consulta)


# --- Inicio de sesión (B10.2) -------------------------------------------------------


def test_login_correcto_crea_cookie_segura_y_audita(web) -> None:
    """Cookie sid HttpOnly y SameSite Strict; sin Secure fuera de producción; LOGIN_OK."""
    cliente = web.cliente()
    respuesta = web.login(cliente, "u.analista")
    assert respuesta.status_code == 303 and respuesta.headers["location"] == "/"
    cookie = next(c for c in respuesta.headers.get_list("set-cookie") if c.startswith("sid="))
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Secure" not in cookie
    assert _contar(web, "LOGIN_OK") == 1
    with web.fabrica() as s:
        guardada = s.scalar(select(Sesion))
    token = cliente.cookies.get("sid")
    assert guardada.id == sessions.hash_token(token) and guardada.id != token


def test_cookie_secure_en_produccion(monkeypatch: pytest.MonkeyPatch) -> None:
    """Con ENTORNO=produccion la cookie lleva Secure."""
    from starlette.responses import Response

    monkeypatch.setattr(
        sessions, "obtener_configuracion", lambda: SimpleNamespace(es_produccion=True)
    )
    respuesta = Response()
    sessions.poner_cookie(respuesta, "sid", "valor")
    assert "Secure" in respuesta.headers["set-cookie"]


def test_mensaje_unico_para_usuario_inexistente_y_contrasena_mala(web) -> None:
    """No se revela si el usuario existe."""
    cliente = web.cliente()
    inexistente = web.login(cliente, "nadie", "Cualquier-cosa-123")
    mala = web.login(cliente, "u.analista", "Incorrecta-123456")
    assert inexistente.status_code == mala.status_code == 401
    assert MENSAJE in inexistente.text and MENSAJE in mala.text
    assert _contar(web, "LOGIN_FAIL") == 2


def test_bloqueo_tras_cinco_fallos_y_desbloqueo_a_los_15_minutos(web) -> None:
    """Al quinto fallo se bloquea 15 minutos, aun con la contraseña correcta."""
    inicio = reloj.ahora()
    reloj.fijar(inicio)
    cliente = web.cliente()
    for _ in range(5):
        assert web.login(cliente, "u.lectura", "Incorrecta-123456").status_code == 401
    assert _usuario(web, "u.lectura").bloqueado_hasta is not None
    bloqueado = web.login(cliente, "u.lectura")
    assert bloqueado.status_code == 401 and MENSAJE in bloqueado.text
    reloj.fijar(inicio + timedelta(minutes=16))
    assert web.login(cliente, "u.lectura").status_code == 303


def test_limite_de_10_intentos_por_minuto_por_ip(web) -> None:
    """El intento 11 dentro del minuto recibe 429."""
    cliente = web.cliente()
    codigos = [web.login(cliente, "nadie", "x").status_code for _ in range(11)]
    assert codigos[:10] == [401] * 10
    assert codigos[10] == 429


def test_rehash_al_cambiar_parametros(web) -> None:
    """Si el hash usa otros parámetros, se rehashea al iniciar sesión."""
    with web.fabrica.begin() as s:
        usuario = s.scalar(select(Usuario).where(Usuario.username == "u.lectura"))
        usuario.password_hash = PasswordHasher(time_cost=1).hash(PASSWORD_PRUEBA)
        viejo = usuario.password_hash
    assert web.login(web.cliente(), "u.lectura").status_code == 303
    assert _usuario(web, "u.lectura").password_hash != viejo


def test_usuario_inactivo_no_entra(web) -> None:
    """Un usuario desactivado recibe el mismo mensaje."""
    with web.fabrica.begin() as s:
        s.scalar(select(Usuario).where(Usuario.username == "u.lectura")).activo = False
    respuesta = web.login(web.cliente(), "u.lectura")
    assert respuesta.status_code == 401 and MENSAJE in respuesta.text


def test_login_sin_token_previo_se_rechaza(web) -> None:
    """El formulario de inicio de sesión también exige CSRF."""
    respuesta = web.cliente().post(
        "/login", data={"username": "u.analista", "password": PASSWORD_PRUEBA}
    )
    assert respuesta.status_code == 403


# --- Primer ingreso y cambio de contraseña (B10.1, B10.3) ---------------------------


def _forzar_cambio(web, username: str) -> None:
    with web.fabrica.begin() as s:
        s.scalar(select(Usuario).where(Usuario.username == username)).debe_cambiar_password = True


def test_cambio_obligatorio_bloquea_todo_lo_demas(web) -> None:
    """Con debe_cambiar_password solo se permite la pantalla de cambio."""
    _forzar_cambio(web, "u.admin_bancos")
    cliente = web.cliente()
    respuesta = web.login(cliente, "u.admin_bancos")
    assert respuesta.headers["location"] == "/cuenta/password"
    for ruta in ("/", "/usuarios", "/cuenta"):
        assert cliente.get(ruta).headers["location"] == "/cuenta/password"
    assert cliente.get("/cuenta/password").status_code == 200


def test_cambio_de_password_aplica_politica_y_revoca_sesiones(web) -> None:
    """La política se valida; al cambiar se revocan las demás sesiones y se audita."""
    otro = web.con_sesion("analista")
    cliente = web.con_sesion("analista")
    token = web.token_sesion(cliente)
    datos = {"actual": PASSWORD_PRUEBA, "csrf_token": token}
    for invalida in ("corta1", "solamenteletrassinnumeros", "u.analista"):
        respuesta = cliente.post(
            "/cuenta/password", data={**datos, "nueva": invalida, "confirmacion": invalida}
        )
        assert respuesta.status_code == 400
    nueva = "otra-clave-segura-2027"
    respuesta = cliente.post(
        "/cuenta/password", data={**datos, "nueva": nueva, "confirmacion": nueva}
    )
    assert respuesta.status_code == 303
    assert cliente.get("/cuenta").status_code == 200  # Sesión nueva para quien cambió.
    assert otro.get("/cuenta").headers["location"] == "/login"
    assert _contar(web, "PASSWORD_CAMBIO") == 1
    assert web.login(web.cliente(), "u.analista", nueva).status_code == 303


# --- Sesiones (B10.4) ---------------------------------------------------------------


def test_caducidad_por_inactividad(web) -> None:
    """A los 30 minutos sin uso la sesión caduca."""
    inicio = reloj.ahora()
    reloj.fijar(inicio)
    cliente = web.con_sesion("lectura")
    reloj.fijar(inicio + timedelta(minutes=29))
    assert cliente.get("/cuenta").status_code == 200
    reloj.fijar(inicio + timedelta(minutes=29 + 31))
    assert cliente.get("/cuenta").headers["location"] == "/login"


def test_vigencia_absoluta_de_12_horas(web) -> None:
    """Aunque se use seguido, la sesión vence a las 12 horas."""
    inicio = reloj.ahora()
    reloj.fijar(inicio)
    cliente = web.con_sesion("lectura")
    for minutos in range(20, 12 * 60, 20):
        reloj.fijar(inicio + timedelta(minutes=minutos))
        assert cliente.get("/cuenta").status_code == 200
    reloj.fijar(inicio + timedelta(hours=12, minutes=1))
    assert cliente.get("/cuenta").headers["location"] == "/login"


def test_nueva_sesion_al_iniciar(web) -> None:
    """Iniciar sesión de nuevo revoca la sesión anterior del mismo navegador."""
    cliente = web.con_sesion("lectura")
    anterior = cliente.cookies.get("sid")
    cliente.cookies.set("csrf_previo", "previo-de-prueba")
    datos = {"username": "u.lectura", "password": PASSWORD_PRUEBA, "csrf_token": "previo-de-prueba"}
    assert cliente.post("/login", data=datos).status_code == 303
    assert cliente.cookies.get("sid") != anterior
    with web.fabrica() as s:
        sesion = s.get(Sesion, sessions.hash_token(anterior))
    assert sesion.revocada


def test_desactivar_usuario_revoca_sus_sesiones(web) -> None:
    """Al desactivar a un usuario, su sesión deja de servir."""
    victima = web.con_sesion("lectura")
    admin = web.con_sesion("admin_bancos")
    token = web.token_sesion(admin)
    respuesta = admin.post(
        "/usuarios/3/estado", data={"csrf_token": token, "mi_password": PASSWORD_PRUEBA}
    )
    assert respuesta.status_code == 303
    assert victima.get("/cuenta").headers["location"] == "/login"


def test_mi_cuenta_lista_y_cierra_sesiones(web) -> None:
    """Mi cuenta muestra las sesiones y permite cerrar otra."""
    otro = web.con_sesion("lectura")
    cliente = web.con_sesion("lectura")
    html = cliente.get("/cuenta").text
    ids = re.findall(r'action="/cuenta/sesiones/([0-9a-f]{64})/cerrar"', html)
    assert len(ids) == 2
    otra = sessions.hash_token(otro.cookies.get("sid"))
    respuesta = cliente.post(
        f"/cuenta/sesiones/{otra}/cerrar", data={"csrf_token": web.token_sesion(cliente)}
    )
    assert respuesta.status_code == 303
    assert otro.get("/cuenta").headers["location"] == "/login"
    assert cliente.get("/cuenta").status_code == 200


# --- CSRF (B10.5) -------------------------------------------------------------------


def test_csrf_ausente_o_incorrecto_da_403(web) -> None:
    """POST sin token o con token ajeno: 403. Con encabezado X-CSRF-Token: pasa."""
    cliente = web.con_sesion("admin_bancos")
    assert cliente.post("/usuarios/3/sesiones").status_code == 403
    malo = cliente.post("/usuarios/3/sesiones", headers={"X-CSRF-Token": "falso"})
    assert malo.status_code == 403
    token = web.token_sesion(cliente)
    bueno = cliente.post("/usuarios/3/sesiones", headers={"X-CSRF-Token": token})
    assert bueno.status_code == 303


# --- Encabezados y HTML (B10.6, B10.12, B10.13) ---------------------------------------


def test_encabezados_de_seguridad(web) -> None:
    """CSP y demás encabezados en todas las respuestas; no-store en páginas."""
    cliente = web.con_sesion("lectura")
    for ruta in ("/login", "/cuenta", "/noexiste"):
        h = cliente.get(ruta).headers
        csp = h["content-security-policy"]
        for directiva in (
            "default-src 'self'",
            "script-src 'self'",
            "style-src 'self'",
            "form-action 'self'",
            "img-src 'self' data:",
            "frame-ancestors 'none'",
            "base-uri 'self'",
        ):
            assert directiva in csp
        assert h["x-content-type-options"] == "nosniff"
        assert h["referrer-policy"] == "same-origin"
        assert "permissions-policy" in h
        assert h["cache-control"] == "no-store"
        assert "strict-transport-security" not in h
        assert "access-control-allow-origin" not in h


PATRONES_EN_LINEA = [
    re.compile(r"<script(?![^>]*\bsrc=)[^>]*>", re.I),
    re.compile(r"<style\b", re.I),
    re.compile(r"\sstyle\s*=", re.I),
    re.compile(r"\son[a-z]+\s*=", re.I),
    re.compile(r"javascript:", re.I),
]


def test_html_sin_scripts_ni_estilos_en_linea(web) -> None:
    """Ninguna página renderizada trae scripts, estilos o manejadores en línea."""
    paginas = [web.cliente().get("/login").text]
    admin = web.con_sesion("admin_bancos")
    for ruta in ("/", "/cuenta", "/cuenta/password", "/usuarios", "/usuarios/nuevo"):
        paginas.append(admin.get(ruta).text)
    paginas.append(admin.get("/usuarios/1").text)
    paginas.append(admin.get("/noexiste").text)
    # Registros con todas las columnas y un registro (página completa y panel HTMX).
    from tests.sinteticos import crear_movimiento

    with web.fabrica.begin() as s:
        asignacion_id = crear_movimiento(s, date(2026, 1, 5)).asignaciones[0].id
    columnas = "&".join(f"col={c}" for c in ("id", "amount", "estado", "com_comentario"))
    paginas.append(admin.get(f"/registros?{columnas}").text)
    paginas.append(admin.get(f"/registros/{asignacion_id}").text)
    paginas.append(admin.get(f"/registros/{asignacion_id}?pestana=historial").text)
    paginas.append(admin.get(f"/registros/{asignacion_id}", headers={"HX-Request": "true"}).text)
    for pestana in ("historica", "diaria", "historial"):
        paginas.append(admin.get(f"/cargas?pestana={pestana}").text)
    for html in paginas:
        for patron in PATRONES_EN_LINEA:
            assert not patron.search(html), patron.pattern


def test_host_no_permitido(web) -> None:
    """TrustedHostMiddleware rechaza hosts fuera de ALLOWED_HOSTS."""
    respuesta = web.cliente().get("/salud", headers={"host": "malicioso.com"})
    assert respuesta.status_code == 400


def test_limite_general_por_ip(web, monkeypatch: pytest.MonkeyPatch) -> None:
    """Pasado el límite general por IP, 429."""
    monkeypatch.setattr(ratelimit, "limite_general_ip", ratelimit.LimitadorVentana(3))
    cliente = web.cliente()
    codigos = [cliente.get("/salud").status_code for _ in range(4)]
    assert codigos == [200, 200, 200, 429]


def test_error_interno_generico_con_codigo(web, monkeypatch: pytest.MonkeyPatch) -> None:
    """Un error inesperado muestra un mensaje genérico con código, sin detalle."""

    def falla(_db):  # type: ignore[no-untyped-def]
        raise RuntimeError("detalle interno secreto")

    monkeypatch.setattr(usuarios_service, "listar_usuarios", falla)
    cliente = web.con_sesion("admin_bancos", raise_server_exceptions=False)
    respuesta = cliente.get("/usuarios")
    assert respuesta.status_code == 500
    assert "Código de error" in respuesta.text
    assert "secreto" not in respuesta.text and "Traceback" not in respuesta.text


def test_entrada_con_caracteres_de_control_se_rechaza(web) -> None:
    """B10.7: un caracter de control en un campo de texto se rechaza junto al campo."""
    cliente = web.con_sesion("admin_bancos")
    token = web.token_sesion(cliente)
    respuesta = cliente.post(
        "/usuarios/3",
        data={
            "csrf_token": token,
            "nombre_completo": "Nombre\x07raro",
            "email": "lectura@ejemplo.com",
            "rol": "lectura",
        },
    )
    assert respuesta.status_code == 400
    assert "caracteres no permitidos" in respuesta.text


def test_auth_service_aislado() -> None:
    """B10.18: la capa de autenticación vive en auth_service."""
    assert callable(auth_service.iniciar_sesion) and callable(auth_service.cambiar_password)
