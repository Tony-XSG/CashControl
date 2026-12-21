"""P15: Separación de cuentas (B8.2, reglas S1 a S13) en el servicio y en la pantalla."""

import json
from datetime import UTC, date, datetime
from urllib.parse import urlencode

import pytest
from sqlalchemy import func, select

from app.models.auditoria import Auditoria
from app.models.comentarios import Comentario
from app.models.movimientos import Asignacion, Movimiento
from app.services import separacion_service
from app.services.separacion_service import ParteEntrada
from app.services.validacion import ErrorEdicion
from tests.conftest import PASSWORD_PRUEBA
from tests.integration.edicion_comun import preparar, usuario
from tests.sinteticos import comentar, crear_movimiento


def _parte(monto: str, lob: int | None = None, insured: str | None = "Asegurado", **otros):  # type: ignore[no-untyped-def]
    return ParteEntrada(monto=monto, lob_id=lob, insured=insured, **otros)


def _separar(web, mov_id: int, partes: list[ParteEntrada], **opciones):  # type: ignore[no-untyped-def]
    with web.fabrica() as s:
        resultado = separacion_service.guardar_separacion(
            s, mov_id, partes, usuario(s, "analista"), **opciones
        )
        s.commit()
        return [(a.id, a.orden, a.monto_centavos) for a in resultado]


def _error(web, mov_id: int, partes: list[ParteEntrada], **opciones) -> str:  # type: ignore[no-untyped-def]
    with pytest.raises(ErrorEdicion) as info:
        _separar(web, mov_id, partes, **opciones)
    return " | ".join(info.value.errores)


def test_p15_100_en_80_y_20_es_valido(web) -> None:
    cat = preparar(web)
    lob = cat["lob"][0]
    resultado = _separar(
        web, cat["mov"], [_parte("80.00", lob, id=cat["asig"]), _parte("20.00", lob, "Otro")]
    )
    assert [(orden, monto) for _, orden, monto in resultado] == [(1, 8_000), (2, 2_000)]
    assert resultado[0][0] == cat["asig"]  # la parte existente conserva su id
    with web.fabrica() as s:
        suma = s.scalar(
            select(func.sum(Asignacion.monto_centavos)).where(
                Asignacion.movimiento_id == cat["mov"]
            )
        )
        assert suma == 10_000
        fila = s.scalars(select(Auditoria).where(Auditoria.accion == "ASIG_SEPARAR")).one()
        assert fila.movimiento_id == cat["mov"]
        antes, despues = json.loads(fila.antes), json.loads(fila.despues)
        assert [p["monto"] for p in antes["partes"]] == ["100.00"]
        assert [p["monto"] for p in despues["partes"]] == ["80.00", "20.00"]


def test_p15_80_y_30_se_rechaza_s2(web) -> None:
    cat = preparar(web)
    lob = cat["lob"][0]
    error = _error(web, cat["mov"], [_parte("80.00", lob), _parte("30.00", lob, "Otro")])
    assert error == (
        "La suma de las partes (110.00) no coincide con el monto original (100.00). "
        "Diferencia: -10.00"
    )
    with web.fabrica() as s:
        partes = s.scalars(select(Asignacion).where(Asignacion.movimiento_id == cat["mov"]))
        assert [a.monto_centavos for a in partes] == [10_000]
        separar = select(func.count()).where(Auditoria.accion == "ASIG_SEPARAR")
        assert s.scalar(separar) == 0


def test_p15_s1_entre_1_y_50_partes(web) -> None:
    cat = preparar(web)
    assert _error(web, cat["mov"], []) == separacion_service.MSG_S1
    muchas = [_parte("1.96", cat["lob"][0], f"A{i}") for i in range(51)]
    assert _error(web, cat["mov"], muchas) == separacion_service.MSG_S1


def test_p15_s3_parte_en_cero(web) -> None:
    cat = preparar(web)
    lob = cat["lob"][0]
    error = _error(web, cat["mov"], [_parte("100.00", lob), _parte("0", lob, "Otro")])
    assert separacion_service.MSG_S3 in error


