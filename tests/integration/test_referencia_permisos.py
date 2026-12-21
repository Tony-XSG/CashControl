"""Cambio 1, CR-2: Additional Reference y sin comprobante solo para el administrador.

P26 (permisos del campo en todas las rutas), P27 (cambio individual con contraseña y motivo),
P32 (estados del cierre) y P33 (integridad de totales). Todos los datos son inventados.
"""

import json
import re
from pathlib import Path
from urllib.parse import urlencode

import pytest
from sqlalchemy import func, select

from app import reloj
from app.main import app
from app.models.auditoria import Auditoria
from app.models.catalogos import CatLob, CatReferenciaAdicional
from app.models.movimientos import Asignacion, Movimiento
from app.models.usuarios import Sesion, Usuario
from app.security.permisos import rutas_api
from app.services import referencia_service, registro_service, separacion_service
from app.services.registro_service import DatosBanco
from app.services.separacion_service import ParteEntrada
from app.services.validacion import ErrorEdicion
from tests.conftest import PASSWORD_PRUEBA
from tests.integration.edicion_comun import preparar, usuario
from tests.sinteticos import crear_movimiento

MOTIVO = "Ajuste pedido por Tesorería en el cierre."
RAIZ = Path(__file__).resolve().parents[2]
FORM = {"Content-Type": "application/x-www-form-urlencoded"}


def _post(web, cliente, url: str, datos: dict | None = None, **opciones):  # type: ignore[no-untyped-def,type-arg]
    return cliente.post(
        url, data={"csrf_token": web.token_sesion(cliente), **(datos or {})}, **opciones
    )


def _filas(web, accion: str) -> list[Auditoria]:  # type: ignore[no-untyped-def]
    with web.fabrica() as s:
        return list(s.scalars(select(Auditoria).where(Auditoria.accion == accion)))


def _cierre(s, valor: str, codigo: str, numero: int, estado: str = "abierto") -> int:  # type: ignore[no-untyped-def]
    ref = CatReferenciaAdicional(
        valor=valor,
        lob_codigo=codigo,
        numero_b=numero,
        periodo="2026-06",
        estado=estado,
        origen="cierre",
    )
    s.add(ref)
    s.flush()
    return ref.id


def preparar_cierres(web) -> dict:  # type: ignore[no-untyped-def,type-arg]
    """LoB A con código LPA y LoB B con LPB; cierres abiertos y uno cerrado.

    El movimiento de preparar (100.00, una parte) queda con la LoB A y sin referencia.
    """
    cat = preparar(web)
    with web.fabrica.begin() as s:
        s.get(CatLob, cat["lob"][0]).codigo_cierre = "LPA"
        s.get(CatLob, cat["lob"][1]).codigo_cierre = "LPB"
        s.get(Asignacion, cat["asig"]).lob_id = cat["lob"][0]
        cat["a1"] = _cierre(s, "LPA B1 06-26", "LPA", 1)
        cat["a2"] = _cierre(s, "LPA B2 06-26", "LPA", 2)
        cat["a3"] = _cierre(s, "LPA B3 06-26", "LPA", 3, "cerrado")
        cat["b1"] = _cierre(s, "LPB B1 06-26", "LPB", 1)
    return cat


def _poner(web, asignacion_id: int, ref: int | None = None, sin: bool = False) -> None:  # type: ignore[no-untyped-def]
    with web.fabrica.begin() as s:
        a = s.get(Asignacion, asignacion_id)
        a.referencia_adicional_id, a.sin_comprobante = ref, sin


def _estado_asignacion(web, asignacion_id: int) -> tuple:  # type: ignore[no-untyped-def,type-arg]
    with web.fabrica() as s:
        a = s.get(Asignacion, asignacion_id)
        return a.referencia_adicional_id, a.sin_comprobante, a.monto_centavos


# --- P26: permisos del campo --------------------------------------------------------------


def _rutas_del_registro() -> list[str]:
    """Toda ruta POST del panel del registro (las que reciben campos de una asignación)."""
    caminos = []
    for efectiva, metodos, _ in rutas_api(app):
        if "POST" in metodos and efectiva.startswith("/registros/{asignacion_id}/"):
            camino = re.sub(r"\{comentario_id\}", "1", efectiva)
            caminos.append(camino)
    return sorted(caminos)


def test_p26_la_lista_de_rutas_cubre_el_panel() -> None:
    rutas = _rutas_del_registro()
    for parte in (
        "clasificacion",
        "por-confirmar",
        "separacion",
        "comentarios",
        "comentarios/{comentario_id}",
        "banco",
        "eliminar",
        "restaurar",
        "confirmar",
        "reabrir",
        "referencia",
    ):
        nombre = parte.split("/")[0]
        assert any(f"/{nombre}" in r for r in rutas), parte


