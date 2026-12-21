"""Cambios de Prima con aprobación del administrador (ajuste del 2026-12-20).

El analista pide el cambio y el valor no cambia hasta que el administrador lo aprueba.
Etiquetas cubiertas: PRIMA_SOLICITADA, PRIMA_APROBADA, PRIMA_RECHAZADA, PRIMA_CANCELADA.
"""

import json
import re
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select

from app.db import crear_motor
from app.models.auditoria import Auditoria
from app.models.movimientos import Asignacion, SolicitudPrima
from app.services import prima_service, registro_service, separacion_service
from app.services.registro_service import DatosClasificacion
from app.services.separacion_service import ParteEntrada
from tests.integration.edicion_comun import preparar, usuario

RAIZ = Path(__file__).resolve().parents[2]


def _post(web, cliente, url: str, datos: dict | None = None):  # type: ignore[no-untyped-def,type-arg]
    return cliente.post(url, data={"csrf_token": web.token_sesion(cliente), **(datos or {})})


def _clasificar(web, cliente, asig: int, prima: str, insured: str = "Asegurado"):  # type: ignore[no-untyped-def]
    datos = {"es_prima": prima, "insured": insured}
    return _post(web, cliente, f"/registros/{asig}/clasificacion", datos)


def _prima(web, asig: int) -> str | None:
    with web.fabrica() as s:
        return s.get_one(Asignacion, asig).es_prima


def _solicitudes(web) -> list[tuple[str | None, str | None, str]]:
    with web.fabrica() as s:
        filas = s.scalars(select(SolicitudPrima).order_by(SolicitudPrima.id))
        return [(f.valor_anterior, f.valor_nuevo, f.estado) for f in filas]


def _acciones(web, accion: str) -> list[Auditoria]:
    with web.fabrica() as s:
        return list(s.scalars(select(Auditoria).where(Auditoria.accion == accion)))


def _poner_prima(web, asig: int, valor: str) -> None:
    with web.fabrica() as s:
        s.get_one(Asignacion, asig).es_prima = valor
        s.commit()


def _ids_pendientes(web) -> list[int]:
    with web.fabrica() as s:
        consulta = select(SolicitudPrima.id).where(SolicitudPrima.estado == "pendiente")
        return list(s.scalars(consulta))


def test_regla_de_aprobacion() -> None:
    assert not prima_service.requiere_aprobacion(None, "Prima")  # clasificación diaria
    assert prima_service.requiere_aprobacion(None, "No Prima")
    assert prima_service.requiere_aprobacion("Prima", "No Prima")
    assert prima_service.requiere_aprobacion("Prima", None)
    assert prima_service.requiere_aprobacion("No Prima", "Prima")
    assert not prima_service.requiere_aprobacion("Prima", "Prima")


def test_analista_de_vacio_a_prima_es_directo(web) -> None:
    cat = preparar(web)
    cliente = web.con_sesion("analista")
    assert _clasificar(web, cliente, cat["asig"], "Prima").status_code == 303
    assert _prima(web, cat["asig"]) == "Prima"
    assert _solicitudes(web) == []


def test_analista_a_no_prima_queda_pendiente_y_no_cambia(web) -> None:
    cat = preparar(web)
    _poner_prima(web, cat["asig"], "Prima")
    cliente = web.con_sesion("analista")
    respuesta = cliente.post(
        f"/registros/{cat['asig']}/clasificacion",
        data={
            "csrf_token": web.token_sesion(cliente),
            "es_prima": "No Prima",
            "insured": "Asegurado",
        },
        headers={"HX-Request": "true"},
    )
    assert respuesta.status_code == 200
    assert "pendiente" in respuesta.text and "administrador" in respuesta.text
    assert _prima(web, cat["asig"]) == "Prima"  # hasta no ser aceptada no existe el cambio
    assert _solicitudes(web) == [("Prima", "No Prima", "pendiente")]
    (fila,) = _acciones(web, "PRIMA_SOLICITADA")
    assert fila.entidad_id == cat["asig"] and json.loads(fila.despues)["es_prima"] == "No Prima"
    # El insured sí se guardó; la auditoría de la edición no menciona Prima.
    (edicion,) = _acciones(web, "ASIG_EDITAR")
    assert "es_prima" not in json.loads(edicion.despues)
    # El panel avisa del cambio pendiente.
    panel = cliente.get(f"/registros/{cat['asig']}").text
    assert "Cambio a «No Prima» pendiente de aprobación" in panel
    # El analista no ve ni usa la pantalla de aprobación.
    assert cliente.get("/solicitudes-prima").status_code == 403
    ids = _ids_pendientes(web)
    datos = {"solicitud_id": str(ids[0]), "accion": "aprobar"}
    assert _post(web, cliente, "/solicitudes-prima/resolver", datos).status_code == 403
    assert _prima(web, cat["asig"]) == "Prima"