def test_p15_s4_partes_negativas_se_permiten(web) -> None:
    """S4 se retiró (Dani, 2026-12-21): 100 = 120 + (-20) es válido si la suma cuadra."""
    cat = preparar(web)
    lob = cat["lob"][0]
    resultado = _separar(
        web, cat["mov"], [_parte("120.00", lob, id=cat["asig"]), _parte("-20.00", lob, "Otro")]
    )
    assert [m for *_, m in resultado] == [12_000, -2_000]
    # La suma sigue mandando: 120 + (-30) no cuadra con 100.
    error = _error(web, cat["mov"], [_parte("120.00", lob), _parte("-30.00", lob, "Otro")])
    assert "no coincide con el monto original" in error


def test_p15_s5_monto_invalido(web) -> None:
    cat = preparar(web)
    lob = cat["lob"][0]
    error = _error(web, cat["mov"], [_parte("99.999", lob), _parte("0.001", lob, "Otro")])
    assert "Monto inválido en la parte 1" in error
    assert "Monto inválido en la parte 2" in error
    # 1,234.56 se acepta (S5)
    with web.fabrica.begin() as s:
        grande = crear_movimiento(s, date(2026, 6, 2), [{"monto_centavos": 200_000}]).id
    resultado = _separar(web, grande, [_parte("1,234.56", lob), _parte("765.44", lob, "B")])
    assert [m for *_, m in resultado] == [123_456, 76_544]


def test_p15_s6_dos_partes_sin_insured(web) -> None:
    cat = preparar(web)
    lob = cat["lob"][0]
    error = _error(web, cat["mov"], [_parte("50", lob, None), _parte("50", lob, "  ")])
    assert "Falta LoB o Insured en la parte 1" in error
    assert "Falta LoB o Insured en la parte 2" in error
    error = _error(web, cat["mov"], [_parte("50", None), _parte("50", lob)])
    assert error == "Falta LoB o Insured en la parte 1"
    # Con una sola parte pueden quedar vacíos.
    assert _separar(web, cat["mov"], [_parte("100", None, None, id=cat["asig"])])


def test_p15_s7_partes_identicas_piden_casilla(web) -> None:
    cat = preparar(web)
    lob = cat["lob"][0]
    partes = [_parte("50", lob, "Igual"), _parte("50", lob, "igual")]
    # Ajuste del 2026-12-21: ya no bloquea; se guarda y la pantalla avisa.
    assert len(_separar(web, cat["mov"], partes)) == 2
    with web.fabrica() as s:
        guardadas = list(
            s.scalars(select(Asignacion).where(Asignacion.movimiento_id == cat["mov"]))
        )
        assert separacion_service.hay_identicas(guardadas)
        guardadas[1].insured = "Distinto"
        assert not separacion_service.hay_identicas(guardadas)


def test_p15_s8_referencia_y_sin_comprobante(web) -> None:
    """S8, ahora solo para el administrador de bancos (Cambio 1, R1)."""
    cat = preparar(web)
    parte = _parte(
        "100", id=cat["asig"], referencia_adicional_id=cat["ref"][0], sin_comprobante=True
    )
    with web.fabrica() as s, pytest.raises(ErrorEdicion) as info:
        separacion_service.guardar_separacion(
            s,
            cat["mov"],
            [parte],
            usuario(s, "admin_bancos"),
            puede_referencia=True,
            password=PASSWORD_PRUEBA,
        )
    assert any(separacion_service.MSG_S8 in e for e in info.value.errores)


def test_p15_s9_movimiento_confirmado(web) -> None:
    cat = preparar(web)
    with web.fabrica.begin() as s:
        s.get(Movimiento, cat["mov"]).monto_confirmado = True
    lob = cat["lob"][0]
    error = _error(web, cat["mov"], [_parte("80", lob), _parte("20", lob, "B")])
    assert error == separacion_service.MSG_S9