def test_p26_solo_edicion_lee_los_campos_protegidos() -> None:
    """Ninguna otra ruta (ni API) recibe referencia_adicional_id ni sin_comprobante."""
    for ruta in (RAIZ / "app" / "routers").glob("*.py"):
        texto = ruta.read_text(encoding="utf-8")
        if ruta.name in ("edicion.py", "registros.py"):
            continue
        assert "referencia_adicional_id" not in texto, ruta.name
        assert "sin_comprobante" not in texto, ruta.name
    # registros.py solo los muestra (GET); no tiene rutas POST que los lean.
    registros = (RAIZ / "app" / "routers" / "registros.py").read_text(encoding="utf-8")
    assert 'form.get("referencia_adicional_id")' not in registros


@pytest.mark.parametrize("rol", ["analista", "lectura"])
@pytest.mark.parametrize("campo", ["referencia", "sin_comprobante"])
def test_p26_analista_y_lectura_reciben_403_en_todas_las_rutas(web, rol: str, campo: str) -> None:
    cat = preparar_cierres(web)
    cliente = web.con_sesion(rol)
    datos = {
        "parte_id": str(cat["asig"]),
        "lob_id": str(cat["lob"][0]),
        "es_prima": "",
        "referencia_adicional_id": str(cat["a1"]) if campo == "referencia" else "",
        "sin_comprobante": "1" if campo == "sin_comprobante" else "0",
        "policy_number": "",
        "insured": "Asegurado",
        "monto": "100.00",
        "valor": "1",
        "comentario": "Comentario de prueba",
        "motivo": MOTIVO,
        "mi_password": PASSWORD_PRUEBA,
        "asunto": "Asunto de prueba",
    }
    antes = _estado_asignacion(web, cat["asig"])
    for camino in _rutas_del_registro():
        url = camino.replace("{asignacion_id}", str(cat["asig"]))
        respuesta = _post(web, cliente, url, datos)
        assert respuesta.status_code == 403, url
    assert _estado_asignacion(web, cat["asig"]) == antes
    for accion in ("REFADIC_ASIGNADA", "SIN_COMPROBANTE_MARCADO", "ASIG_EDITAR", "ASIG_SEPARAR"):
        assert _filas(web, accion) == []


def test_p26_el_valor_actual_sin_cambios_no_da_error(web) -> None:
    cat = preparar_cierres(web)
    _poner(web, cat["asig"], cat["a1"])
    cliente = web.con_sesion("analista")
    base = f"/registros/{cat['asig']}"
    mismos = {
        "referencia_adicional_id": str(cat["a1"]),
        "sin_comprobante": "",
        "lob_id": str(cat["lob"][0]),
    }
    respuesta = _post(web, cliente, f"{base}/clasificacion", {**mismos, "insured": "Nuevo"})
    assert respuesta.status_code == 303
    assert _post(web, cliente, f"{base}/por-confirmar", {**mismos, "valor": "1"}).status_code == 303
    assert _estado_asignacion(web, cat["asig"])[:2] == (cat["a1"], False)


def test_p26_separacion_del_analista_con_valores_vacios_es_valida(web) -> None:
    cat = preparar_cierres(web)
    cliente = web.con_sesion("analista")
    datos = [
        ("parte_id", str(cat["asig"])),
        ("parte_id", ""),
        *[("lob_id", str(cat["lob"][0]))] * 2,
        *[("es_prima", "")] * 2,
        *[("referencia_adicional_id", "")] * 2,
        *[("sin_comprobante", "0")] * 2,
        *[("policy_number", "")] * 2,
        ("insured", "Uno"),
        ("insured", "Dos"),
        ("monto", "60.00"),
        ("monto", "40.00"),
        ("csrf_token", web.token_sesion(cliente)),
    ]
    respuesta = cliente.post(
        f"/registros/{cat['asig']}/separacion", content=urlencode(datos), headers=FORM
    )
    assert respuesta.status_code == 303
    assert len(_filas(web, "ASIG_SEPARAR")) == 1


def test_p26_con_htmx_el_403_muestra_el_mensaje_en_el_panel_y_se_audita(web) -> None:
    cat = preparar_cierres(web)
    cliente = web.con_sesion("analista")
    respuesta = _post(
        web,
        cliente,
        f"/registros/{cat['asig']}/clasificacion",
        {"sin_comprobante": "1", "insured": "X"},
        headers={"HX-Request": "true"},
    )
    assert respuesta.status_code == 403
    assert referencia_service.MSG_SOLO_ADMIN in respuesta.text
    assert "panel-registro" in respuesta.text and "<html" not in respuesta.text
    (fila,) = _filas(web, "ACCESO_DENEGADO")
    assert "clasificacion" in fila.detalle
    assert _filas(web, "ASIG_EDITAR") == []


