"""P18: matriz de permisos recorriendo todas las rutas con cada rol."""

import re

import pytest
from fastapi import Depends, FastAPI
from sqlalchemy import func, select

from app.main import app
from app.models.auditoria import Auditoria
from app.security.permisos import permiso_de_ruta, ruta_publica, rutas_api, verificar_rutas
from seeds.roles_permisos import PERMISOS

ROLES = ("admin_bancos", "analista", "lectura")


def _rutas() -> list[tuple[str, str, str | None]]:
    """(método, ruta con parámetros sustituidos, permiso) de toda ruta de la aplicación."""
    resultado = []
    for efectiva, metodos, ruta in rutas_api(app):
        for metodo in sorted(metodos - {"HEAD"}):
            camino = re.sub(r"\{usuario_id\}", "3", efectiva)
            camino = re.sub(r"\{sesion_id\}", "x", camino)
            camino = re.sub(r"\{asignacion_id\}", "1", camino)
            camino = re.sub(r"\{carga_id\}", "1", camino)
            camino = re.sub(r"\{comentario_id\}", "1", camino)
            camino = re.sub(r"\{tabla\}", "cat_lob", camino)
            camino = re.sub(r"\{valor_id\}", "1", camino)
            camino = re.sub(r"\{cierre_id\}", "1", camino)
            resultado.append((metodo, camino, permiso_de_ruta(ruta)))
    return resultado


RUTAS = _rutas()
PROTEGIDAS = [r for r in RUTAS if r[2] is not None]


def test_toda_ruta_declara_permiso_o_es_publica() -> None:
    """Las rutas públicas son solo login y salud; el resto declara un permiso de B9."""
    publicas = {camino for _, camino, permiso in RUTAS if permiso is None}
    assert publicas == {"/login", "/salud"}
    for _, _, permiso in PROTEGIDAS:
        assert permiso in PERMISOS


def test_una_ruta_sin_permiso_impide_arrancar() -> None:
    """Denegar por defecto: una ruta sin permiso declarado detiene el arranque."""
    prueba = FastAPI()

    @prueba.get("/libre")
    def libre() -> None:
        return None

    @prueba.get("/ok", dependencies=[Depends(ruta_publica())])
    def ok() -> None:
        return None

    with pytest.raises(RuntimeError, match="/libre"):
        verificar_rutas(prueba)


def test_rutas_de_routers_incluidos_tambien_se_verifican() -> None:
    """Una ruta sin permiso dentro de un router incluido también detiene el arranque."""
    from fastapi import APIRouter

    router = APIRouter(prefix="/sub")

    @router.post("/oculta")
    def oculta() -> None:
        return None

    prueba = FastAPI()
    prueba.include_router(router)
    with pytest.raises(RuntimeError, match="/oculta"):
        verificar_rutas(prueba)
    assert len(RUTAS) > 10


@pytest.mark.parametrize(("metodo", "camino", "permiso"), PROTEGIDAS)
def test_sin_sesion_redirige_al_login(web, metodo: str, camino: str, permiso: str) -> None:
    """Sin sesión, toda ruta protegida redirige al inicio de sesión."""
    respuesta = web.cliente().request(metodo, camino)
    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/login"


@pytest.mark.parametrize("rol", ROLES)
def test_matriz_por_rol(web, rol: str) -> None:
    """Cada rol recibe 403 exactamente donde B9 no le da el permiso."""
    cliente = web.con_sesion(rol)
    token = web.token_sesion(cliente)
    for metodo, camino, permiso in PROTEGIDAS:
        if camino == "/logout":
            continue  # Se prueba aparte: cerraría la sesión del recorrido.
        respuesta = cliente.request(metodo, camino, headers={"X-CSRF-Token": token})
        tiene = rol in PERMISOS[permiso][1]
        if tiene:
            assert respuesta.status_code != 403, f"{rol} {metodo} {camino}"
            assert respuesta.headers.get("location") != "/login", f"{rol} {metodo} {camino}"
        else:
            assert respuesta.status_code == 403, f"{rol} {metodo} {camino}"


def test_acceso_denegado_queda_en_auditoria(web) -> None:
    """Un 403 deja la fila ACCESO_DENEGADO."""
    cliente = web.con_sesion("analista")
    assert cliente.get("/usuarios").status_code == 403
    with web.fabrica() as s:
        filas = s.scalar(
            select(func.count()).select_from(Auditoria).where(Auditoria.accion == "ACCESO_DENEGADO")
        )
    assert filas == 1


@pytest.mark.parametrize("rol", ROLES)
def test_logout_permitido_a_todos(web, rol: str) -> None:
    """Todos los roles pueden cerrar su sesión."""
    cliente = web.con_sesion(rol)
    token = web.token_sesion(cliente)
    respuesta = cliente.post("/logout", data={"csrf_token": token})
    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == "/login"
    assert cliente.get("/cuenta").headers["location"] == "/login"


@pytest.mark.parametrize(
    ("rol", "esperados", "ausentes"),
    [
        ("admin_bancos", ["/usuarios", "/cuenta", "/"], []),
        ("analista", ["/cuenta", "/"], ["/usuarios"]),
        ("lectura", ["/cuenta", "/"], ["/usuarios"]),
    ],
)
def test_barra_segun_permisos(web, rol: str, esperados: list[str], ausentes: list[str]) -> None:
    """La barra superior solo muestra lo que el rol puede usar."""
    html = web.con_sesion(rol).get("/cuenta").text
    for ruta in esperados:
        assert f'<a href="{ruta}"' in html
    for ruta in ausentes:
        assert f'<a href="{ruta}"' not in html
