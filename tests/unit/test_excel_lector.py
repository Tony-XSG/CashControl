"""P20: archivos subidos (B10.8) y detección de encabezados (B11.1)."""

import io
import zipfile
from pathlib import Path

import pytest

from app.importers import excel_lector
from app.importers.excel_lector import ErrorArchivo, leer_hoja, validar_archivo
from app.importers.limpieza import alias_cc
from tests.sinteticos_cc import escribir_cc, fila_cc


def _zip(entradas: dict[str, bytes]) -> bytes:
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre, datos in entradas.items():
            z.writestr(nombre, datos)
    return salida.getvalue()


XLSX_MINIMO = _zip({"[Content_Types].xml": b"<Types/>", "xl/workbook.xml": b"<w/>"})


def test_xlsx_valido_pasa(tmp_path: Path) -> None:
    ruta = escribir_cc(tmp_path / "ok.xlsx", [fila_cc()])
    validar_archivo("ok.xlsx", ruta.read_bytes())


@pytest.mark.parametrize("nombre", ["libro.xlsm", "libro.xls", "libro.csv", "libro"])
def test_extension_no_permitida(nombre: str) -> None:
    with pytest.raises(ErrorArchivo, match="Solo se aceptan"):
        validar_archivo(nombre, XLSX_MINIMO)


def test_xlsx_que_no_es_zip() -> None:
    with pytest.raises(ErrorArchivo, match="no es un .xlsx"):
        validar_archivo("falso.xlsx", b"esto no es un zip" * 10)


def test_zip_sin_content_types() -> None:
    with pytest.raises(ErrorArchivo, match="no es un .xlsx"):
        validar_archivo("libro.xlsx", _zip({"xl/workbook.xml": b"<w/>"}))


def test_macros_se_rechazan() -> None:
    contenido = _zip({"[Content_Types].xml": b"<Types/>", "xl/vbaProject.bin": b"\x00"})
    with pytest.raises(ErrorArchivo, match="macros"):
        validar_archivo("libro.xlsx", contenido)


def test_descompresion_excesiva() -> None:
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr("[Content_Types].xml", b"<Types/>")
        with z.open("xl/bomba.xml", "w") as destino:
            bloque = b"\0" * (1024 * 1024)
            for _ in range(201):
                destino.write(bloque)
    contenido = salida.getvalue()
    assert len(contenido) < 1024 * 1024
    with pytest.raises(ErrorArchivo, match="200 MB"):
        validar_archivo("bomba.xlsx", contenido)


def test_demasiadas_entradas() -> None:
    entradas = {"[Content_Types].xml": b"<Types/>"}
    entradas.update({f"xl/p{i}.xml": b"x" for i in range(2001)})
    with pytest.raises(ErrorArchivo, match="demasiadas"):
        validar_archivo("libro.xlsx", _zip(entradas))


def test_mas_de_25_mb() -> None:
    grande = XLSX_MINIMO + b"\0" * (25 * 1024 * 1024)
    with pytest.raises(ErrorArchivo, match="25 MB"):
        validar_archivo("grande.xlsx", grande)


def test_temporal_con_permisos_600(directorio_datos: Path) -> None:
    import os
    import stat

    ruta = excel_lector.guardar_temporal(b"datos")
    assert ruta.parent == directorio_datos / "tmp"
    if os.name == "posix":
        assert stat.S_IMODE(ruta.stat().st_mode) == 0o600
    excel_lector.borrar_temporal(ruta)
    assert not ruta.exists()


def test_borrar_temporal_no_sale_de_data_tmp(tmp_path: Path) -> None:
    ajeno = tmp_path / "ajeno.xlsx"
    ajeno.write_bytes(b"x")
    excel_lector.borrar_temporal(ajeno)
    assert ajeno.exists()


def test_encabezados_y_alias(tmp_path: Path) -> None:
    columnas = ("Fecha", "Importe", "Account No", "Referencia", "Descripción", "Columna Rara")
    ruta = escribir_cc(
        tmp_path / "alias.xlsx",
        [{"Fecha": "2026-01-02", "Importe": 5}],
        columnas=columnas,
        total=False,
        hoja="Datos",
    )
    hoja = leer_hoja(ruta, alias_cc())
    assert hoja.nombre == "Datos" and hoja.fila_encabezado == 2
    assert set(hoja.columnas) == {
        "post date",
        "amount",
        "account number",
        "reference",
        "description",
    }
    assert hoja.desconocidas == ["Columna Rara"]


def test_sin_encabezados(tmp_path: Path) -> None:
    ruta = escribir_cc(tmp_path / "x.xlsx", [], columnas=("Uno", "Dos"), total=False)
    with pytest.raises(ErrorArchivo, match="No se encontraron los encabezados Post Date y Amount"):
        leer_hoja(ruta, alias_cc())


def test_limite_de_filas(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(excel_lector, "MAX_FILAS", 3)
    ruta = escribir_cc(tmp_path / "x.xlsx", [fila_cc() for _ in range(4)], total=False)
    with pytest.raises(ErrorArchivo, match="máximo de 3 filas"):
        leer_hoja(ruta, alias_cc())