def test_p26_candado_para_analista_y_lectura_y_cambiar_para_el_administrador(web) -> None:
    cat = preparar_cierres(web)
    _poner(web, cat["asig"], cat["a1"])
    for rol in ("analista", "lectura"):
        cliente = web.con_sesion(rol)
        for pestana in ("detalle", "separacion"):
            html = cliente.get(f"/registros/{cat['asig']}?pestana={pestana}").text
            assert "🔒" in html, (rol, pestana)
            assert "Cambiar Additional Reference" not in html
            assert 'select name="referencia_adicional_id"' not in html
    html = web.con_sesion("admin_bancos").get(f"/registros/{cat['asig']}").text
    assert "Cambiar Additional Reference" in html
    # Solo cierres abiertos de la línea: LPA B1 (actual) y LPA B2; ni el cerrado ni LPB.
    formulario = html.split("Cambiar Additional Reference", 1)[1].split("</form>", 1)[0]
    assert "LPA B2 06-26" in formulario
    assert "LPA B3 06-26" not in formulario and "LPB B1 06-26" not in formulario


# --- P27: cambio individual ---------------------------------------------------------------


def _cambiar(web, cliente, asignacion_id: int, **datos: str):  # type: ignore[no-untyped-def]
    return _post(web, cliente, f"/registros/{asignacion_id}/referencia", datos)


def _intentos(web, rol: str) -> int:  # type: ignore[no-untyped-def]
    with web.fabrica() as s:
        return usuario(s, rol).intentos_fallidos


def test_p27_sin_contrasena_o_incorrecta_se_rechaza_y_cuenta(web) -> None:
    cat = preparar_cierres(web)
    cliente = web.con_sesion("admin_bancos")
    ref = str(cat["a1"])
    respuesta = _cambiar(web, cliente, cat["asig"], referencia_adicional_id=ref)
    assert respuesta.status_code == 400 and "contraseña no es correcta" in respuesta.text
    respuesta = _cambiar(
        web, cliente, cat["asig"], referencia_adicional_id=ref, mi_password="otra-cosa-123"
    )
    assert respuesta.status_code == 400
    assert _intentos(web, "admin_bancos") == 2
    assert _estado_asignacion(web, cat["asig"])[0] is None
    filas = _filas(web, "REAUTH_FAIL")
    assert len(filas) == 2
    for fila in filas:
        texto = f"{fila.antes} {fila.despues} {fila.detalle}"
        assert "otra-cosa-123" not in texto and PASSWORD_PRUEBA not in texto
    # Un acierto reinicia el contador.
    ok = _cambiar(
        web, cliente, cat["asig"], referencia_adicional_id=ref, mi_password=PASSWORD_PRUEBA
    )
    assert ok.status_code == 303
    assert _intentos(web, "admin_bancos") == 0


def test_p27_cinco_fallos_bloquean_y_cierran_las_sesiones(web) -> None:
    cat = preparar_cierres(web)
    cliente = web.con_sesion("admin_bancos")
    for _ in range(5):
        _cambiar(
            web,
            cliente,
            cat["asig"],
            referencia_adicional_id=str(cat["a1"]),
            mi_password="incorrecta-1234",
        )
    with web.fabrica() as s:
        admin = usuario(s, "admin_bancos")
        assert admin.bloqueado_hasta is not None and admin.bloqueado_hasta > reloj.ahora()
        vigentes = s.scalar(
            select(func.count())
            .select_from(Sesion)
            .where(Sesion.usuario_id == admin.id, Sesion.revocada.is_(False))
        )
        assert vigentes == 0
    assert "bloqueado" in (_filas(web, "REAUTH_FAIL")[-1].detalle or "")
    # Con la sesión revocada, la siguiente petición vuelve al inicio de sesión.
    assert cliente.get(f"/registros/{cat['asig']}", follow_redirects=False).status_code in (
        302,
        303,
    )


def test_p27_los_fallos_en_eliminar_tambien_cuentan(web) -> None:
    cat = preparar_cierres(web)
    cliente = web.con_sesion("admin_bancos")
    datos = {"motivo": MOTIVO, "mi_password": "incorrecta-1234"}
    assert _post(web, cliente, f"/registros/{cat['asig']}/eliminar", datos).status_code == 400
    assert _intentos(web, "admin_bancos") == 1
    assert len(_filas(web, "REAUTH_FAIL")) == 1


