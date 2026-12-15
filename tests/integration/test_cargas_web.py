"""Pantalla Cargas: subida, vista previa, confirmación, permisos y límites (P06, P20)."""

import re
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select

from app import reloj
from app.models.movimientos import Movimiento
from tests.conftest import PASSWORD_PRUEBA
from tests.sinteticos import sembrar_catalogos_prueba
from tests.sinteticos_cc import libro_basico

TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _preparar(web) -> None:  # type: ignore[no-untyped-def]
    reloj.fijar(datetime(2026, 6, 15, 15, tzinfo=UTC))
    with web.fabrica.begin() as s:
        sembrar_catalogos_prueba(s)


def _subir(cliente, web, ruta: Path, modo: str = "agregar", nombre: str | None = None):  # type: ignore[no-untyped-def]
    token = web.token_sesion(cliente)
    return cliente.post(
        "/cargas/historica",
        data={"csrf_token": token, "modo": modo},
        files={"archivo": (nombre or ruta.name, ruta.read_bytes(), TIPO_XLSX)},
    )


def _movimientos(web) -> int:  # type: ignore[no-untyped-def]
    with web.fabrica() as s:
        return s.scalar(select(func.count()).select_from(Movimiento)) or 0


def test_solo_el_administrador_ve_cargas(web) -> None:
    _preparar(web)
    assert web.con_sesion("analista").get("/cargas").status_code == 403
    assert web.con_sesion("lectura").get("/cargas").status_code == 403
    admin = web.con_sesion("admin_bancos")
    html = admin.get("/").text
    assert 'href="/cargas"' in html
    assert admin.get("/cargas/historial").status_code == 200


def test_flujo_completo_agregar(web, tmp_path: Path) -> None:
    _preparar(web)
    admin = web.con_sesion("admin_bancos")
    respuesta = _subir(admin, web, libro_basico(tmp_path / "guia.xlsx"))
    assert respuesta.status_code == 200, respuesta.text
    assert "Movimientos nuevos" in respuesta.text and "LOB QUE NO EXISTE" in respuesta.text
    carga_id = re.search(r'action="/cargas/historica/(\d+)/confirmar"', respuesta.text).group(1)
    assert _movimientos(web) == 0
    token = web.csrf_de(respuesta.text)
    confirmada = admin.post(f"/cargas/historica/{carga_id}/confirmar", data={"csrf_token": token})
    assert confirmada.status_code == 303
    assert _movimientos(web) == 7
    detalle = admin.get(f"/cargas/historica/{carga_id}").text
    assert "confirmada" in detalle
    csv = admin.get(f"/cargas/historica/{carga_id}/rechazos.csv")
    assert csv.headers["content-type"].startswith("text/csv")
    assert "desconocido" in csv.text
    historial = admin.get("/cargas/historial").text
    assert f'href="/cargas/historica/{carga_id}"' in historial
    from tests.integration.test_seguridad import PATRONES_EN_LINEA

    for html in (respuesta.text, detalle, historial):
        for patron in PATRONES_EN_LINEA:
            assert not patron.search(html), patron.pattern


def test_reemplazar_por_web_exige_palabra(web, tmp_path: Path) -> None:
    _preparar(web)
    admin = web.con_sesion("admin_bancos")
    ruta = libro_basico(tmp_path / "guia.xlsx")
    respuesta = _subir(admin, web, ruta, "reemplazar")
    carga_id = re.search(r'action="/cargas/historica/(\d+)/confirmar"', respuesta.text).group(1)
    assert "Escribe REEMPLAZAR" in respuesta.text
    token = web.csrf_de(respuesta.text)
    mal = admin.post(
        f"/cargas/historica/{carga_id}/confirmar",
        data={"csrf_token": token, "palabra": "si", "mi_password": PASSWORD_PRUEBA},
    )
    assert mal.status_code == 400 and "REEMPLAZAR" in mal.text
    assert _movimientos(web) == 0
    bien = admin.post(
        f"/cargas/historica/{carga_id}/confirmar",
        data={"csrf_token": token, "palabra": "REEMPLAZAR", "mi_password": PASSWORD_PRUEBA},
    )
    assert bien.status_code == 303
    assert _movimientos(web) == 7


def test_cancelar_por_web(web, tmp_path: Path) -> None:
    _preparar(web)
    admin = web.con_sesion("admin_bancos")
    respuesta = _subir(admin, web, libro_basico(tmp_path / "guia.xlsx"))
    carga_id = re.search(r'action="/cargas/historica/(\d+)/cancelar"', respuesta.text).group(1)
    token = web.csrf_de(respuesta.text)
    assert (
        admin.post(f"/cargas/historica/{carga_id}/cancelar", data={"csrf_token": token}).status_code
        == 303
    )
    assert "cancelada" in admin.get(f"/cargas/historica/{carga_id}").text


def test_p20_archivos_rechazados_por_web(web, tmp_path: Path) -> None:
    _preparar(web)
    admin = web.con_sesion("admin_bancos")
    ruta = libro_basico(tmp_path / "guia.xlsx")
    xlsm = _subir(admin, web, ruta, nombre="guia.xlsm")
    assert xlsm.status_code == 400 and "Solo se aceptan archivos .xlsx" in xlsm.text
    falso = tmp_path / "falso.xlsx"
    falso.write_bytes(b"no soy un zip" * 100)
    assert "no es un .xlsx" in _subir(admin, web, falso).text


def test_p20_cuerpo_de_mas_de_25_mb_da_413(web) -> None:
    _preparar(web)
    admin = web.con_sesion("admin_bancos")
    token = web.token_sesion(admin)
    grande = b"PK\x03\x04" + b"\0" * (27 * 1024 * 1024)
    respuesta = admin.post(
        "/cargas/historica",
        data={"csrf_token": token, "modo": "agregar"},
        files={"archivo": ("grande.xlsx", grande, TIPO_XLSX)},
    )
    assert respuesta.status_code == 413
    assert "content-security-policy" in respuesta.headers


def test_limite_de_10_subidas_por_minuto(web, tmp_path: Path) -> None:
    _preparar(web)
    admin = web.con_sesion("admin_bancos")
    falso = tmp_path / "falso.xlsx"
    falso.write_bytes(b"x")
    codigos = [_subir(admin, web, falso).status_code for _ in range(11)]
    assert codigos[:10] == [400] * 10 and codigos[10] == 429
