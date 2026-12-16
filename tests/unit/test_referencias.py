"""Formato e interpretación de Additional Reference (Cambio 1: P28 formato y P35 análisis)."""

import pytest

from app.services import referencias as r

# 17 valores sintéticos con la forma de los de la guía: 13 completos, 3 sin mes y 1 libre.
VALORES_GUIA_SINTETICOS = [
    "CPE B86 09-26",
    "cpe  b87 10-26",
    "CPE B88 11-26 EXT",
    "ENR B12 09-26",
    "ENR B13 10-26",
    "PAR B4 09-26",
    "PAR B5 10-26 EXT - 1",
    "LCF EVT B7 09-26",
    "LCF EVT B8 10-26",
    "PAT-CONS B21 09-26",
    "PAT-CONS B22 10-26",
    "A&H QBE B3 11-26",
    "CAR PATRIA B9 11-26",
    "CPE B80",
    "ENR B10",
    "PAR B2 EXT",
    "BDX06-26 EVE CASH CALL",
]


def test_normalizar() -> None:
    assert r.normalizar("  cpe\xa0 b89\n12-26 ") == "CPE B89 12-26"
    assert r.normalizar(None) == ""


@pytest.mark.parametrize(
    ("codigo", "numero", "periodo", "sufijo", "esperado"),
    [
        ("CPE", 89, "2026-12", None, "CPE B89 12-26"),
        ("cpe", 90, "2026-12", "ext", "CPE B90 12-26 EXT"),
        ("CPE", 91, "2026-12", "EXT-1", "CPE B91 12-26 EXT - 1"),
        ("CPE", 92, "2026-12", "EXT  -  2", "CPE B92 12-26 EXT - 2"),
        ("LCF EVT", 1, "2027-01", "ESPECIAL", "LCF EVT B1 01-27 ESPECIAL"),
        ("PAT-CONS", 7, "2026-03", "", "PAT-CONS B7 03-26"),
    ],
)
def test_p28_formar(codigo: str, numero: int, periodo: str, sufijo: str, esperado: str) -> None:
    assert r.formar(codigo, numero, periodo, sufijo) == esperado


@pytest.mark.parametrize(
    ("codigo", "numero", "periodo", "sufijo"),
    [
        ("", 1, "2026-12", None),
        ("CPE", 0, "2026-12", None),
        ("CPE", 1, "2026-13", None),
        ("CPE", 1, "12-26", None),
        ("CPE", 1, "2026-12", "1EXT"),
        ("CPE", 1, "2026-12", "EXT/1"),
        ("CPE B2", 1, "2026-12", None),
        ("X" * 31, 1, "2026-12", None),
        ("X" * 30, 1, "2026-12", "E" * 30),
    ],
)
def test_p28_formar_rechaza(codigo: str, numero: int, periodo: str, sufijo: str | None) -> None:
    with pytest.raises(r.ErrorReferencia):
        r.formar(codigo, numero, periodo, sufijo)


def test_interpretar_completa_sin_mes_y_libre() -> None:
    completa = r.interpretar("cpe b91 12-26 ext-1")
    assert completa == r.Interpretacion("CPE", 91, "2026-12", "EXT - 1", True)
    assert r.interpretar("LCF EVT B7 09-26") == r.Interpretacion(
        "LCF EVT", 7, "2026-09", None, False
    )
    sin_mes = r.interpretar("CPE B80")
    assert sin_mes == r.Interpretacion("CPE", 80, None, None, False)
    otro_sufijo = r.interpretar("CPE B81 01-26 ESPECIAL")
    assert otro_sufijo is not None and otro_sufijo.sufijo == "ESPECIAL"
    assert not otro_sufijo.es_extraordinario
    assert r.interpretar("BDX06-26 EVE CASH CALL") is None
    assert r.interpretar("B86 09-26") is None
    assert r.interpretar("") is None


def test_lo_que_se_forma_se_vuelve_a_leer() -> None:
    referencia = r.formar("PAT-CONS", 12, "2026-11", "EXT - 3")
    assert r.interpretar(referencia) == r.Interpretacion("PAT-CONS", 12, "2026-11", "EXT - 3", True)


def test_extraordinario_segun_la_base_configurada() -> None:
    assert r.es_sufijo_extraordinario("EXT", "EXT")
    assert r.es_sufijo_extraordinario("EXT - 2", "ext")
    assert not r.es_sufijo_extraordinario("EXTRA", "EXT")
    assert not r.es_sufijo_extraordinario(None, "EXT")
    assert r.interpretar("CPE B1 01-26 EXTRA", "EXTRA").es_extraordinario  # type: ignore[union-attr]


def test_p35_analisis_de_17_valores_sinteticos() -> None:
    leidas = [r.interpretar(v) for v in VALORES_GUIA_SINTETICOS]
    completas = [x for x in leidas if x and x.periodo]
    sin_mes = [x for x in leidas if x and not x.periodo]
    libres = [v for v, x in zip(VALORES_GUIA_SINTETICOS, leidas, strict=True) if x is None]
    assert (len(completas), len(sin_mes), libres) == (13, 3, ["BDX06-26 EVE CASH CALL"])


def test_deducir_codigos() -> None:
    pares = [
        ("NR", "ENR B12 09-26"),
        ("NR", "enr b13 10-26"),
        ("NR", "NR B1 01-26"),
        ("ART PAR", "PAR B4 09-26"),
        ("EMPATE", "ZZ B1 01-26"),
        ("EMPATE", "AA B2 01-26"),
        ("LIBRE", "BDX06-26 EVE CASH CALL"),
    ]
    codigos = r.deducir_codigos(["NR", "ART PAR", "EMPATE", "LIBRE", "Sin  refs"], pares)
    assert codigos == {
        "NR": "ENR",
        "ART PAR": "PAR",
        "EMPATE": "AA",
        "LIBRE": "LIBRE",
        "Sin  refs": "SIN REFS",
    }


def test_codigo_por_defecto_ambiguo_queda_vacio() -> None:
    assert r.codigo_por_defecto("CPE B2") is None
    assert r.normalizar_codigo("  lcf   evt ") == "LCF EVT"
