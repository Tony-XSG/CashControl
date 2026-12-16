"""Semilla de catálogos con una guía inventada (nunca se usa la guía real)."""

from pathlib import Path

import pytest
from openpyxl import Workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.auditoria import Auditoria
from app.models.catalogos import CATALOGOS, CatLob, CatReferenciaAdicional, CatStopper
from seeds.catalogos_desde_excel import (
    ErrorGuia,
    deducir_periodo,
    desactivar_fuera_de_lista,
    leer_guia,
    leer_lista_lob,
    limpiar_valor,
    sembrar_catalogos,
)


def _crear_guia(ruta: Path) -> Path:
    """Genera un libro con la forma de la guía y valores inventados."""
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Catalogos"
    hoja.append(["Lineas de Negocio LOB", None, "Stopper", "Dependency", "status", "Responsable"])
    hoja.append(["Autos", None, "Falta de resgitro", "Broker", "Abierto", "Persona Uno"])
    hoja.append(["  Vida  ", None, "Sin soporte", "Control Desk", "Stopped", "Persona Dos"])
    hoja.append(["autos", None, None, "UW", "Conciliado", None])
    hoja.append(["Daños", None, None, None, None, None])
    cc = libro.create_sheet("CC")
    cc.append(["Notas de la hoja"])
    cc.append(["ID", "LoB", "Post Date", "Additional Reference", "Amount"])
    cc.append([1, "Autos", "2026-09-01", "B86 09-26", 10])
    cc.append([2, "Vida", "2026-09-02", "sin comprobante", 20])
    cc.append([3, "Vida", "2026-09-03", "Sin Comprobante", 30])
    cc.append([4, "Vida", "2026-10-03", "REF ESPECIAL", 40])
    cc.append([5, "Vida", "2026-10-04", "b86 09-26", 50])
    cc.append([None, None, None, "Total", None])
    libro.save(ruta)
    return ruta


def test_lee_la_guia(tmp_path: Path) -> None:
    """Extrae valores distintos, corrige errores y deduce periodos."""
    datos = leer_guia(_crear_guia(tmp_path / "guia.xlsx"))
    valores = {tabla: [v.valor for v in lista] for tabla, lista in datos.items()}
    assert valores["cat_lob"] == leer_lista_lob()  # La hoja ya no define cat_lob.
    assert valores["cat_stopper"] == ["Falta de registro", "Sin soporte"]
    assert valores["cat_dependency"] == ["Broker", "Control Desk", "UW"]
    assert valores["cat_status"] == ["Abierto", "Stopped", "Conciliado"]
    assert valores["cat_owner"] == ["Persona Uno", "Persona Dos"]
    assert len(valores["cat_next_action"]) == 4
    assert valores["cat_referencia_adicional"] == ["B86 09-26", "REF ESPECIAL"]
    periodos = [v.periodo for v in datos["cat_referencia_adicional"]]
    assert periodos == ["2026-09", None]


def test_sembrar_dos_veces_no_duplica(tmp_path: Path, sesion: Session) -> None:
    """La segunda siembra no crea nada; la primera deja auditoría por valor."""
    datos = leer_guia(_crear_guia(tmp_path / "guia.xlsx"))
    primera = sembrar_catalogos(sesion, datos)
    sesion.commit()
    segunda = sembrar_catalogos(sesion, datos)
    sesion.commit()
    total = sum(creados for creados, _ in primera.values())
    assert total == 58 + 2 + 3 + 3 + 2 + 4 + 2
    assert all(creados == 0 for creados, _ in segunda.values())
    for tabla, modelo in CATALOGOS.items():
        cuenta = sesion.scalar(select(func.count()).select_from(modelo))
        assert cuenta == len(datos[tabla])
    acciones = sesion.scalar(
        select(func.count()).select_from(Auditoria).where(Auditoria.accion == "CATALOGO_CREAR")
    )
    assert acciones == total
    ref = sesion.scalar(select(CatReferenciaAdicional).where(CatReferenciaAdicional.orden == 1))
    assert ref.periodo == "2026-09"
    assert sesion.scalar(select(CatStopper.valor).where(CatStopper.orden == 1)) == (
        "Falta de registro"
    )


