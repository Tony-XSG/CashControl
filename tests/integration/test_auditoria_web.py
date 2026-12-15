"""Pantalla Auditoría (B12, B13) y P22: la bitácora global solo la ve el administrador."""

import csv
import io
from datetime import UTC, datetime

from app.models.auditoria import Auditoria
from tests.integration.edicion_comun import preparar


def _sembrar(web) -> None:  # type: ignore[no-untyped-def]
    with web.fabrica.begin() as s:
        s.add_all(
            [
                Auditoria(
                    ocurrido_en=datetime(2026, 6, 10, 12, tzinfo=UTC),
                    usuario_id=2,
                    username="u.analista",
                    accion="ASIG_EDITAR",
                    movimiento_id=7,
                    despues='{"insured": "=HYPERLINK(1)"}',
                    ip="10.9.8.7",
                    user_agent="Navegador de prueba",
                ),
                Auditoria(
                    ocurrido_en=datetime(2026, 6, 12, 12, tzinfo=UTC),
                    usuario_id=1,
                    username="u.admin_bancos",
                    accion="MOV_ELIMINAR",
                    movimiento_id=8,
                    detalle="Motivo de prueba",
                ),
            ]
        )


def test_p22_bitacora_global_403_para_analista_y_lectura(web) -> None:
    preparar(web)
    for rol in ("analista", "lectura"):
        cliente = web.con_sesion(rol)
        assert cliente.get("/auditoria").status_code == 403
        assert cliente.get("/auditoria/exportar").status_code == 403
        assert '<a href="/auditoria"' not in cliente.get("/cuenta").text


def test_admin_ve_ip_y_navegador_y_filtra(web) -> None:
    preparar(web)
    _sembrar(web)
    admin = web.con_sesion("admin_bancos")
    html = admin.get("/auditoria").text
    assert "10.9.8.7" in html and "Navegador de prueba" in html
    html = admin.get("/auditoria?accion=MOV_ELIMINAR").text
    assert "Motivo de prueba" in html and "10.9.8.7" not in html
    html = admin.get("/auditoria?movimiento=7").text
    assert "10.9.8.7" in html and "Motivo de prueba" not in html
    html = admin.get("/auditoria?desde=2026-06-11&hasta=2026-06-12").text
    assert "Motivo de prueba" in html and "10.9.8.7" not in html
    html = admin.get("/auditoria?usuario=2&accion=no_existe").text
    assert "10.9.8.7" in html and "Motivo de prueba" not in html


def test_exportar_csv_sin_formulas(web) -> None:
    preparar(web)
    _sembrar(web)
    admin = web.con_sesion("admin_bancos")
    respuesta = admin.get("/auditoria/exportar?movimiento=7")
    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"].startswith("text/csv")
    assert "attachment;" in respuesta.headers["content-disposition"]
    filas = list(csv.reader(io.StringIO(respuesta.content.decode("utf-8-sig"))))
    assert filas[0][:3] == ["fecha_hora", "usuario", "accion"]
    assert len(filas) == 2 and filas[1][2] == "ASIG_EDITAR" and filas[1][9] == "10.9.8.7"
    # La exportación queda auditada.
    assert "EXPORTAR" in admin.get("/auditoria?accion=EXPORTAR").text


def test_p22_cerrar_sesion_deja_su_fila(web) -> None:
    preparar(web)
    cliente = web.con_sesion("analista")
    token = web.token_sesion(cliente)
    assert cliente.post("/logout", data={"csrf_token": token}).status_code == 303
    with web.fabrica() as s:
        filas = s.query(Auditoria).filter_by(accion="LOGOUT", username="u.analista").count()
    assert filas == 1
