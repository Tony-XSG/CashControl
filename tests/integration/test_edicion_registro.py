"""Clasificación, Por confirmar, datos del banco (B8.5), eliminar y restaurar (B8.6),
P12 con la eliminación real y P22 (auditoría de cada servicio que escribe)."""

import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.models.auditoria import Auditoria
from app.models.movimientos import Asignacion, Movimiento
from app.services import (
    comentarios_service,
    registro_service,
    separacion_service,
)
from app.services.comentarios_service import DatosComentario
from app.services.registro_service import DatosBanco, DatosClasificacion
from app.services.separacion_service import ParteEntrada
from app.services.validacion import ErrorEdicion
from tests.conftest import PASSWORD_PRUEBA
from tests.integration.edicion_comun import preparar, usuario
from tests.integration.test_carga_diaria import _cargar, _previa, archivo, fila_banco
from tests.sinteticos import crear_movimiento

MOTIVO = "Corrección pedida por Tesorería."


def _post(web, cliente, url: str, datos: dict | None = None):  # type: ignore[no-untyped-def,type-arg]
    return cliente.post(url, data={"csrf_token": web.token_sesion(cliente), **(datos or {})})


def _auditoria(web, accion: str) -> list[Auditoria]:  # type: ignore[no-untyped-def]
    with web.fabrica() as s:
        return list(s.scalars(select(Auditoria).where(Auditoria.accion == accion)))


# --- Clasificación ------------------------------------------------------------------------


def test_clasificar_guarda_y_audita_solo_lo_que_cambia(web) -> None:
    cat = preparar(web)
    cliente = web.con_sesion("analista")
    datos = {
        "lob_id": str(cat["lob"][1]),
        "es_prima": "Prima",
        "policy_number": "POL-001",
        "insured": "Asegurado Nuevo",
    }
    respuesta = _post(web, cliente, f"/registros/{cat['asig']}/clasificacion", datos)
    assert respuesta.status_code == 303
    with web.fabrica() as s:
        a = s.get(Asignacion, cat["asig"])
        assert (a.lob_id, a.es_prima, a.insured) == (cat["lob"][1], "Prima", "Asegurado Nuevo")
        # Cambio 1, sección 4: quién y cuándo identificó la LoB.
        assert a.lob_asignado_en is not None
        assert a.lob_asignado_por_id == usuario(s, "analista").id
        assert a.ref_asignada_en is None
    (fila,) = _auditoria(web, "ASIG_EDITAR")
    assert json.loads(fila.antes) == {
        "lob": None,
        "es_prima": None,
        "policy_number": None,
        "insured": None,
    }
    assert json.loads(fila.despues)["lob"] == "LOB PRUEBA B"
    assert "sin_comprobante" not in json.loads(fila.despues)


def test_clasificar_no_escribe_referencia_ni_sin_comprobante(web) -> None:
    """Cambio 1: la clasificación ya no tiene esos campos; el administrador usa Cambiar."""
    assert "referencia_adicional_id" not in DatosClasificacion.__dataclass_fields__
    assert "sin_comprobante" not in DatosClasificacion.__dataclass_fields__
    cat = preparar(web)
    cliente = web.con_sesion("admin_bancos")
    datos = {"insured": "X", "referencia_adicional_id": str(cat["ref"][0])}
    respuesta = _post(web, cliente, f"/registros/{cat['asig']}/clasificacion", datos)
    assert respuesta.status_code == 400 and "botón Cambiar" in respuesta.text
    with web.fabrica() as s:
        assert s.get(Asignacion, cat["asig"]).referencia_adicional_id is None


def test_clasificar_sin_cambios_y_parte_de_separacion_sin_insured(web) -> None:
    cat = preparar(web)
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="No hay cambios"):
        registro_service.editar_clasificacion(
            s, cat["asig"], DatosClasificacion(), usuario(s, "analista")
        )
    with web.fabrica.begin() as s:
        mov = crear_movimiento(
            s,
            date(2026, 6, 2),
            [{"lob_id": cat["lob"][0], "insured": "A"}, {"lob_id": cat["lob"][0], "insured": "B"}],
        )
        parte = mov.asignaciones[0].id
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="exige LoB e Insured"):
        registro_service.editar_clasificacion(
            s, parte, DatosClasificacion(lob_id=cat["lob"][0]), usuario(s, "analista")
        )