def test_guia_sin_columnas_da_error_claro(tmp_path: Path) -> None:
    """Si falta una columna de catálogo, el error la nombra."""
    libro = Workbook()
    libro.active.title = "Catalogos"
    libro.active.append(["Stopper"])
    libro.create_sheet("CC")
    ruta = tmp_path / "incompleta.xlsx"
    libro.save(ruta)
    with pytest.raises(ErrorGuia, match="dependency"):
        leer_guia(ruta)


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [("B86 09-26", "2026-09"), ("X 12-25", "2025-12"), ("X 13-25", None), ("Sin fecha", None)],
)
def test_deducir_periodo(valor: str, esperado: str | None) -> None:
    """El sufijo MM-AA se convierte en AAAA-MM."""
    assert deducir_periodo(valor) == esperado


def test_limpiar_valor() -> None:
    """Recorta espacios, colapsa los internos y vacío pasa a None."""
    assert limpiar_valor("  a   b ") == "a b"
    assert limpiar_valor("   ") is None
    assert limpiar_valor(12.0) == "12"


def test_lista_oficial_de_lob() -> None:
    """seeds/cat_lob.txt tiene 58 valores distintos."""
    lob = leer_lista_lob()
    assert len(lob) == 58
    assert len({v.lower() for v in lob}) == 58
    assert lob.count("A&H APAC") == 1


def test_depurar_lob_desactiva_sin_borrar(tmp_path: Path, sesion: Session) -> None:
    """Las LoB que no están en la lista quedan inactivas y auditadas; nada se borra."""
    sesion.add_all([CatLob(valor="LoB Vieja"), CatLob(valor="avn")])
    sesion.commit()
    datos = leer_guia(_crear_guia(tmp_path / "guia.xlsx"))
    sembrar_catalogos(sesion, datos)
    lista = [v.valor for v in datos["cat_lob"]]
    assert desactivar_fuera_de_lista(sesion, "cat_lob", lista) == 1
    sesion.commit()
    vieja = sesion.scalar(select(CatLob).where(CatLob.valor == "LoB Vieja"))
    assert vieja is not None and vieja.activo is False
    assert sesion.scalar(select(func.count()).select_from(CatLob)) == 59
    activos = sesion.scalar(select(func.count()).select_from(CatLob).where(CatLob.activo))
    assert activos == 58
    assert desactivar_fuera_de_lista(sesion, "cat_lob", lista) == 0
    desactivaciones = sesion.scalar(
        select(func.count()).select_from(Auditoria).where(Auditoria.accion == "CATALOGO_DESACTIVAR")
    )
    assert desactivaciones == 1


def test_codigo_de_cierre_y_referencias_historicas(tmp_path: Path, sesion: Session) -> None:
    """Cambio 1: la LoB toma el prefijo histórico más frecuente; las referencias nacen
    históricas, cerradas e interpretadas."""
    ruta = _crear_guia(tmp_path / "guia.xlsx")
    from openpyxl import load_workbook

    libro = load_workbook(ruta)
    cc = libro["CC"]
    cc.insert_rows(8)
    for n, (lob, ref) in enumerate(
        [("CPE", "xyz b3 01-26"), ("CPE", "XYZ B4 02-26 EXT"), ("CPE", "CPE B9 02-26")], 10
    ):
        cc.append([n, lob, "2026-09-01", ref, 1])
    libro.save(ruta)
    datos = leer_guia(ruta)
    codigos = {v.valor: v.codigo_cierre for v in datos["cat_lob"]}
    assert codigos["CPE"] == "XYZ" and codigos["CPE BRAZIL"] == "CPE BRAZIL"
    sembrar_catalogos(sesion, datos)
    sesion.commit()
    assert sesion.scalar(select(CatLob.codigo_cierre).where(CatLob.valor == "CPE")) == "XYZ"
    ref = sesion.scalar(
        select(CatReferenciaAdicional).where(CatReferenciaAdicional.valor == "XYZ B4 02-26 EXT")
    )
    assert (ref.origen, ref.estado, ref.lob_codigo, ref.numero_b) == (
        "historico",
        "cerrado",
        "XYZ",
        4,
    )
    assert ref.periodo == "2026-02" and ref.es_extraordinario
    libre = sesion.scalar(
        select(CatReferenciaAdicional).where(CatReferenciaAdicional.valor == "REF ESPECIAL")
    )
    assert libre.origen == "historico" and libre.numero_b is None
    # Un código ya definido por el administrador no se pisa al volver a sembrar.
    sesion.execute(
        CatLob.__table__.update().where(CatLob.valor == "CPE").values(codigo_cierre="PROPIO")
    )
    sesion.commit()
    sembrar_catalogos(sesion, datos)
    assert sesion.scalar(select(CatLob.codigo_cierre).where(CatLob.valor == "CPE")) == "PROPIO"
