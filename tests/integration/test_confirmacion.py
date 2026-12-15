"""P17: Confirmación de monto (B8.4) y plantilla del correo (B14)."""

import json
from datetime import date

import pytest
from markupsafe import Markup
from sqlalchemy import select

from app.models.auditoria import Auditoria
from app.models.movimientos import Movimiento
from app.services import confirmacion_service
from app.services.confirmacion_service import fecha_en_ingles
from app.services.validacion import ErrorEdicion
from tests.integration.edicion_comun import preparar, usuario
from tests.sinteticos import crear_movimiento

ASUNTO = "RE: Pago recibido 15,685.11"


def _mov(web, cat: dict, partes: list[dict], **campos) -> int:  # type: ignore[no-untyped-def,type-arg]
    with web.fabrica.begin() as s:
        datos = {"account": 1234, **campos}
        return crear_movimiento(s, date(2026, 2, 2), partes, **datos).id


def _plantilla(web, mov_id: int):  # type: ignore[no-untyped-def]
    with web.fabrica() as s:
        return confirmacion_service.generar(s, s.get(Movimiento, mov_id))


def test_p17_formatos() -> None:
    assert fecha_en_ingles(date(2026, 2, 2)) == "February 02, 2026"
    assert fecha_en_ingles(date(2026, 12, 31)) == "December 31, 2026"
    assert confirmacion_service.account_cuatro_digitos(45) == "0045"


def test_p17_sin_lob_o_insured_no_hay_plantilla(web) -> None:
    cat = preparar(web)
    mov = _mov(web, cat, [{"lob_id": cat["lob"][0]}])
    plantilla = _plantilla(web, mov)
    assert plantilla.faltantes == ["El registro: falta Insured"]
    assert plantilla.html is None and plantilla.texto is None
    mov = _mov(web, cat, [{"insured": "A"}, {"lob_id": cat["lob"][0], "insured": "B"}])
    assert _plantilla(web, mov).faltantes == ["Parte 1: falta LoB"]


def test_p17_una_parte_texto_exacto(web) -> None:
    cat = preparar(web)
    mov = _mov(
        web,
        cat,
        [{"lob_id": cat["lob"][0], "insured": "ACME Seguros", "monto_centavos": 1_568_511}],
    )
    plantilla = _plantilla(web, mov)
    assert plantilla.texto == (
        "Dear\n"
        "\n"
        "I hope you are doing well.\n"
        "Many thanks for the notification, I confirm the receipt of the funds transferred to "
        "our account.\n"
        "\n"
        "Insured          ACME Seguros\n"
        "Amount (USD)     15,685.11\n"
        "LoB              LOB PRUEBA A\n"
        "Account          1234\n"
        "Date of Payment  February 02, 2026\n"
        "\n"
        "Best regards."
    )
    assert isinstance(plantilla.html, Markup)
    assert plantilla.html == (
        "<p data-saludo>Dear</p><p>I hope you are doing well.</p>"
        "<p>Many thanks for the notification, I confirm the receipt of the funds transferred "
        "to our account.</p>"
        '<table border="1" cellpadding="4" cellspacing="0">'
        "<tr><th>Insured</th><td>ACME Seguros</td></tr>"
        "<tr><th>Amount (USD)</th><td>15,685.11</td></tr>"
        "<tr><th>LoB</th><td>LOB PRUEBA A</td></tr>"
        "<tr><th>Account</th><td>1234</td></tr>"
        "<tr><th>Date of Payment</th><td>February 02, 2026</td></tr>"
        "</table><p>Best regards.</p>"
    )


def test_p17_tres_partes_total_y_fecha_solo_en_la_primera(web) -> None:
    cat = preparar(web)
    lob_a, lob_b = cat["lob"][0], cat["lob"][1]
    mov = _mov(
        web,
        cat,
        [
            {"lob_id": lob_a, "insured": "Uno", "monto_centavos": 1_000_000},
            {"lob_id": lob_b, "insured": "Dos", "monto_centavos": 500_000},
            {"lob_id": lob_a, "insured": "Tres", "monto_centavos": 68_511},
        ],
        moneda="USD",
    )
    plantilla = _plantilla(web, mov)
    tabla = plantilla.texto.split("\n")[5:10]
    assert tabla == [
        "Insured  Amount (USD)  LoB           Account  Date of Payment",
        "Uno         10,000.00  LOB PRUEBA A  1234     February 02, 2026",
        "Dos          5,000.00  LOB PRUEBA B  1234",
        "Tres           685.11  LOB PRUEBA A  1234",
        "Total       15,685.11",
    ]
    html = str(plantilla.html)
    assert "<thead><tr><th>Insured</th><th>Amount (USD)</th><th>LoB</th>" in html
    assert html.count("February 02, 2026") == 1
    assert "<tr><td>Total</td><td>15,685.11</td><td></td><td></td><td></td></tr>" in html