def test_p15_s10_quitar_parte_con_comentarios_exige_moverlos(web) -> None:
    cat = preparar(web)
    lob = cat["lob"][0]
    primera, segunda = (
        i for i, *_ in _separar(web, cat["mov"], [_parte("80", lob), _parte("20", lob, "B")])
    )
    with web.fabrica.begin() as s:
        comentar(
            s, s.get(Asignacion, segunda), datetime(2026, 6, 10, tzinfo=UTC), cat["status"][0], 1
        )
    solo_una = [_parte("100", lob, id=primera)]
    error = _error(web, cat["mov"], solo_una)
    assert error == f"{separacion_service.MSG_S10} (parte 2)"
    # Destino inválido (la parte que se quita) también se rechaza.
    assert _error(web, cat["mov"], solo_una, mover_comentarios_a_asignacion_id=segunda)
    _separar(web, cat["mov"], solo_una, mover_comentarios_a_asignacion_id=primera)
    with web.fabrica() as s:
        assert s.get(Asignacion, segunda) is None
        comentario = s.scalars(select(Comentario)).one()
        assert comentario.asignacion_id == primera
        fila = s.scalars(
            select(Auditoria)
            .where(Auditoria.accion == "ASIG_SEPARAR")
            .order_by(Auditoria.id.desc())
        ).first()
        assert "1 comentarios movidos" in fila.detalle


def test_p15_s11_renumera_orden(web) -> None:
    cat = preparar(web)
    lob = cat["lob"][0]
    ids = [
        i
        for i, *_ in _separar(
            web, cat["mov"], [_parte("50", lob), _parte("30", lob, "B"), _parte("20", lob, "C")]
        )
    ]
    # Se quita la del medio y se invierte el orden de las otras dos.
    resultado = _separar(
        web, cat["mov"], [_parte("70", lob, id=ids[2]), _parte("30", lob, id=ids[0])]
    )
    assert [(i, orden) for i, orden, _ in resultado] == [(ids[2], 1), (ids[0], 2)]


def test_p15_s13_movimiento_eliminado(web) -> None:
    cat = preparar(web)
    with web.fabrica.begin() as s:
        s.get(Movimiento, cat["mov"]).eliminado = True
    assert _error(web, cat["mov"], [_parte("100")]) == "El movimiento está eliminado"


def test_parte_de_otro_movimiento_se_rechaza(web) -> None:
    cat = preparar(web)
    with web.fabrica.begin() as s:
        otra = crear_movimiento(s, date(2026, 6, 3)).asignaciones[0].id
    error = _error(web, cat["mov"], [_parte("100", id=otra)])
    assert error == "La parte 1 no pertenece a este movimiento"


def test_lob_inactivo_solo_si_ya_lo_tenia(web) -> None:
    from app.models.catalogos import CatLob

    cat = preparar(web)
    inactivo = cat["lob"][2]
    with web.fabrica.begin() as s:
        s.get(CatLob, inactivo).activo = False
    error = _error(web, cat["mov"], [_parte("100", inactivo, id=cat["asig"])])
    assert "elige un valor activo" in error


# --- Pantalla -----------------------------------------------------------------------------


FORM = {"Content-Type": "application/x-www-form-urlencoded"}


def _form(token: str, partes: list[dict[str, str]], **extra: str) -> str:
    """Cuerpo urlencoded con listas paralelas (una entrada por parte)."""
    campos = separacion_service_campos()
    datos = [("csrf_token", token)]
    for parte in partes:
        for campo in campos:
            datos.append((campo, parte.get(campo, "0" if campo == "sin_comprobante" else "")))
    datos.extend(extra.items())
    return urlencode(datos)


def separacion_service_campos() -> tuple[str, ...]:
    from app.routers.edicion import CAMPOS_PARTE

    return CAMPOS_PARTE


def test_pantalla_separar_80_y_20_y_rechazar_80_y_30(web) -> None:
    cat = preparar(web)
    lob = str(cat["lob"][0])
    cliente = web.con_sesion("analista")
    html = cliente.get(f"/registros/{cat['asig']}?pestana=separacion").text
    assert 'class="separacion"' in html and 'data-original="10000"' in html
    assert "Asignar el resto a esta parte" in html and "Quitar separación" in html
    token = web.csrf_de(html)
    url = f"/registros/{cat['asig']}/separacion"
    malas = [
        {"parte_id": str(cat["asig"]), "lob_id": lob, "insured": "A", "monto": "80.00"},
        {"lob_id": lob, "insured": "B", "monto": "30.00"},
    ]
    respuesta = cliente.post(url, content=_form(token, malas), headers=FORM)
    assert respuesta.status_code == 400
    assert "no coincide con el monto original (100.00). Diferencia: -10.00" in respuesta.text
    assert 'value="30.00"' in respuesta.text  # lo capturado se conserva
    buenas = [malas[0], {**malas[1], "monto": "20.00"}]
    respuesta = cliente.post(url, content=_form(token, buenas), headers=FORM)
    assert respuesta.status_code == 303
    assert (
        respuesta.headers["location"] == f"/registros/{cat['asig']}?pestana=separacion&guardado=1"
    )
    html = cliente.get(respuesta.headers["location"]).text
    assert "Cambios guardados." in html
    with web.fabrica() as s:
        montos = s.scalars(
            select(Asignacion.monto_centavos)
            .where(Asignacion.movimiento_id == cat["mov"])
            .order_by(Asignacion.orden)
        )
        assert list(montos) == [8_000, 2_000]


