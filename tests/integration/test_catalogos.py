"""Pantalla Catálogos (B12): agregar, renombrar, activar o desactivar, reordenar y generar
las referencias del mes. Todo auditado."""

import json
from datetime import date

import pytest
from sqlalchemy import select

from app.models.auditoria import Auditoria
from app.models.catalogos import CatLob, CatReferenciaAdicional
from app.services import catalogos_service
from app.services.validacion import ErrorEdicion
from tests.integration.edicion_comun import preparar, usuario
from tests.sinteticos import crear_movimiento


def _post(web, cliente, url: str, datos: dict | None = None):  # type: ignore[no-untyped-def,type-arg]
    return cliente.post(url, data={"csrf_token": web.token_sesion(cliente), **(datos or {})})


def _acciones(web, accion: str) -> list[Auditoria]:  # type: ignore[no-untyped-def]
    with web.fabrica() as s:
        return list(s.scalars(select(Auditoria).where(Auditoria.accion == accion)))


def test_solo_el_administrador_entra(web) -> None:
    preparar(web)
    assert web.con_sesion("analista").get("/catalogos/cat_lob").status_code == 403
    assert web.con_sesion("lectura").get("/catalogos").status_code == 403
    admin = web.con_sesion("admin_bancos")
    assert admin.get("/catalogos").headers["location"] == "/catalogos/cat_lob"
    html = admin.get("/catalogos/cat_lob").text
    assert "LOB PRUEBA A" in html and '<a href="/catalogos"' in html
    assert admin.get("/catalogos/no_existe").status_code == 404


def test_agregar_sin_duplicados_ignorando_mayusculas(web) -> None:
    preparar(web)
    admin = web.con_sesion("admin_bancos")
    respuesta = _post(web, admin, "/catalogos/cat_lob", {"valor": "  LoB Nueva  "})
    assert (
        respuesta.status_code == 303
        and "/catalogos/cat_lob?mensaje=" in respuesta.headers["location"]
    )
    respuesta = _post(web, admin, "/catalogos/cat_lob", {"valor": "lob prueba a"})
    assert respuesta.status_code == 400 and "Ya existe el valor" in respuesta.text
    with web.fabrica() as s:
        nueva = s.scalars(select(CatLob).where(CatLob.valor == "LoB Nueva")).one()
        assert nueva.activo and nueva.orden == 3
    (fila,) = _acciones(web, "CATALOGO_CREAR")
    assert fila.entidad == "cat_lob" and json.loads(fila.despues)["valor"] == "LoB Nueva"


def test_renombrar_muestra_cuantos_registros_lo_usan(web) -> None:
    cat = preparar(web)
    lob = cat["lob"][0]
    with web.fabrica.begin() as s:
        crear_movimiento(s, date(2026, 6, 2), [{"lob_id": lob}, {"lob_id": lob}])
    admin = web.con_sesion("admin_bancos")
    assert '<td class="numero">2</td>' in admin.get("/catalogos/cat_lob").text
    respuesta = _post(web, admin, f"/catalogos/cat_lob/{lob}", {"valor": "LOB RENOMBRADA"})
    assert respuesta.status_code == 303
    assert "lo usan 2 registros" in admin.get(respuesta.headers["location"]).text
    (fila,) = _acciones(web, "CATALOGO_EDITAR")
    assert json.loads(fila.antes) == {"valor": "LOB PRUEBA A"}
    assert fila.detalle == "Lo usan 2 registros"
    respuesta = _post(web, admin, f"/catalogos/cat_lob/{lob}", {"valor": "lob prueba b"})
    assert respuesta.status_code == 400


def test_desactivar_y_activar(web) -> None:
    cat = preparar(web)
    admin = web.con_sesion("admin_bancos")
    url = f"/catalogos/cat_status/{cat['status'][0]}/estado"
    assert _post(web, admin, url, {"activo": "0"}).status_code == 303
    assert _post(web, admin, url, {"activo": "1"}).status_code == 303
    assert len(_acciones(web, "CATALOGO_DESACTIVAR")) == 1
    assert len(_acciones(web, "CATALOGO_EDITAR")) == 1


def test_reordenar(web) -> None:
    cat = preparar(web)
    admin = web.con_sesion("admin_bancos")
    tercera = cat["lob"][2]
    assert (
        _post(
            web, admin, f"/catalogos/cat_lob/{tercera}/mover", {"direccion": "arriba"}
        ).status_code
        == 303
    )
    with web.fabrica() as s:
        orden = list(s.scalars(select(CatLob.valor).order_by(CatLob.orden)))
    assert orden == ["LOB PRUEBA A", "LOB PRUEBA C", "LOB PRUEBA B"]
    primera = cat["lob"][0]
    respuesta = _post(web, admin, f"/catalogos/cat_lob/{primera}/mover", {"direccion": "arriba"})
    assert respuesta.status_code == 400


def test_periodo_solo_en_referencias_y_con_formato(web) -> None:
    preparar(web)
    with web.fabrica() as s:
        u = usuario(s, "admin_bancos")
        with pytest.raises(ErrorEdicion, match="AAAA-MM"):
            catalogos_service.crear(s, "cat_referencia_adicional", "X 13-26", u, periodo="2026-13")
        fila = catalogos_service.crear(
            s, "cat_referencia_adicional", "X 09-26", u, periodo="2026-09"
        )
        assert fila.periodo == "2026-09"


def test_generar_mes_crea_una_referencia_por_lob_activa(web) -> None:
    cat = preparar(web)
    with web.fabrica.begin() as s:
        s.get(CatLob, cat["lob"][2]).activo = False
    admin = web.con_sesion("admin_bancos")
    url = "/catalogos/cat_referencia_adicional/generar-mes"
    respuesta = _post(web, admin, url, {"mes": "2026-09"})
    assert respuesta.status_code == 303
    assert (
        "Se crearon 2 referencias; 0 ya existían." in admin.get(respuesta.headers["location"]).text
    )
    with web.fabrica() as s:
        nuevas = s.scalars(
            select(CatReferenciaAdicional).where(CatReferenciaAdicional.periodo == "2026-09")
        )
        assert sorted(r.valor for r in nuevas) == ["LOB PRUEBA A 09-26", "LOB PRUEBA B 09-26"]
    respuesta = _post(web, admin, url, {"mes": "2026-09"})
    assert (
        "Se crearon 0 referencias; 2 ya existían." in admin.get(respuesta.headers["location"]).text
    )
    assert _post(web, admin, url, {"mes": "septiembre"}).status_code == 400
    assert len(_acciones(web, "CATALOGO_CREAR")) == 2