def test_pedir_otra_vez_reemplaza_y_repetir_no_duplica(web) -> None:
    cat = preparar(web)
    _poner_prima(web, cat["asig"], "Prima")
    cliente = web.con_sesion("analista")
    _clasificar(web, cliente, cat["asig"], "No Prima")
    _clasificar(web, cliente, cat["asig"], "No Prima")
    assert _solicitudes(web) == [("Prima", "No Prima", "pendiente")]
    _clasificar(web, cliente, cat["asig"], "")
    assert _solicitudes(web) == [("Prima", "No Prima", "cancelada"), ("Prima", None, "pendiente")]
    assert len(_acciones(web, "PRIMA_CANCELADA")) == 1


def test_admin_aprueba_y_el_cambio_se_aplica(web) -> None:
    cat = preparar(web)
    _poner_prima(web, cat["asig"], "Prima")
    _clasificar(web, web.con_sesion("analista"), cat["asig"], "No Prima")
    admin = web.con_sesion("admin_bancos")
    assert "1</strong> cambio de Prima por aprobar" in admin.get("/").text
    assert '<a href="/solicitudes-prima"' in admin.get("/cuenta").text
    pagina = admin.get("/solicitudes-prima")
    assert pagina.status_code == 200 and "u.analista" in pagina.text
    (sid,) = re.findall(r'name="solicitud_id" value="(\d+)"', pagina.text)
    respuesta = _post(
        web, admin, "/solicitudes-prima/resolver", {"solicitud_id": sid, "accion": "aprobar"}
    )
    assert respuesta.status_code == 303
    assert _prima(web, cat["asig"]) == "No Prima"
    assert _solicitudes(web) == [("Prima", "No Prima", "aprobada")]
    (fila,) = _acciones(web, "PRIMA_APROBADA")
    assert json.loads(fila.antes) == {"es_prima": "Prima"}
    with web.fabrica() as s:
        solicitud = s.get_one(SolicitudPrima, int(sid))
        assert solicitud.resuelto_por_id == usuario(s, "admin_bancos").id
        assert solicitud.resuelto_en is not None
    assert "No hay cambios de Prima pendientes" in admin.get("/solicitudes-prima").text


def test_admin_rechaza_y_no_cambia(web) -> None:
    cat = preparar(web)
    _poner_prima(web, cat["asig"], "Prima")
    _clasificar(web, web.con_sesion("analista"), cat["asig"], "No Prima")
    admin = web.con_sesion("admin_bancos")
    (sid,) = _ids_pendientes(web)
    datos = {"solicitud_id": str(sid), "accion": "rechazar", "nota": "Sí es prima del broker"}
    assert _post(web, admin, "/solicitudes-prima/resolver", datos).status_code == 303
    assert _prima(web, cat["asig"]) == "Prima"
    assert _solicitudes(web) == [("Prima", "No Prima", "rechazada")]
    (fila,) = _acciones(web, "PRIMA_RECHAZADA")
    assert fila.detalle == "Sí es prima del broker"
    # Una ya resuelta no se vuelve a aprobar.
    datos = {"solicitud_id": str(sid), "accion": "aprobar"}
    respuesta = _post(web, admin, "/solicitudes-prima/resolver", datos)
    assert "ya estaba rechazada" in respuesta.text
    assert _prima(web, cat["asig"]) == "Prima"


def test_resolver_sin_marcar_o_accion_invalida(web) -> None:
    preparar(web)
    admin = web.con_sesion("admin_bancos")
    assert (
        _post(web, admin, "/solicitudes-prima/resolver", {"accion": "aprobar"}).status_code == 400
    )
    datos = {"solicitud_id": "1", "accion": "borrar"}
    assert _post(web, admin, "/solicitudes-prima/resolver", datos).status_code == 400