def test_lectura_no_ve_formularios_ni_puede_clasificar(web) -> None:
    cat = preparar(web)
    cliente = web.con_sesion("lectura")
    html = cliente.get(f"/registros/{cat['asig']}").text
    for texto in ("Clasificar", "Editar datos del banco", "Eliminar movimiento", "Marcar Por"):
        assert texto not in html
    respuesta = _post(web, cliente, f"/registros/{cat['asig']}/clasificacion", {"insured": "X"})
    assert respuesta.status_code == 403


def test_analista_ve_clasificar_pero_no_banco_ni_eliminar(web) -> None:
    cat = preparar(web)
    html = web.con_sesion("analista").get(f"/registros/{cat['asig']}").text
    assert "Clasificar" in html and "Marcar Por confirmar" in html
    assert "Editar datos del banco" not in html and "Eliminar movimiento" not in html
    html = web.con_sesion("admin_bancos").get(f"/registros/{cat['asig']}").text
    assert "Editar datos del banco" in html and "Eliminar movimiento" in html


# --- Por confirmar (K7) -------------------------------------------------------------------


def test_por_confirmar_se_activa_y_quita_con_auditoria(web) -> None:
    cat = preparar(web)
    cliente = web.con_sesion("analista")
    url = f"/registros/{cat['asig']}/por-confirmar"
    assert _post(web, cliente, url, {"valor": "1"}).status_code == 303
    assert _post(web, cliente, url, {"valor": "0"}).status_code == 303
    filas = _auditoria(web, "MOV_POR_CONFIRMAR")
    assert [json.loads(f.despues) for f in filas] == [
        {"por_confirmar": True},
        {"por_confirmar": False},
    ]
    with web.fabrica.begin() as s:
        s.get(Movimiento, cat["mov"]).monto_confirmado = True
    respuesta = _post(web, cliente, url, {"valor": "1"})
    assert respuesta.status_code == 400 and "ya fue confirmado" in respuesta.text


# --- Datos del banco (B8.5) ---------------------------------------------------------------


def _banco(**cambios: str) -> DatosBanco:
    base = {
        "account": "1234",
        "post_date": "2026-06-01",
        "monto": "100.00",
        "reference": "REF-CORREGIDA",
        "motivo": MOTIVO,
    }
    return DatosBanco(**{**base, **cambios})


def _editar_banco(web, mov_id: int, datos: DatosBanco) -> None:  # type: ignore[no-untyped-def]
    with web.fabrica() as s:
        registro_service.editar_banco(s, mov_id, datos, usuario(s, "admin_bancos"))
        s.commit()


def test_editar_banco_exige_motivo_y_audita_sin_tocar_el_hash(web) -> None:
    cat = preparar(web)
    with web.fabrica() as s:
        hash_antes = s.get(Movimiento, cat["mov"]).hash_clave
    with pytest.raises(ErrorEdicion, match="al menos 10"):
        _editar_banco(web, cat["mov"], _banco(motivo="corto"))
    _editar_banco(web, cat["mov"], _banco())
    with web.fabrica() as s:
        m = s.get(Movimiento, cat["mov"])
        assert (m.reference, m.account, m.hash_clave) == ("REF-CORREGIDA", 1234, hash_antes)
    (fila,) = _auditoria(web, "MOV_EDITAR")
    assert fila.detalle == MOTIVO
    assert json.loads(fila.despues) == {"account": 1234, "reference": "REF-CORREGIDA"}


def test_editar_banco_monto_con_una_parte_actualiza_la_asignacion(web) -> None:
    cat = preparar(web)
    _editar_banco(web, cat["mov"], _banco(monto="1,250.50"))
    with web.fabrica() as s:
        assert s.get(Movimiento, cat["mov"]).monto_original_centavos == 125_050
        assert s.get(Asignacion, cat["asig"]).monto_centavos == 125_050
    (fila,) = _auditoria(web, "MOV_EDITAR")
    assert json.loads(fila.antes)["monto_original"] == "100.00"
    assert json.loads(fila.despues)["monto_original"] == "1250.50"