def test_p27_primera_asignacion_sin_motivo_y_auditoria(web) -> None:
    cat = preparar_cierres(web)
    cliente = web.con_sesion("admin_bancos")
    respuesta = _cambiar(
        web,
        cliente,
        cat["asig"],
        referencia_adicional_id=str(cat["a1"]),
        mi_password=PASSWORD_PRUEBA,
    )
    assert respuesta.status_code == 303
    with web.fabrica() as s:
        a = s.get(Asignacion, cat["asig"])
        assert a.referencia_adicional_id == cat["a1"]
        assert a.ref_asignada_en is not None
        assert a.ref_asignada_por_id == usuario(s, "admin_bancos").id
    (fila,) = _filas(web, "REFADIC_ASIGNADA")
    assert fila.movimiento_id == cat["mov"]
    assert json.loads(fila.antes)["referencia_adicional"] is None
    assert json.loads(fila.despues)["referencia_adicional"] == "LPA B1 06-26"


def test_p27_cambiar_o_quitar_exige_motivo(web) -> None:
    cat = preparar_cierres(web)
    _poner(web, cat["asig"], cat["a1"])
    cliente = web.con_sesion("admin_bancos")
    clave = {"mi_password": PASSWORD_PRUEBA}
    a2 = str(cat["a2"])
    sin_motivo = _cambiar(web, cliente, cat["asig"], referencia_adicional_id=a2, **clave)
    assert sin_motivo.status_code == 400 and "motivo" in sin_motivo.text.lower()
    quitar = _cambiar(web, cliente, cat["asig"], referencia_adicional_id="", **clave)
    assert quitar.status_code == 400
    assert _estado_asignacion(web, cat["asig"])[0] == cat["a1"]

    ok = _cambiar(web, cliente, cat["asig"], referencia_adicional_id=a2, motivo=MOTIVO, **clave)
    assert ok.status_code == 303
    (fila,) = _filas(web, "REFADIC_CAMBIADA")
    assert json.loads(fila.antes)["referencia_adicional"] == "LPA B1 06-26"
    assert json.loads(fila.despues)["referencia_adicional"] == "LPA B2 06-26"
    assert fila.detalle == MOTIVO

    ok = _cambiar(web, cliente, cat["asig"], referencia_adicional_id="", motivo=MOTIVO, **clave)
    assert ok.status_code == 303
    (fila,) = _filas(web, "REFADIC_QUITADA")
    assert fila.detalle == MOTIVO and json.loads(fila.despues)["referencia_adicional"] is None
    assert _estado_asignacion(web, cat["asig"])[0] is None


def test_p27_sin_comprobante_marcar_y_desmarcar(web) -> None:
    cat = preparar_cierres(web)
    cliente = web.con_sesion("admin_bancos")
    clave = {"mi_password": PASSWORD_PRUEBA}
    assert _cambiar(web, cliente, cat["asig"], sin_comprobante="1", **clave).status_code == 303
    assert _estado_asignacion(web, cat["asig"])[:2] == (None, True)
    assert len(_filas(web, "SIN_COMPROBANTE_MARCADO")) == 1
    # Desmarcar o cambiarlo por una referencia pide motivo.
    a1 = str(cat["a1"])
    assert (
        _cambiar(web, cliente, cat["asig"], referencia_adicional_id=a1, **clave).status_code == 400
    )
    ok = _cambiar(web, cliente, cat["asig"], referencia_adicional_id=a1, motivo=MOTIVO, **clave)
    assert ok.status_code == 303
    assert _estado_asignacion(web, cat["asig"])[:2] == (cat["a1"], False)
    assert len(_filas(web, "SIN_COMPROBANTE_QUITADO")) == 1
    assert len(_filas(web, "REFADIC_ASIGNADA")) == 1


def test_p27_ambos_campos_o_cierre_de_otra_linea_se_rechazan(web) -> None:
    cat = preparar_cierres(web)
    cliente = web.con_sesion("admin_bancos")
    clave = {"mi_password": PASSWORD_PRUEBA}
    ambos = _cambiar(
        web,
        cliente,
        cat["asig"],
        referencia_adicional_id=str(cat["a1"]),
        sin_comprobante="1",
        **clave,
    )
    assert ambos.status_code == 400 and "no ambos" in ambos.text
    otra = _cambiar(web, cliente, cat["asig"], referencia_adicional_id=str(cat["b1"]), **clave)
    assert otra.status_code == 400 and "código de cierre" in otra.text
    historica = _cambiar(
        web, cliente, cat["asig"], referencia_adicional_id=str(cat["ref"][0]), **clave
    )
    assert historica.status_code == 400 and "cierre abierto" in historica.text
    assert _estado_asignacion(web, cat["asig"])[:2] == (None, False)


