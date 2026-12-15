"""P21 (parte de exportación): formato CC, 34 columnas y textos que no son fórmulas."""

from datetime import date
from pathlib import Path

from openpyxl import load_workbook

from app.exporters import excel_cc
from app.importers.limpieza import COLUMNAS_CC


def test_34_columnas_en_el_orden_de_b7(tmp_path: Path) -> None:
    ruta = tmp_path / "x.xlsx"
    excel_cc.escribir(ruta, [])
    libro = load_workbook(ruta)
    encabezados = [c.value for c in next(libro["CC"].iter_rows(max_row=1))]
    assert encabezados == list(COLUMNAS_CC)
    assert len(encabezados) == 34
    assert encabezados[0] == "ID" and encabezados[-1] == "Correo Monto de Confirmación"


def test_texto_peligroso_se_guarda_como_texto(tmp_path: Path) -> None:
    ruta = tmp_path / "x.xlsx"
    peligrosos = ["=1+1", "+SUM(A1)", "-2+3", "@cmd", '=HYPERLINK("http://x")']
    posiciones = (10, 11, 12, 14, 15)
    fila: list[object] = [None] * 34
    for posicion, texto in zip(posiciones, peligrosos, strict=True):
        fila[posicion] = texto
    fila[9] = date(2026, 1, 2)
    fila[13] = -5
    excel_cc.escribir(ruta, [fila])
    libro = load_workbook(ruta)
    datos = list(libro["CC"].iter_rows(min_row=2, max_row=2))[0]
    for posicion, texto in zip(posiciones, peligrosos, strict=True):
        celda = datos[posicion]
        assert celda.data_type == "s"
        assert celda.value == "'" + texto
    assert datos[13].value == -5  # Los números siguen siendo números.
    assert datos[9].value.date() == date(2026, 1, 2)


def test_texto_normal_sin_comilla() -> None:
    assert excel_cc.texto_seguro("Asegurado") == "Asegurado"
    assert excel_cc.texto_seguro("a=b") == "a=b"
