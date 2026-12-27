"""Demostración en la nube: arranque, datos inventados y aviso en pantalla."""

import os
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.config import obtener_configuracion
from app.models.catalogos import CatLob, CatReferenciaAdicional
from app.models.movimientos import Asignacion, Movimiento, SolicitudPrima
from app.models.usuarios import Usuario
from scripts import iniciar_demo, preparar_demo
from seeds.catalogos_desde_excel import leer_lista_lob

PASSWORD = "demostracion-2026"


@pytest.fixture
def variables(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Entorno como el de Render; se restaura al terminar."""
    for nombre, valor in {
        "MODO_DEMO": "true",
        "DEMO_PASSWORD": PASSWORD,
        "DATABASE_URL": "postgresql://u:c@ep-uno-pooler.us-east-1.aws.neon.tech/demo",
        "RENDER_EXTERNAL_HOSTNAME": "demo.onrender.com",
    }.items():
        monkeypatch.setenv(nombre, valor)
    monkeypatch.setenv("ALLOWED_HOSTS", "")
    monkeypatch.delenv("ALLOWED_HOSTS")
    return monkeypatch


def test_url_de_neon_directa_y_con_certificado_verificado() -> None:
    url = iniciar_demo.ajustar_url(
        "postgresql://dueno:cl%40ve@ep-uno-pooler.us-east-1.aws.neon.tech/demo"
        "?sslmode=require&channel_binding=require"
    )
    assert url.startswith("postgresql+psycopg://dueno:cl%40ve@ep-uno.us-east-1.aws.neon.tech/demo?")
    assert "sslmode=verify-full" in url
    assert "sslrootcert=" in url
    assert "channel_binding=require" in url


def test_url_de_otro_postgres_solo_cambia_el_controlador() -> None:
    assert (
        iniciar_demo.ajustar_url("postgres://u:c@localhost:5432/demo")
        == "postgresql+psycopg://u:c@localhost:5432/demo"
    )


def test_url_que_no_es_postgres_se_rechaza() -> None:
    with pytest.raises(ValueError, match="PostgreSQL"):
        iniciar_demo.ajustar_url("sqlite:///./data/app.db")


def test_entorno_de_render(variables: pytest.MonkeyPatch) -> None:
    assert iniciar_demo.preparar_entorno() == PASSWORD
    assert os.environ["ALLOWED_HOSTS"] == "demo.onrender.com,127.0.0.1"
    assert os.environ["DATABASE_URL"].startswith("postgresql+psycopg://")


@pytest.mark.parametrize("falta", ["MODO_DEMO", "DEMO_PASSWORD", "DATABASE_URL"])
def test_no_arranca_si_falta_una_variable(
    variables: pytest.MonkeyPatch, falta: str, capsys: pytest.CaptureFixture[str]
) -> None:
    variables.delenv(falta)
    assert iniciar_demo.main() == 2
    assert falta in capsys.readouterr().err


def test_prepara_la_base_una_sola_vez(fabrica_sesion) -> None:  # type: ignore[no-untyped-def]
    resumen = preparar_demo.preparar(fabrica_sesion, PASSWORD, cantidad=400)
    assert resumen is not None
    assert resumen.registros == 400
    assert resumen.cierres > 0
    with fabrica_sesion() as s:
        assert set(s.scalars(select(Usuario.username))) == {
            "demo.admin",
            "demo.analista",
            "demo.lectura",
        }
        # Ninguna línea de negocio real ni movimiento que no sea inventado.
        reales = {lob.lower() for lob in leer_lista_lob()}
        assert not reales & {v.lower() for v in s.scalars(select(CatLob.valor))}
        assert all(h.startswith("DEMO-") for h in s.scalars(select(Movimiento.hash_clave)))
        assert s.scalar(select(func.count()).select_from(SolicitudPrima))
        estados = set(
            s.scalars(
                select(CatReferenciaAdicional.estado).where(
                    CatReferenciaAdicional.origen == "cierre"
                )
            )
        )
        assert estados == {"abierto", "cerrado"}
        # Cada registro con referencia está en un cierre de su propia línea.
        ajenos = s.scalar(
            select(func.count())
            .select_from(Asignacion)
            .join(CatLob, CatLob.id == Asignacion.lob_id)
            .join(
                CatReferenciaAdicional,
                CatReferenciaAdicional.id == Asignacion.referencia_adicional_id,
            )
            .where(CatLob.codigo_cierre != CatReferenciaAdicional.lob_codigo)
        )
        assert ajenos == 0
    assert preparar_demo.preparar(fabrica_sesion, PASSWORD) is None


@pytest.mark.parametrize("activo", [True, False])
def test_franja_solo_en_modo_demo(web, monkeypatch: pytest.MonkeyPatch, activo: bool) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("MODO_DEMO", str(activo).lower())
    obtener_configuracion.cache_clear()
    try:
        assert ("franja-demo" in web.cliente().get("/login").text) is activo
    finally:
        obtener_configuracion.cache_clear()


def test_render_yaml_no_trae_secretos() -> None:
    texto = (Path(__file__).resolve().parents[2] / "render.yaml").read_text(encoding="utf-8")
    for variable in ("DATABASE_URL", "DEMO_PASSWORD"):
        assert f"- key: {variable}\n        sync: false" in texto