def test_p27_sin_lob_o_sin_codigo_de_cierre(web) -> None:
    cat = preparar_cierres(web)
    with web.fabrica.begin() as s:
        s.get(Asignacion, cat["asig"]).lob_id = cat["lob"][2]  # LoB C, sin código
    cliente = web.con_sesion("admin_bancos")
    respuesta = _cambiar(
        web,
        cliente,
        cat["asig"],
        referencia_adicional_id=str(cat["a1"]),
        mi_password=PASSWORD_PRUEBA,
    )
    assert respuesta.status_code == 400
    assert referencia_service.MSG_SIN_CODIGO in respuesta.text


def test_p27_el_analista_no_tiene_la_ruta_cambiar(web) -> None:
    cat = preparar_cierres(web)
    cliente = web.con_sesion("analista")
    respuesta = _cambiar(
        web,
        cliente,
        cat["asig"],
        referencia_adicional_id=str(cat["a1"]),
        mi_password=PASSWORD_PRUEBA,
    )
    assert respuesta.status_code == 403
    assert _estado_asignacion(web, cat["asig"])[0] is None


def test_p27_clasificar_con_otra_lob_respeta_el_codigo_del_cierre(web) -> None:
    cat = preparar_cierres(web)
    _poner(web, cat["asig"], cat["a1"])
    cliente = web.con_sesion("analista")
    url = f"/registros/{cat['asig']}/clasificacion"
    respuesta = _post(web, cliente, url, {"lob_id": str(cat["lob"][1]), "insured": "X"})
    assert respuesta.status_code == 400 and "código de cierre" in respuesta.text
    with web.fabrica.begin() as s:
        s.add(CatLob(valor="LOB PRUEBA A2", orden=9, codigo_cierre="LPA"))
        s.flush()
        otra_a = s.scalars(select(CatLob.id).where(CatLob.valor == "LOB PRUEBA A2")).one()
    assert _post(web, cliente, url, {"lob_id": str(otra_a), "insured": "X"}).status_code == 303


# --- P32: estados del cierre --------------------------------------------------------------


def test_p32_con_el_cierre_cerrado_ni_el_administrador_cambia(web) -> None:
    cat = preparar_cierres(web)
    _poner(web, cat["asig"], cat["a3"])
    cliente = web.con_sesion("admin_bancos")
    clave = {"mi_password": PASSWORD_PRUEBA, "motivo": MOTIVO}
    for destino in (str(cat["a1"]), ""):
        respuesta = _cambiar(web, cliente, cat["asig"], referencia_adicional_id=destino, **clave)
        assert respuesta.status_code == 400 and "está cerrado" in respuesta.text
    # Tampoco se puede agregar a un cierre cerrado.
    _poner(web, cat["asig"], None)
    respuesta = _cambiar(web, cliente, cat["asig"], referencia_adicional_id=str(cat["a3"]), **clave)
    assert respuesta.status_code == 400
    assert _estado_asignacion(web, cat["asig"])[0] is None


def test_p32_separar_con_el_cierre_cerrado_se_rechaza_y_abierto_se_permite(web) -> None:
    cat = preparar_cierres(web)
    _poner(web, cat["asig"], cat["a3"])
    lob = cat["lob"][0]
    partes = [
        ParteEntrada(
            id=cat["asig"], lob_id=lob, insured="Uno", monto="60", referencia_adicional_id=cat["a3"]
        ),
        ParteEntrada(lob_id=lob, insured="Dos", monto="40", referencia_adicional_id=cat["a3"]),
    ]
    opciones = {"puede_referencia": True, "password": PASSWORD_PRUEBA, "texto_motivo": MOTIVO}
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="está cerrado"):
        separacion_service.guardar_separacion(
            s, cat["mov"], partes, usuario(s, "admin_bancos"), **opciones
        )
    # Al reabrir (CR-3 lo hará con motivo y contraseña) ya se puede, con motivo.
    with web.fabrica.begin() as s:
        s.get(CatReferenciaAdicional, cat["a3"]).estado = "abierto"
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="motivo"):
        separacion_service.guardar_separacion(
            s,
            cat["mov"],
            partes,
            usuario(s, "admin_bancos"),
            puede_referencia=True,
            password=PASSWORD_PRUEBA,
        )
    with web.fabrica() as s:
        resultado = separacion_service.guardar_separacion(
            s, cat["mov"], partes, usuario(s, "admin_bancos"), **opciones
        )
        s.commit()
        assert [a.referencia_adicional_id for a in resultado] == [cat["a3"], cat["a3"]]
        nueva = resultado[1]
        assert nueva.ref_asignada_en is not None and nueva.lob_asignado_en is not None
    (fila,) = _filas(web, "ASIG_SEPARAR")
    assert MOTIVO in fila.detalle


