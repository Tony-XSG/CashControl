"""scripts/generar_fixtures.py con una guía inventada (nunca la real)."""

from datetime import date
from pathlib import Path

from openpyxl import load_workbook

from scripts import generar_fixtures
from tests.sinteticos_cc import escribir_cc, fila_cc


def _guia_inventada(ruta: Path) -> Path:
    filas = [
        fila_cc(
            ID=1,
            Account=4455,
            Insured="Juana Inventada",
            Reference="PAGO-778899",
            Description="DEPOSITO ACME",
            **{"Account Number": 1122334455, "Account Name": "Cuenta Operativa Inventada"},
            **{"Policy Number": "POL-55555", "Comentarios_ Owner": "Pedro Ficticio"},
        ),
        fila_cc(
            ID=2,
            Insured="Juana Inventada",
            Reference=445566,
            Account=4455,
            **{"Account Number": 1122334455, "Separación de cuentas": 300},
            **{"Unapplied / Unallocated": "Applied", "Dias": 12, "Banding": "NA"},
            **{"Post Date": date(2026, 3, 1), "Monto Confirmado ?": True},
            **{"Correo Monto de Confirmación": "RE: confirmación Juana"},
        ),
    ]
    escribir_cc(ruta, filas)
    libro = load_workbook(ruta)
    hoja = libro.create_sheet("Catalogos")
    hoja.append(
        [
            "Lineas de Negocio LOB",
            "Notas privadas",
            "Stopper",
            "Dependency",
            "status",
            "Responsable",
        ]
    )
    hoja.append(["Autos", "Dato privado", "Sin soporte", "Broker", "Abierto", "Pedro Ficticio"])
    hoja.append(["Vida", None, None, "UW", "Cerrado", "María Ficticia"])
    libro.create_sheet("TemplateConfirmacion").append(["Plantilla privada"])
    libro.save(ruta)
    return ruta


def test_anonimiza_y_conserva_estructura(tmp_path: Path) -> None:
    guia = _guia_inventada(tmp_path / "guia.xlsx")
    salida = tmp_path / "fixtures" / "guia_anonima.xlsx"
    assert generar_fixtures.main(["--archivo", str(guia), "--salida", str(salida)]) == 0
    libro = load_workbook(salida)
    assert libro.sheetnames == ["CC", "Catalogos"]
    cc = list(libro["CC"].iter_rows(values_only=True))
    encabezados = list(cc[1])
    uno, dos = (dict(zip(encabezados, f, strict=False)) for f in cc[2:4])
    texto = " ".join(str(c) for fila in cc for c in fila if c is not None)
    for privado in ("Juana", "PAGO-778899", "1122334455", "Operativa", "POL-55555", "Pedro"):
        assert privado not in texto
    assert uno["Insured"] == dos["Insured"] == "Asegurado anonimo 0001"
    assert uno["Account Number"] == dos["Account Number"]
    assert str(uno["Account Number"]).endswith(str(uno["Account"]))
    assert dos["Amount"] == 100 and dos["Separación de cuentas"] == 300
    assert dos["Unapplied / Unallocated"] == "Applied" and dos["Dias"] == 12
    assert dos["Monto Confirmado ?"] is True
    assert dos["Post Date"].date() == date(2026, 3, 1)
    assert uno["Comentarios_ Owner"] == "Responsable 0001"
    catalogos = list(libro["Catalogos"].iter_rows(values_only=True))
    assert catalogos[0][1] is None and catalogos[1][1] is None  # Columna no usada: vacía.
    assert [f[5] for f in catalogos[1:]] == ["Responsable 0001", "Responsable 0002"]
    assert [f[4] for f in catalogos[1:]] == ["Abierto", "Cerrado"]


def test_no_escribe_en_referencia(tmp_path: Path) -> None:
    guia = _guia_inventada(tmp_path / "guia.xlsx")
    salida = tmp_path / "referencia" / "x.xlsx"
    assert generar_fixtures.main(["--archivo", str(guia), "--salida", str(salida)]) == 1
    assert not salida.exists()


def test_insured_numerico_se_reemplaza_sin_falsa_fuga(tmp_path: Path) -> None:
    guia = _guia_inventada(tmp_path / "guia.xlsx")
    libro = load_workbook(guia)
    hoja = libro["CC"]
    encabezados = [c.value for c in hoja[2]]
    hoja.cell(row=3, column=encabezados.index("Insured") + 1, value=300)
    libro.save(guia)
    salida = tmp_path / "anon.xlsx"
    assert generar_fixtures.main(["--archivo", str(guia), "--salida", str(salida)]) == 0
    cc = list(load_workbook(salida)["CC"].iter_rows(values_only=True))
    insured = encabezados.index("Insured")
    assert cc[2][insured] == "Asegurado anonimo 0001"
    assert cc[3][encabezados.index("Separación de cuentas")] == 300
