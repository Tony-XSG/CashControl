"""P16: Comentarios (B8.3, reglas C1 a C11)."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.main import app
from app.models.auditoria import Auditoria
from app.models.comentarios import Comentario
from app.models.movimientos import Movimiento
from app.security.permisos import rutas_api
from app.services import comentarios_service
from app.services.comentarios_service import DatosComentario
from app.services.validacion import ErrorEdicion
from tests.integration.edicion_comun import HOY, preparar, usuario


def _datos(cat: dict, **cambios) -> DatosComentario:  # type: ignore[no-untyped-def,type-arg]
    """Comentario válido con status abierto; los cambios lo ajustan."""
    base = {
        "status_id": cat["status"][0],
        "next_action_id": cat["next"],
        "owner_id": cat["owner"][0],
        "fecha_objetivo": HOY + timedelta(days=7),
        "comentario": "Se pidió soporte al broker.",
    }
    return DatosComentario(**{**base, **cambios})


def _crear(web, cat: dict, datos: DatosComentario, rol: str = "analista") -> int:  # type: ignore[no-untyped-def,type-arg]
    with web.fabrica() as s:
        comentario = comentarios_service.crear(s, cat["asig"], datos, usuario(s, rol))
        s.commit()
        return comentario.id


def _error(web, cat: dict, datos: DatosComentario) -> str:  # type: ignore[no-untyped-def,type-arg]
    with pytest.raises(ErrorEdicion) as info:
        _crear(web, cat, datos)
    return " | ".join(info.value.errores)


def test_p16_comentario_valido_y_auditoria(web) -> None:
    cat = preparar(web)
    comentario_id = _crear(web, cat, _datos(cat))
    with web.fabrica() as s:
        c = s.get(Comentario, comentario_id)
        assert c.responsable_id == usuario(s, "analista").id
        assert c.fecha_comentario == datetime(2026, 6, 15, 15, tzinfo=UTC)
        fila = s.scalars(select(Auditoria).where(Auditoria.accion == "COMENTARIO_CREAR")).one()
        assert fila.movimiento_id == cat["mov"] and fila.entidad_id == comentario_id


def test_p16_c1_status_y_texto_obligatorios(web) -> None:
    cat = preparar(web)
    assert "El status es obligatorio." in _error(web, cat, _datos(cat, status_id=None))
    assert "al menos 3" in _error(web, cat, _datos(cat, comentario="  ab  "))
    assert "como máximo 4000" in _error(web, cat, _datos(cat, comentario="x" * 4001))
    assert _crear(web, cat, _datos(cat, comentario="x" * 4000))


def test_p16_c2_sin_conciliado_exige_accion_owner_y_fecha(web) -> None:
    cat = preparar(web)
    for campo in ("next_action_id", "owner_id", "fecha_objetivo"):
        error = _error(web, cat, _datos(cat, **{campo: None}))
        assert "la siguiente acción, el owner y la fecha objetivo son obligatorios" in error


def test_p16_c3_stopped_exige_stopper_y_dependencia(web) -> None:
    cat = preparar(web)
    error = _error(web, cat, _datos(cat, status_id=cat["stopped"]))
    assert "el stopper y la dependencia son obligatorios" in error
    assert _crear(
        web,
        cat,
        _datos(
            cat,
            status_id=cat["stopped"],
            stopper_id=cat["stopper"],
            dependency_id=cat["dependency"],
        ),
    )


def test_p16_c4_stopper_exige_dependencia(web) -> None:
    cat = preparar(web)
    error = _error(web, cat, _datos(cat, stopper_id=cat["stopper"]))
    assert error == "Si eliges un stopper, la dependencia es obligatoria."


def test_p16_c5_fecha_objetivo_entre_hoy_y_un_ano(web) -> None:
    cat = preparar(web)
    mensaje = "La fecha objetivo debe estar entre hoy y un año a partir de hoy."
    assert _error(web, cat, _datos(cat, fecha_objetivo=HOY - timedelta(days=1))) == mensaje
    assert _error(web, cat, _datos(cat, fecha_objetivo=HOY + timedelta(days=366))) == mensaje
    assert _crear(web, cat, _datos(cat, fecha_objetivo=HOY))
    assert _crear(web, cat, _datos(cat, fecha_objetivo=HOY + timedelta(days=365)))


def test_p16_c6_conciliado_sin_otros_campos(web) -> None:
    cat = preparar(web)
    datos = DatosComentario(status_id=cat["conciliado"], comentario="Aplicado en el sistema.")
    assert _crear(web, cat, datos)


def test_p16_c8_solo_valores_activos(web) -> None:
    cat = preparar(web)
    error = _error(web, cat, _datos(cat, status_id=cat["inactivo"]))
    assert error == "Elige valores activos de los catálogos."
    assert (
        _error(web, cat, _datos(cat, owner_id=99_999)) == "Elige valores activos de los catálogos."
    )


def test_p16_c9_no_se_comenta_un_eliminado(web) -> None:
    cat = preparar(web)
    with web.fabrica.begin() as s:
        s.get(Movimiento, cat["mov"]).eliminado = True
    assert _error(web, cat, _datos(cat)) == "El movimiento está eliminado"


def _post(web, cliente, url: str, datos: dict) -> object:  # type: ignore[no-untyped-def,type-arg]
    return cliente.post(url, data={"csrf_token": web.token_sesion(cliente), **datos})


def test_p16_c7_responsable_y_fecha_del_servidor(web) -> None:
    """Aunque el cliente envíe responsable y fecha, se usan los del servidor."""
    cat = preparar(web)
    cliente = web.con_sesion("analista")
    datos = {
        "status_id": cat["conciliado"],
        "comentario": "Conciliado con el banco.",
        "responsable_id": "1",
        "fecha_comentario": "2020-01-01T00:00:00",
    }
    respuesta = _post(web, cliente, f"/registros/{cat['asig']}/comentarios", datos)
    assert respuesta.status_code == 303
    with web.fabrica() as s:
        c = s.scalars(select(Comentario)).one()
        assert c.responsable_id == usuario(s, "analista").id
        assert c.fecha_comentario == datetime(2026, 6, 15, 15, tzinfo=UTC)


def test_p16_c10_todos_ven_autor_fecha_y_hora(web) -> None:
    cat = preparar(web)
    _crear(web, cat, _datos(cat, comentario="Comentario visible para todos."))
    for rol in ("admin_bancos", "analista", "lectura"):
        html = web.con_sesion(rol).get(f"/registros/{cat['asig']}?pestana=comentarios").text
        assert "Comentario visible para todos." in html
        assert "Usuario analista" in html and "2026-06-15 15:00" in html
        tiene_formulario = 'class="comentario-nuevo"' in html
        assert tiene_formulario == (rol != "lectura")


def test_p16_c11_anular_solo_admin_con_motivo(web) -> None:
    cat = preparar(web)
    comentario_id = _crear(web, cat, _datos(cat, comentario="Comentario equivocado."))
    url = f"/registros/{cat['asig']}/comentarios/{comentario_id}/anular"
    analista = web.con_sesion("analista")
    assert _post(web, analista, url, {"motivo": "Se capturó en otra parte."}).status_code == 403
    admin = web.con_sesion("admin_bancos")
    respuesta = _post(web, admin, url, {"motivo": "corto"})
    assert respuesta.status_code == 400 and "al menos 10" in respuesta.text
    respuesta = _post(web, admin, url, {"motivo": "Se capturó en otra parte."})
    assert respuesta.status_code == 303
    base = f"/registros/{cat['asig']}?pestana=comentarios"
    assert "Comentario equivocado." not in admin.get(base).text
    html = admin.get(base + "&anulados=1").text
    assert "Comentario equivocado." in html and "Se capturó en otra parte." in html
    with web.fabrica() as s:
        c = s.get(Comentario, comentario_id)
        assert c.anulado and c.motivo_anulacion == "Se capturó en otra parte."
        assert s.scalars(select(Auditoria).where(Auditoria.accion == "COMENTARIO_ANULAR")).one()


def test_p16_no_existe_ruta_para_editar_ni_borrar_comentarios() -> None:
    rutas = [(camino, metodos) for camino, metodos, _ in rutas_api(app) if "comentario" in camino]
    assert rutas, "Debe haber rutas de comentarios"
    for camino, metodos in rutas:
        assert not metodos & {"PUT", "PATCH", "DELETE"}, camino
        if "{comentario_id}" in camino:
            assert camino.endswith("/anular"), camino


def test_p16_errores_en_pantalla_conservan_lo_capturado(web) -> None:
    cat = preparar(web)
    cliente = web.con_sesion("analista")
    datos = {"status_id": str(cat["status"][0]), "comentario": "Falta la fecha objetivo."}
    respuesta = _post(web, cliente, f"/registros/{cat['asig']}/comentarios", datos)
    assert respuesta.status_code == 400
    assert "Falta la fecha objetivo." in respuesta.text
    assert "son obligatorios" in respuesta.text


def test_fecha_objetivo_con_formato_invalido(web) -> None:
    cat = preparar(web)
    cliente = web.con_sesion("analista")
    datos = {"status_id": str(cat["conciliado"]), "comentario": "Texto", "fecha_objetivo": "15/06"}
    respuesta = _post(web, cliente, f"/registros/{cat['asig']}/comentarios", datos)
    assert respuesta.status_code == 400 and "Fecha inválida" in respuesta.text
    assert date(2026, 6, 15) == HOY