def test_p32_cada_parte_debe_tener_el_codigo_del_cierre(web) -> None:
    cat = preparar_cierres(web)
    _poner(web, cat["asig"], cat["a1"])
    partes = [
        ParteEntrada(
            id=cat["asig"],
            lob_id=cat["lob"][0],
            insured="Uno",
            monto="60",
            referencia_adicional_id=cat["a1"],
        ),
        ParteEntrada(
            lob_id=cat["lob"][1], insured="Dos", monto="40", referencia_adicional_id=cat["a1"]
        ),
    ]
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="código de cierre"):
        separacion_service.guardar_separacion(
            s,
            cat["mov"],
            partes,
            usuario(s, "admin_bancos"),
            puede_referencia=True,
            password=PASSWORD_PRUEBA,
            texto_motivo=MOTIVO,
        )


def test_p32_el_analista_no_separa_una_asignacion_con_referencia(web) -> None:
    cat = preparar_cierres(web)
    _poner(web, cat["asig"], cat["a1"])
    cliente = web.con_sesion("analista")
    html = cliente.get(f"/registros/{cat['asig']}?pestana=separacion").text
    assert "Guardar separación" not in html
    assert "Solo el administrador de bancos puede separar" in html
    datos = [
        ("parte_id", str(cat["asig"])),
        ("parte_id", ""),
        *[("lob_id", str(cat["lob"][0]))] * 2,
        *[("es_prima", "")] * 2,
        *[("referencia_adicional_id", str(cat["a1"]))] * 2,
        *[("sin_comprobante", "0")] * 2,
        *[("policy_number", "")] * 2,
        ("insured", "Uno"),
        ("insured", "Dos"),
        ("monto", "60.00"),
        ("monto", "40.00"),
        ("csrf_token", web.token_sesion(cliente)),
    ]
    respuesta = cliente.post(
        f"/registros/{cat['asig']}/separacion", content=urlencode(datos), headers=FORM
    )
    assert respuesta.status_code == 403
    assert referencia_service.MSG_SEPARAR_SOLO_ADMIN in respuesta.text
    with web.fabrica() as s:
        partes = s.scalar(select(func.count()).where(Asignacion.movimiento_id == cat["mov"]))
        assert partes == 1
    # Sin comprobante también protege la separación.
    _poner(web, cat["asig"], None, True)
    respuesta = cliente.post(
        f"/registros/{cat['asig']}/separacion",
        headers=FORM,
        content=urlencode(
            [
                (
                    k,
                    ""
                    if k == "referencia_adicional_id"
                    else ("1" if k == "sin_comprobante" else v),
                )
                for k, v in datos
            ]
        ),
    )
    assert respuesta.status_code == 403


def test_p32_el_analista_no_cambia_el_monto(web) -> None:
    cat = preparar_cierres(web)
    _poner(web, cat["asig"], cat["a1"])
    cliente = web.con_sesion("analista")
    respuesta = _post(
        web,
        cliente,
        f"/registros/{cat['asig']}/banco",
        {"post_date": "2026-06-01", "monto": "90.00", "motivo": MOTIVO},
    )
    assert respuesta.status_code == 403
    assert _estado_asignacion(web, cat["asig"])[2] == 10_000


# --- P33: integridad de totales -----------------------------------------------------------


def _total_cierre(web, ref_id: int) -> tuple[int, int]:  # type: ignore[no-untyped-def]
    """Consulta de control: (registros, suma) del cierre, sin movimientos eliminados."""
    with web.fabrica() as s:
        fila = s.execute(
            select(func.count(), func.coalesce(func.sum(Asignacion.monto_centavos), 0))
            .join(Movimiento, Movimiento.id == Asignacion.movimiento_id)
            .where(Asignacion.referencia_adicional_id == ref_id, Movimiento.eliminado.is_(False))
        ).one()
        return int(fila[0]), int(fila[1])


def _banco(monto: str, **otros: str) -> DatosBanco:
    return DatosBanco(account="1234", post_date="2026-06-01", monto=monto, motivo=MOTIVO, **otros)


