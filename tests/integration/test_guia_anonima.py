"""P02: cálculos contra la guía anonimizada (tests/fixtures/guia_anonima.xlsx).

La guía anonimizada se genera en la fase de carga histórica. Mientras no exista, la
prueba queda pendiente (skip) y nunca usa el archivo original.
"""

from pathlib import Path

import pytest

GUIA_ANONIMA = Path(__file__).resolve().parents[1] / "fixtures" / "guia_anonima.xlsx"


@pytest.mark.skipif(not GUIA_ANONIMA.exists(), reason="P02 pendiente: falta la guía anonimizada")
def test_p02_calculos_igual_que_la_guia() -> None:
    # TODO fase de carga histórica: cargar la guía anonimizada y comparar Días, Banding,
    # Comentario obligatorio y estado de aplicación fila por fila con las columnas del Excel.
    pytest.fail("P02 sin implementar aunque la guía anonimizada ya existe.")