def test_no_se_aprueba_si_prima_cambio_despues(web) -> None:
    cat = preparar(web)
    _poner_prima(web, cat["asig"], "Prima")
    with web.fabrica() as s:
        a = s.get_one(Asignacion, cat["asig"])
        prima_service.solicitar(s, a, "No Prima", usuario(s, "analista"))
        s.commit()
    _poner_prima(web, cat["asig"], "No Prima")  # cambió por otra vía después de pedirse
    _poner_prima(web, cat["asig"], "Prima")
    _poner_prima(web, cat["asig"], "No Prima")
    with web.fabrica() as s:
        resultado = prima_service.aprobar(s, _ids_pendientes(web), usuario(s, "admin_bancos"))
        s.commit()
    assert resultado.hechas == 0 and "cambió desde que se pidió" in resultado.errores[0]
    assert _solicitudes(web)[0][2] == "pendiente"


def test_cambio_directo_del_admin_cancela_la_pendiente(web) -> None:
    cat = preparar(web)
    _poner_prima(web, cat["asig"], "Prima")
    _clasificar(web, web.con_sesion("analista"), cat["asig"], "No Prima")
    admin = web.con_sesion("admin_bancos")
    assert _clasificar(web, admin, cat["asig"], "No Prima").status_code == 303
    assert _prima(web, cat["asig"]) == "No Prima"
    assert _solicitudes(web) == [("Prima", "No Prima", "cancelada")]


def test_separacion_del_analista_pide_aprobacion(web) -> None:
    cat = preparar(web)
    lob = cat["lob"][0]
    _poner_prima(web, cat["asig"], "Prima")
    with web.fabrica() as s:
        partes = separacion_service.guardar_separacion(
            s,
            cat["mov"],
            [
                ParteEntrada(id=cat["asig"], lob_id=lob, insured="A", monto="60", es_prima="Prima"),
                ParteEntrada(lob_id=lob, insured="B", monto="40", es_prima="No Prima"),
            ],
            usuario(s, "analista"),
            puede_aprobar_prima=False,
        )
        s.commit()
        nueva = partes[1].id
    assert _prima(web, nueva) is None  # la parte nueva queda vacía hasta la aprobación
    assert _solicitudes(web) == [(None, "No Prima", "pendiente")]
    with web.fabrica() as s:
        separacion_service.guardar_separacion(
            s,
            cat["mov"],
            [
                ParteEntrada(id=cat["asig"], lob_id=lob, insured="A", monto="60", es_prima=None),
                ParteEntrada(id=nueva, lob_id=lob, insured="B", monto="40", es_prima="No Prima"),
            ],
            usuario(s, "analista"),
            puede_aprobar_prima=False,
        )
        s.commit()
    assert _prima(web, cat["asig"]) == "Prima"
    assert set(_solicitudes(web)) == {
        (None, "No Prima", "pendiente"),
        ("Prima", None, "pendiente"),
    }
    # Quitar la parte cancela su solicitud.
    with web.fabrica() as s:
        separacion_service.guardar_separacion(
            s,
            cat["mov"],
            [ParteEntrada(id=cat["asig"], lob_id=lob, insured="A", monto="100", es_prima=None)],
            usuario(s, "analista"),
            puede_aprobar_prima=False,
        )
        s.commit()
    estados = {(anterior, nuevo): estado for anterior, nuevo, estado in _solicitudes(web)}
    assert estados == {(None, "No Prima"): "cancelada", ("Prima", None): "pendiente"}
    with web.fabrica() as s:
        quitada = s.scalars(
            select(SolicitudPrima).where(SolicitudPrima.valor_anterior.is_(None))
        ).one()
        assert quitada.nota_resolucion == "La parte se quitó al separar"


def test_servicio_sin_permiso_y_sin_otro_cambio_no_es_error(web) -> None:
    """Pedir solo el cambio de Prima no dispara «sin cambios»."""
    cat = preparar(web)
    _poner_prima(web, cat["asig"], "Prima")
    with web.fabrica() as s:
        registro_service.editar_clasificacion(
            s,
            cat["asig"],
            DatosClasificacion(es_prima="No Prima"),
            usuario(s, "analista"),
            puede_aprobar_prima=False,
        )
        s.commit()
    assert _acciones(web, "ASIG_EDITAR") == []
    assert _solicitudes(web) == [("Prima", "No Prima", "pendiente")]


def test_migracion_0003_sube_y_baja(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    config = Config(str(RAIZ / "alembic.ini"))
    config.set_main_option("script_location", str(RAIZ / "migrations"))
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "0002")
    motor = crear_motor(url)
    assert "solicitudes_prima" not in inspect(motor).get_table_names()
    command.upgrade(config, "0003")
    assert "solicitudes_prima" in inspect(motor).get_table_names()
    command.downgrade(config, "0002")
    assert "solicitudes_prima" not in inspect(motor).get_table_names()
    motor.dispose()
