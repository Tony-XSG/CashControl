"""scripts/datos_demo.py solo corre en desarrollo."""

import pytest

from app.config import obtener_configuracion
from scripts import datos_demo


def test_no_corre_fuera_de_desarrollo(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    monkeypatch.setenv("ENTORNO", "produccion")
    monkeypatch.setenv("SECRET_KEY", "x" * 40)
    obtener_configuracion.cache_clear()
    try:
        assert datos_demo.main(["--cantidad", "5"]) == 2
    finally:
        obtener_configuracion.cache_clear()
    assert "solo corre con ENTORNO=desarrollo" in capsys.readouterr().err


def test_cantidad_fuera_de_rango() -> None:
    assert datos_demo.main(["--cantidad", "0"]) == 1