def test_editar_banco_monto_con_separacion_o_confirmado_se_rechaza(web) -> None:
    cat = preparar(web)
    with web.fabrica.begin() as s:
        separado = crear_movimiento(
            s, date(2026, 6, 2), [{"monto_centavos": 5_000}, {"monto_centavos": 5_000}]
        ).id
        s.get(Movimiento, cat["mov"]).monto_confirmado = True
    for mov in (separado, cat["mov"]):
        with pytest.raises(ErrorEdicion, match="Reabre la confirmación y reajusta"):
            _editar_banco(web, mov, _banco(monto="90.00", post_date="2026-06-02"))


def test_editar_banco_valida_fecha_y_account(web) -> None:
    cat = preparar(web)
    with pytest.raises(ErrorEdicion) as info:
        _editar_banco(web, cat["mov"], _banco(post_date="2026-07-01", account="12345"))
    assert "Post Date no puede ser futura." in info.value.errores
    assert "Account debe tener hasta 4 dígitos." in info.value.errores


def test_editar_banco_por_pantalla_solo_admin(web) -> None:
    cat = preparar(web)
    datos = {k: v for k, v in vars(_banco()).items() if v is not None}
    url = f"/registros/{cat['asig']}/banco"
    assert _post(web, web.con_sesion("analista"), url, datos).status_code == 403
    assert _post(web, web.con_sesion("admin_bancos"), url, datos).status_code == 303


def test_p10_tras_editar_referencia_el_archivo_original_no_duplica(web, tmp_path: Path) -> None:
    """B8.5: como el hash no se recalcula, la fila original del banco se reconoce."""
    preparar(web)
    ruta = archivo(tmp_path / "dia.xlsx", [fila_banco(1, Reference="REF-BANCO-1")])
    with web.fabrica() as s:
        _cargar(s, ruta)
        mov = s.scalars(select(Movimiento).where(Movimiento.reference == "REF-BANCO-1")).one()
        datos = _banco(
            account="1234",
            post_date=mov.post_date.isoformat(),
            monto="1001.00",
            reference="REF-EDITADA",
        )
        registro_service.editar_banco(s, mov.id, datos, usuario(s, "admin_bancos"))
        s.commit()
    with web.fabrica() as s:
        carga = _previa(s, ruta)
        assert (carga.movs_nuevos, carga.movs_omitidos_exactos) == (0, 1)


# --- Eliminar y restaurar (B8.6) y P12 ----------------------------------------------------


def test_eliminar_exige_motivo_y_restaurar_audita(web) -> None:
    cat = preparar(web)
    admin = web.con_sesion("admin_bancos")
    url = f"/registros/{cat['asig']}"
    clave = {"mi_password": PASSWORD_PRUEBA}
    respuesta = _post(web, admin, url + "/eliminar", {"motivo": "", **clave})
    assert respuesta.status_code == 400
    # B10.14: eliminar y restaurar exigen volver a escribir la contraseña propia.
    respuesta = _post(web, admin, url + "/eliminar", {"motivo": MOTIVO, "mi_password": "otra"})
    assert respuesta.status_code == 400 and "Tu contraseña no es correcta." in respuesta.text
    assert _post(web, admin, url + "/eliminar", {"motivo": MOTIVO, **clave}).status_code == 303
    with web.fabrica() as s:
        m = s.get(Movimiento, cat["mov"])
        assert m.eliminado and m.motivo_eliminacion == MOTIVO and m.eliminado_por_id
    # Analista y lectura ya no lo ven; el administrador sí, con el botón Restaurar.
    assert web.con_sesion("analista").get(url).status_code == 404
    assert "Restaurar movimiento" in admin.get(url).text
    assert _post(web, admin, url + "/restaurar").status_code == 400
    assert _post(web, admin, url + "/restaurar", clave).status_code == 303
    with web.fabrica() as s:
        m = s.get(Movimiento, cat["mov"])
        assert not m.eliminado and m.motivo_eliminacion is None
    (eliminar,) = _auditoria(web, "MOV_ELIMINAR")
    (restaurar,) = _auditoria(web, "MOV_RESTAURAR")
    assert eliminar.detalle == MOTIVO
    assert json.loads(restaurar.antes)["motivo_eliminacion"] == MOTIVO


def test_eliminado_no_se_edita(web) -> None:
    cat = preparar(web)
    with web.fabrica() as s:
        registro_service.eliminar(s, cat["mov"], MOTIVO, usuario(s, "admin_bancos"))
        s.commit()
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="eliminado"):
        registro_service.editar_clasificacion(
            s, cat["asig"], DatosClasificacion(insured="X"), usuario(s, "admin_bancos")
        )