def test_p33_cierre_cerrado_rechaza_monto_y_eliminar(web) -> None:
    cat = preparar_cierres(web)
    _poner(web, cat["asig"], cat["a3"])
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="está cerrado"):
        registro_service.editar_banco(
            s, cat["mov"], _banco("90.00", mi_password=PASSWORD_PRUEBA), usuario(s, "admin_bancos")
        )
    cliente = web.con_sesion("admin_bancos")
    respuesta = _post(
        web,
        cliente,
        f"/registros/{cat['asig']}/eliminar",
        {"motivo": MOTIVO, "mi_password": PASSWORD_PRUEBA},
    )
    assert respuesta.status_code == 400 and "está cerrado" in respuesta.text
    with web.fabrica() as s:
        assert s.get(Movimiento, cat["mov"]).eliminado is False
        assert s.get(Movimiento, cat["mov"]).monto_original_centavos == 10_000


def test_p33_cierre_abierto_con_motivo_y_contrasena_recalcula_totales(web) -> None:
    cat = preparar_cierres(web)
    _poner(web, cat["asig"], cat["a1"])
    with web.fabrica.begin() as s:
        otro = crear_movimiento(
            s,
            reloj.hoy(),
            [
                {
                    "monto_centavos": 5_000,
                    "lob_id": cat["lob"][0],
                    "referencia_adicional_id": cat["a1"],
                }
            ],
        )
        otro_asig = otro.asignaciones[0].id
    assert _total_cierre(web, cat["a1"]) == (2, 15_000)
    # Sin contraseña no se cambia el monto de un movimiento con referencia.
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="contraseña"):
        registro_service.editar_banco(s, cat["mov"], _banco("90.00"), usuario(s, "admin_bancos"))
    cliente = web.con_sesion("admin_bancos")
    respuesta = _post(
        web,
        cliente,
        f"/registros/{cat['asig']}/banco",
        {
            "account": "1234",
            "post_date": "2026-06-01",
            "monto": "90.00",
            "motivo": MOTIVO,
            "mi_password": PASSWORD_PRUEBA,
        },
    )
    assert respuesta.status_code == 303
    assert _total_cierre(web, cat["a1"]) == (2, 14_000)
    respuesta = _post(
        web,
        cliente,
        f"/registros/{otro_asig}/eliminar",
        {"motivo": MOTIVO, "mi_password": PASSWORD_PRUEBA},
    )
    assert respuesta.status_code == 303
    assert _total_cierre(web, cat["a1"]) == (1, 9_000)
    (fila,) = _filas(web, "MOV_EDITAR")
    assert fila.detalle == MOTIVO and PASSWORD_PRUEBA not in (fila.despues or "")


def test_p33_restaurar_tambien_exige_el_cierre_abierto(web) -> None:
    cat = preparar_cierres(web)
    _poner(web, cat["asig"], cat["a1"])
    cliente = web.con_sesion("admin_bancos")
    base = f"/registros/{cat['asig']}"
    clave = {"motivo": MOTIVO, "mi_password": PASSWORD_PRUEBA}
    assert _post(web, cliente, f"{base}/eliminar", clave).status_code == 303
    with web.fabrica.begin() as s:
        s.get(CatReferenciaAdicional, cat["a1"]).estado = "cerrado"
    respuesta = _post(web, cliente, f"{base}/restaurar", {"mi_password": PASSWORD_PRUEBA})
    assert respuesta.status_code == 400 and "está cerrado" in respuesta.text


def test_p33_sin_referencia_el_monto_no_pide_contrasena(web) -> None:
    """Sin referencia ni sin comprobante, B8.5 queda igual que antes."""
    cat = preparar_cierres(web)
    with web.fabrica() as s:
        registro_service.editar_banco(s, cat["mov"], _banco("90.00"), usuario(s, "admin_bancos"))
        s.commit()
    with web.fabrica() as s:
        assert s.get(Movimiento, cat["mov"]).monto_original_centavos == 9_000
        assert s.get(Usuario, usuario(s, "admin_bancos").id).intentos_fallidos == 0


# --- Ajuste del 2026-12-21: separación parcial con Additional Reference -------------------


def _separar_con_ref(web, cat) -> tuple[int, int]:  # type: ignore[no-untyped-def]
    """Deja el movimiento en dos partes: 60 con LPA B1 y 40 abierta. Devuelve sus ids."""
    with web.fabrica() as s:
        resultado = separacion_service.guardar_separacion(
            s,
            cat["mov"],
            [
                ParteEntrada(
                    id=cat["asig"],
                    lob_id=cat["lob"][0],
                    insured="Uno",
                    monto="60",
                    referencia_adicional_id=cat["a1"],
                ),
                ParteEntrada(lob_id=cat["lob"][1], insured="Dos", monto="40"),
            ],
            usuario(s, "admin_bancos"),
            puede_referencia=True,
            password=PASSWORD_PRUEBA,
        )
        s.commit()
        return resultado[0].id, resultado[1].id


