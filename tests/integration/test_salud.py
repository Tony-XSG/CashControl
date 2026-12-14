"""Pruebas de la ruta /salud."""

from fastapi.testclient import TestClient

from app.main import app


def test_salud_responde_ok() -> None:
    """La ruta /salud responde 200 con estado ok."""
    with TestClient(app) as cliente:
        respuesta = cliente.get("/salud")
    assert respuesta.status_code == 200
    assert respuesta.json() == {"estado": "ok"}


def test_vendor_htmx_y_pico_se_sirven_localmente() -> None:
    """HTMX y Pico.css se sirven desde app/static/vendor, sin CDN."""
    with TestClient(app) as cliente:
        assert cliente.get("/static/vendor/htmx.min.js").status_code == 200
        assert cliente.get("/static/vendor/pico.min.css").status_code == 200