def test_p17_los_valores_se_escapan(web) -> None:
    cat = preparar(web)
    mov = _mov(web, cat, [{"lob_id": cat["lob"][0], "insured": "<script>x</script> & Co"}])
    html = str(_plantilla(web, mov).html)
    assert "<script>" not in html and "&lt;script&gt;x&lt;/script&gt; &amp; Co" in html


def test_p17_confirmar_exige_asunto_y_reabrir_exige_motivo(web) -> None:
    cat = preparar(web)
    mov = _mov(web, cat, [{"lob_id": cat["lob"][0], "insured": "A"}], por_confirmar=True)
    with web.fabrica() as s:
        u = usuario(s, "analista")
        with pytest.raises(ErrorEdicion, match="al menos 5"):
            confirmacion_service.confirmar(s, mov, "  ab ", u)
        confirmacion_service.confirmar(s, mov, ASUNTO, u)
        s.commit()
        m = s.get(Movimiento, mov)
        assert m.monto_confirmado and not m.por_confirmar
        assert (m.correo_confirmacion_asunto, m.confirmado_por_id) == (ASUNTO, u.id)
        assert m.confirmado_en is not None
        with pytest.raises(ErrorEdicion, match="ya está confirmado"):
            confirmacion_service.confirmar(s, mov, ASUNTO, u)
        with pytest.raises(ErrorEdicion, match="al menos 10"):
            confirmacion_service.reabrir(s, mov, "corto", u)
        confirmacion_service.reabrir(s, mov, "El banco corrigió el monto.", u)
        s.commit()
        m = s.get(Movimiento, mov)
        assert not m.monto_confirmado
        assert (m.correo_confirmacion_asunto, m.confirmado_por_id, m.confirmado_en) == (
            None,
            None,
            None,
        )
        confirmar = s.scalars(select(Auditoria).where(Auditoria.accion == "CONFIRMAR_MONTO")).one()
        assert json.loads(confirmar.despues)["correo_confirmacion_asunto"] == ASUNTO
        reabrir = s.scalars(
            select(Auditoria).where(Auditoria.accion == "REABRIR_CONFIRMACION")
        ).one()
        assert json.loads(reabrir.antes)["correo_confirmacion_asunto"] == ASUNTO
        assert reabrir.detalle == "El banco corrigió el monto."


def test_p17_confirmar_sin_lob_o_insured_se_rechaza(web) -> None:
    cat = preparar(web)
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="falta LoB e Insured"):
        confirmacion_service.confirmar(s, cat["mov"], ASUNTO, usuario(s, "analista"))


def _post(web, cliente, url: str, datos: dict | None = None):  # type: ignore[no-untyped-def,type-arg]
    return cliente.post(url, data={"csrf_token": web.token_sesion(cliente), **(datos or {})})


def test_p17_pantalla_copiar_confirmar_e_insignia(web) -> None:
    cat = preparar(web)
    mov = _mov(web, cat, [{"lob_id": cat["lob"][0], "insured": "ACME"}])
    with web.fabrica() as s:
        asig = s.get(Movimiento, mov).asignaciones[0].id
    analista = web.con_sesion("analista")
    url = f"/registros/{asig}"
    html = analista.get(url + "?pestana=confirmacion").text
    assert "data-copiar-correo" in html and "Copiar correo" in html
    assert "/static/js/copiar_correo.js" in html
    assert "<p data-saludo>Dear</p>" in html and "Marcar monto como confirmado" in html
    respuesta = _post(web, analista, url + "/confirmar", {"asunto": ""})
    assert respuesta.status_code == 400
    assert _post(web, analista, url + "/confirmar", {"asunto": ASUNTO}).status_code == 303
    # K6: la insignia la ven todos los roles, con asunto, autor y fecha.
    for rol in ("admin_bancos", "analista", "lectura"):
        html = web.con_sesion(rol).get(url).text
        assert 'class="insignia-confirmado"' in html
        assert ASUNTO in html and "Usuario analista" in html
    lectura = web.con_sesion("lectura")
    html = lectura.get(url + "?pestana=confirmacion").text
    assert "Reabrir confirmación" not in html
    assert _post(web, lectura, url + "/reabrir", {"motivo": "No debería poder."}).status_code == 403
    respuesta = _post(
        web, analista, url + "/reabrir", {"motivo": "Se confirmó el monto equivocado."}
    )
    assert respuesta.status_code == 303


def test_p17_faltantes_en_pantalla(web) -> None:
    cat = preparar(web)
    html = web.con_sesion("analista").get(f"/registros/{cat['asig']}?pestana=confirmacion").text
    assert "El registro: falta LoB e Insured" in html
    assert "Copiar correo" not in html and "Marcar monto como confirmado" not in html