def test_pantalla_separacion_con_htmx_devuelve_el_panel(web) -> None:
    cat = preparar(web)
    cliente = web.con_sesion("analista")
    token = web.token_sesion(cliente)
    partes = [{"parte_id": str(cat["asig"]), "monto": "90"}]
    respuesta = cliente.post(
        f"/registros/{cat['asig']}/separacion",
        content=_form(token, partes),
        headers={**FORM, "HX-Request": "true"},
    )
    assert respuesta.status_code == 200
    assert "<html" not in respuesta.text and "Diferencia: 10.00" in respuesta.text


def test_lectura_ve_la_separacion_sin_formulario(web) -> None:
    cat = preparar(web)
    cliente = web.con_sesion("lectura")
    html = cliente.get(f"/registros/{cat['asig']}?pestana=separacion").text
    assert "Separación de cuentas" in html and 'class="separacion"' not in html
    token = web.token_sesion(cliente)
    respuesta = cliente.post(
        f"/registros/{cat['asig']}/separacion",
        content=_form(token, [{"parte_id": str(cat["asig"]), "monto": "100"}]),
        headers=FORM,
    )
    assert respuesta.status_code == 403


def test_avisos_flotantes_y_partes_identicas_solo_como_aviso(web) -> None:
    """Ajuste del 2026-12-21: los avisos del panel flotan; las partes idénticas se guardan con
    una advertencia, y las partes nuevas nacen con Prima y sin LoB."""
    cat = preparar(web)
    lob = cat["lob"][0]
    cliente = web.con_sesion("analista")
    url = f"/registros/{cat['asig']}/separacion"
    html = cliente.get(f"/registros/{cat['asig']}?pestana=separacion").text
    assert 'name="aceptar_identicas"' not in html
    plantilla = html.split('<template class="plantilla-parte">')[1].split("</template>")[0]
    assert "<option selected>Prima</option>" in plantilla
    assert plantilla.count("selected") == 1  # sin LoB
    base = [
        ("parte_id", str(cat["asig"])),
        ("parte_id", ""),
        *[("lob_id", str(lob))] * 2,
        *[("es_prima", "")] * 2,
        *[("referencia_adicional_id", "")] * 2,
        *[("sin_comprobante", "0")] * 2,
        *[("policy_number", "")] * 2,
        ("csrf_token", web.token_sesion(cliente)),
    ]
    htmx = {"HX-Request": "true", "Content-Type": "application/x-www-form-urlencoded"}
    sin_insured = [*base, ("insured", "Igual"), ("insured", ""), *[("monto", "50.00")] * 2]
    respuesta = cliente.post(url, content=urlencode(sin_insured), headers=htmx)
    assert 'data-aviso="error"' in respuesta.text and "avisos-flotantes" in respuesta.text
    iguales = [*base, *[("insured", "Igual")] * 2, *[("monto", "50.00")] * 2]
    respuesta = cliente.post(url, content=urlencode(iguales), headers=htmx)
    assert 'data-aviso="advertencia"' in respuesta.text
    assert separacion_service.MSG_S7 in respuesta.text
    with web.fabrica() as s:
        cuantas = s.scalar(select(func.count()).where(Asignacion.movimiento_id == cat["mov"]))
        assert cuantas == 2
    distintos = [*base, ("insured", "Uno"), ("insured", "Dos"), *[("monto", "50.00")] * 2]
    respuesta = cliente.post(url, content=urlencode(distintos), headers=htmx)
    assert 'data-aviso="ok"' in respuesta.text and "Cambios guardados." in respuesta.text