def _formulario(cliente, web, partes: list[dict]) -> str:  # type: ignore[no-untyped-def,type-arg]
    campos = (
        "parte_id",
        "lob_id",
        "es_prima",
        "referencia_adicional_id",
        "sin_comprobante",
        "policy_number",
        "insured",
        "monto",
    )
    datos = [(c, str(p.get(c, ""))) for p in partes for c in campos]
    datos.append(("csrf_token", web.token_sesion(cliente)))
    return urlencode(datos)


def test_partes_nuevas_nacen_abiertas_sin_heredar_la_referencia(web) -> None:
    cat = preparar_cierres(web)
    _poner(web, cat["asig"], cat["a1"])
    html = web.con_sesion("admin_bancos").get(f"/registros/{cat['asig']}?pestana=separacion").text
    plantilla = html.split('<template class="plantilla-parte">')[1].split("</template>")[0]
    # Solo Prima viene elegida; LoB y referencia vacías, sin comprobante No.
    assert plantilla.count("selected") == 1 and "<option selected>Prima</option>" in plantilla
    assert "heredan" not in html


def test_el_admin_asigna_referencia_solo_a_una_parte(web) -> None:
    cat = preparar_cierres(web)
    con_ref, abierta = _separar_con_ref(web, cat)
    assert _estado_asignacion(web, con_ref)[0] == cat["a1"]
    assert _estado_asignacion(web, abierta) == (None, False, 4_000)


def test_el_analista_separa_la_parte_abierta_sin_tocar_la_que_tiene_referencia(web) -> None:
    cat = preparar_cierres(web)
    con_ref, abierta = _separar_con_ref(web, cat)
    cliente = web.con_sesion("analista")
    html = cliente.get(f"/registros/{abierta}?pestana=separacion").text
    assert "Guardar separación" in html and "parte-fija" in html
    fija = {
        "parte_id": con_ref,
        "lob_id": cat["lob"][0],
        "referencia_adicional_id": cat["a1"],
        "sin_comprobante": "0",
        "insured": "Uno",
        "monto": "60.00",
    }
    resto = {"lob_id": cat["lob"][1], "sin_comprobante": "0", "insured": "Dos"}
    contenido = _formulario(
        cliente,
        web,
        [fija, {**resto, "parte_id": abierta, "monto": "25.00"}, {**resto, "monto": "15.00"}],
    )
    respuesta = cliente.post(f"/registros/{abierta}/separacion", content=contenido, headers=FORM)
    assert respuesta.status_code == 303
    with web.fabrica() as s:
        montos = list(
            s.scalars(
                select(Asignacion.monto_centavos)
                .where(Asignacion.movimiento_id == cat["mov"])
                .order_by(Asignacion.orden)
            )
        )
    assert montos == [6_000, 2_500, 1_500]
    assert _estado_asignacion(web, con_ref) == (cat["a1"], False, 6_000)
    # Cambiar el monto de la parte con referencia sigue siendo solo del administrador.
    contenido = _formulario(
        cliente,
        web,
        [{**fija, "monto": "70.00"}, {**resto, "parte_id": abierta, "monto": "30.00"}],
    )
    respuesta = cliente.post(f"/registros/{abierta}/separacion", content=contenido, headers=FORM)
    assert respuesta.status_code == 403
    assert referencia_service.MSG_SEPARAR_SOLO_ADMIN in respuesta.text
    # Y quitarla también.
    contenido = _formulario(cliente, web, [{**resto, "parte_id": abierta, "monto": "100.00"}])
    respuesta = cliente.post(f"/registros/{abierta}/separacion", content=contenido, headers=FORM)
    assert respuesta.status_code == 403


def test_el_admin_separa_partes_abiertas_sin_contrasena_aunque_el_cierre_este_cerrado(
    web,
) -> None:
    cat = preparar_cierres(web)
    con_ref, abierta = _separar_con_ref(web, cat)
    with web.fabrica.begin() as s:
        s.get(CatReferenciaAdicional, cat["a1"]).estado = "cerrado"
    with web.fabrica() as s:
        resultado = separacion_service.guardar_separacion(
            s,
            cat["mov"],
            [
                ParteEntrada(
                    id=con_ref,
                    lob_id=cat["lob"][0],
                    insured="Uno",
                    monto="60",
                    referencia_adicional_id=cat["a1"],
                ),
                ParteEntrada(id=abierta, lob_id=cat["lob"][1], insured="Dos", monto="50"),
                ParteEntrada(lob_id=cat["lob"][1], insured="Tres", monto="-10"),
            ],
            usuario(s, "admin_bancos"),
            puede_referencia=True,
        )
        s.commit()
        assert [a.monto_centavos for a in resultado] == [6_000, 5_000, -1_000]