def test_p12_eliminado_por_el_admin_no_vuelve(web, tmp_path: Path) -> None:
    preparar(web)
    ruta = archivo(tmp_path / "dia.xlsx", [fila_banco(n) for n in range(1, 4)])
    with web.fabrica() as s:
        _cargar(s, ruta)
        mov_id = s.scalar(select(func.max(Movimiento.id)))
        registro_service.eliminar(s, mov_id, MOTIVO, usuario(s, "admin_bancos"))
        s.commit()
    with web.fabrica() as s:
        carga = _previa(s, ruta)
        assert carga.movs_nuevos == 0
        assert (carga.movs_omitidos_eliminados, carga.movs_omitidos_exactos) == (1, 2)


# --- P22: cada servicio que escribe deja su fila de auditoría -----------------------------


def test_p22_cada_servicio_de_edicion_deja_su_auditoria(web) -> None:
    cat = preparar(web)
    lob = cat["lob"][0]
    with web.fabrica() as s:
        u = usuario(s, "admin_bancos")
        operaciones = [
            (
                "ASIG_EDITAR",
                lambda: registro_service.editar_clasificacion(
                    s, cat["asig"], DatosClasificacion(lob_id=lob, insured="A"), u
                ),
            ),
            (
                "MOV_POR_CONFIRMAR",
                lambda: registro_service.cambiar_por_confirmar(s, cat["mov"], True, u),
            ),
            (
                "ASIG_SEPARAR",
                lambda: separacion_service.guardar_separacion(
                    s,
                    cat["mov"],
                    [
                        ParteEntrada(id=cat["asig"], lob_id=lob, insured="A", monto="60"),
                        ParteEntrada(lob_id=lob, insured="B", monto="40"),
                    ],
                    u,
                ),
            ),
            (
                "COMENTARIO_CREAR",
                lambda: comentarios_service.crear(
                    s,
                    cat["asig"],
                    DatosComentario(status_id=cat["conciliado"], comentario="Listo."),
                    u,
                ),
            ),
            (
                "MOV_EDITAR",
                lambda: registro_service.editar_banco(s, cat["mov"], _banco(reference="OTRA"), u),
            ),
            ("MOV_ELIMINAR", lambda: registro_service.eliminar(s, cat["mov"], MOTIVO, u)),
            ("MOV_RESTAURAR", lambda: registro_service.restaurar(s, cat["mov"], u)),
        ]
        for accion, operacion in operaciones:
            antes = s.scalar(select(func.count()).where(Auditoria.accion == accion))
            operacion()
            s.flush()
            despues = s.scalar(select(func.count()).where(Auditoria.accion == accion))
            assert despues == antes + 1, accion
            fila = s.scalars(
                select(Auditoria).where(Auditoria.accion == accion).order_by(Auditoria.id.desc())
            ).first()
            assert fila.movimiento_id == cat["mov"] and fila.usuario_id == u.id, accion
        comentario = s.scalars(
            select(Auditoria.entidad_id).where(Auditoria.accion == "COMENTARIO_CREAR")
        ).one()
        comentarios_service.anular(s, comentario, cat["asig"], MOTIVO, u)
        s.flush()
        assert s.scalar(select(func.count()).where(Auditoria.accion == "COMENTARIO_ANULAR")) == 1
        s.commit()


def test_p22_una_falla_no_deja_cambios_ni_auditoria(web) -> None:
    """Si la operación se rechaza, no queda ni el cambio ni su fila de auditoría."""
    cat = preparar(web)
    cliente = web.con_sesion("analista")
    datos = {"insured": "Asegurado", "es_prima": "Prima mala"}
    assert _post(web, cliente, f"/registros/{cat['asig']}/clasificacion", datos).status_code == 400
    assert _auditoria(web, "ASIG_EDITAR") == []


def test_p22_historial_lo_ve_lectura(web) -> None:
    cat = preparar(web)
    _post(
        web,
        web.con_sesion("analista"),
        f"/registros/{cat['asig']}/clasificacion",
        {"insured": "Asegurado Visible"},
    )
    html = web.con_sesion("lectura").get(f"/registros/{cat['asig']}?pestana=historial").text
    assert "ASIG_EDITAR" in html and "Asegurado Visible" in html
    assert "testclient" not in html  # sin IP ni navegador
