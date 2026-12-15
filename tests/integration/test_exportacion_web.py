"""P21 (pantalla) y P24: exportación de lo filtrado y dinero sin float."""

import io
import re
from datetime import date
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import select

from app.exporters import excel_cc
from app.importers.limpieza import COLUMNAS_CC
from app.models.auditoria import Auditoria
from tests.integration.edicion_comun import preparar
from tests.sinteticos import crear_movimiento


def _libro(contenido: bytes):  # type: ignore[no-untyped-def]
    return load_workbook(io.BytesIO(contenido))["CC"]


def test_p21_exporta_lo_filtrado_con_formato_cc(web, directorio_datos: Path) -> None:
    cat = preparar(web)
    with web.fabrica.begin() as s:
        crear_movimiento(
            s,
            date(2026, 6, 5),
            [{"lob_id": cat["lob"][1], "insured": "=CMD|' /C calc'!A0", "monto_centavos": 123_456}],
            reference="@SUM(1)",
        )
        crear_movimiento(s, date(2026, 6, 6), [{"lob_id": cat["lob"][0], "insured": "Otro"}])
    cliente = web.con_sesion("analista")
    html = cliente.get(f"/registros?lob={cat['lob'][1]}").text
    enlace = re.search(r'href="(/registros/exportar\?[^"]*)"', html)
    assert enlace, "Falta el botón Exportar a Excel"
    respuesta = cliente.get(enlace.group(1).replace("&amp;", "&"))
    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert re.search(
        r'filename="registros_\d{8}_\d{6}\.xlsx"', respuesta.headers["content-disposition"]
    )
    hoja = _libro(respuesta.content)
    filas = list(hoja.iter_rows(values_only=True))
    assert list(filas[0]) == list(COLUMNAS_CC)
    assert len(filas) == 2  # una sola fila de encabezados y solo lo filtrado
    fila = dict(zip(COLUMNAS_CC, filas[1], strict=True))
    assert fila["Insured"] == "'=CMD|' /C calc'!A0"
    assert fila["Reference"] == "'@SUM(1)"
    assert fila["Amount"] == 1234.56
    assert fila["Unapplied / Unallocated"] == "Unapplied" and fila["Dias"] == 10
    # Auditoría y el temporal se borra.
    with web.fabrica() as s:
        aud = s.scalars(select(Auditoria).where(Auditoria.accion == "EXPORTAR")).one()
        assert aud.detalle.startswith("1 filas; filtros: lob=")
    assert list((directorio_datos / "tmp").glob("*.xlsx")) == []


def test_exportar_segun_permiso(web) -> None:
    preparar(web)
    lectura = web.con_sesion("lectura")
    assert "Exportar a Excel" not in lectura.get("/registros").text
    assert lectura.get("/registros/exportar").status_code == 403
    assert web.con_sesion("admin_bancos").get("/registros/exportar").status_code == 200


def test_exportar_mas_del_maximo_se_rechaza(web, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    preparar(web)
    monkeypatch.setattr(excel_cc, "MAX_FILAS_EXPORTACION", 0)
    respuesta = web.con_sesion("analista").get("/registros/exportar")
    assert respuesta.status_code == 400
    assert "el máximo para exportar es 0" in respuesta.text


def test_p24_sin_float_en_app() -> None:
    """P24: ninguna conversión a float en app/; el dinero va en Decimal y centavos."""
    raiz = Path(__file__).resolve().parents[2] / "app"
    encontrados = [
        f"{ruta.relative_to(raiz)}:{n}"
        for ruta in raiz.rglob("*.py")
        for n, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), start=1)
        if "float(" in linea
    ]
    assert encontrados == []
