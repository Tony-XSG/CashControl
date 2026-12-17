"""Cambio 1, CR-3: servicio de cierres. P28, P29, P30, P34 y P36, más V1 a V13.

Todos los datos son inventados.
"""

import json
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import func, select

from app import reloj
from app.models.auditoria import Auditoria
from app.models.catalogos import CatLob, CatReferenciaAdicional
from app.models.movimientos import Asignacion, Movimiento
from app.services import bloqueos, cierres_service
from app.services.cierres_service import DatosCierre, Esperado, FiltroCandidatos, Seleccion
from app.services.validacion import ErrorEdicion
from tests.conftest import PASSWORD_PRUEBA
from tests.integration.edicion_comun import preparar, usuario
from tests.sinteticos import crear_movimiento

PERIODO = "2026-06"
MOTIVO = "Se asignaron por error al cierre equivocado."
IDENTIFICADO = datetime(2026, 6, 10, 15, tzinfo=UTC)


def preparar_lineas(web, cpe: int = 200, otra: int = 50, viejos: int = 0) -> dict:  # type: ignore[no-untyped-def,type-arg]
    """LoB A y A2 con código CPE, LoB B con PAR; montos identificados en junio de 2026.

    cpe montos de CPE (1.00 a cpe pesos, mitad negativos), otra de PAR y viejos de CPE
    identificados en mayo (otros pendientes).
    """
    cat = preparar(web)
    with web.fabrica.begin() as s:
        s.get(CatLob, cat["lob"][0]).codigo_cierre = "CPE"
        s.get(CatLob, cat["lob"][1]).codigo_cierre = "PAR"
        a2 = CatLob(valor="LOB PRUEBA A2", orden=9, codigo_cierre="CPE")
        s.add(a2)
        s.flush()
        cat["cpe"], cat["par"], cat["viejos"] = [], [], []
        for i in range(1, cpe + 1):
            lob = cat["lob"][0] if i % 2 else a2.id
            monto = i * 100 if i % 4 else -i * 100
            cat["cpe"].append(_monto(s, lob, monto, IDENTIFICADO, account=1000 + i % 3))
        for i in range(1, otra + 1):
            cat["par"].append(_monto(s, cat["lob"][1], i * 100, IDENTIFICADO))
        for i in range(1, viejos + 1):
            cat["viejos"].append(
                _monto(s, cat["lob"][0], 7_000 + i, datetime(2026, 5, 20, tzinfo=UTC))
            )
    return cat


def _monto(s, lob: int, centavos: int, identificado: datetime | None, **campos) -> int:  # type: ignore[no-untyped-def]
    mov = crear_movimiento(
        s,
        date(2026, 6, 1),
        [{"monto_centavos": centavos, "lob_id": lob, "lob_asignado_en": identificado}],
        **campos,
    )
    return mov.asignaciones[0].id


def _filtro(**otros) -> FiltroCandidatos:  # type: ignore[no-untyped-def]
    return FiltroCandidatos(codigo="CPE", periodo=PERIODO, **otros)


def _crear(web, seleccion: Seleccion | None = None, filtro=None, esperado=None, **datos):  # type: ignore[no-untyped-def]
    with web.fabrica() as s:
        resultado = cierres_service.crear_y_asignar(
            s,
            usuario(s, "admin_bancos"),
            DatosCierre(periodo=PERIODO, codigo="CPE", **datos),
            filtro or _filtro(),
            seleccion or Seleccion(),
            esperado,
            PASSWORD_PRUEBA,
        )
        return resultado.cierre.id, resultado.cierre.valor, resultado.totales


def _con_ref(web, ref_id: int) -> set[int]:  # type: ignore[no-untyped-def]
    with web.fabrica() as s:
        return set(
            s.scalars(select(Asignacion.id).where(Asignacion.referencia_adicional_id == ref_id))
        )


def _filas(web, accion: str) -> list[Auditoria]:  # type: ignore[no-untyped-def]
    with web.fabrica() as s:
        return list(s.scalars(select(Auditoria).where(Auditoria.accion == accion)))


# --- P28: generación ----------------------------------------------------------------------


def test_p28_formato_y_consecutivo(web) -> None:
    cat = preparar_lineas(web, cpe=4, otra=0)
    with web.fabrica.begin() as s:
        s.add(
            CatReferenciaAdicional(
                valor="CPE B88 05-26",
                lob_codigo="CPE",
                numero_b=88,
                periodo="2026-05",
                estado="cerrado",
                origen="historico",
            )
        )
    with web.fabrica() as s:
        assert cierres_service.proponer_numero(s, "CPE") == 89
        assert cierres_service.proponer_numero(s, "PAR") == 1
    _, valor, _ = _crear(web, Seleccion("ids", cat["cpe"][:2]))
    assert valor == "CPE B89 06-26"
    _, valor, _ = _crear(web, Seleccion("ids", cat["cpe"][2:3]), extraordinario=True)
    assert valor == "CPE B90 06-26 EXT"
    _, valor, _ = _crear(web, Seleccion("ids", cat["cpe"][3:]), extraordinario=True, sufijo="ext-1")
    assert valor == "CPE B91 06-26 EXT - 1"
    with web.fabrica() as s:
        ref = s.scalars(
            select(CatReferenciaAdicional).where(CatReferenciaAdicional.numero_b == 91)
        ).one()
        assert (ref.es_extraordinario, ref.sufijo_extraordinario, ref.origen) == (
            True,
            "EXT - 1",
            "cierre",
        )


def test_p28_numero_repetido_o_no_consecutivo(web) -> None:
    cat = preparar_lineas(web, cpe=3, otra=0)
    _crear(web, Seleccion("ids", cat["cpe"][:1]))  # B1
    with pytest.raises(ErrorEdicion, match="Ya existe un cierre CPE B1"):
        _crear(web, Seleccion("ids", cat["cpe"][1:2]), numero_b=1)
    with pytest.raises(ErrorEdicion, match="no es el consecutivo"):
        _crear(web, Seleccion("ids", cat["cpe"][1:2]), numero_b=7)
    _, valor, _ = _crear(
        web, Seleccion("ids", cat["cpe"][1:2]), numero_b=7, confirmo_no_consecutivo=True
    )
    assert valor == "CPE B7 06-26"
    with web.fabrica() as s:
        assert cierres_service.proponer_numero(s, "CPE") == 8


def test_v2_v3_periodo_futuro_y_linea_sin_codigo(web) -> None:
    cat = preparar_lineas(web, cpe=1, otra=0)
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="posterior al mes actual"):
        cierres_service.crear_y_asignar(
            s,
            usuario(s, "admin_bancos"),
            DatosCierre(periodo="2026-07", codigo="CPE"),
            FiltroCandidatos(codigo="CPE", periodo="2026-07"),
            Seleccion("ids", cat["cpe"]),
            None,
            PASSWORD_PRUEBA,
        )
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="Define el código de cierre"):
        cierres_service.crear_y_asignar(
            s,
            usuario(s, "admin_bancos"),
            DatosCierre(periodo=PERIODO, codigo="NADA"),
            FiltroCandidatos(codigo="NADA", periodo=PERIODO),
            Seleccion("ids", cat["cpe"]),
            None,
            PASSWORD_PRUEBA,
        )


def test_v1_contrasena_incorrecta_no_crea_nada(web) -> None:
    cat = preparar_lineas(web, cpe=2, otra=0)
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="contraseña"):
        cierres_service.crear_y_asignar(
            s,
            usuario(s, "admin_bancos"),
            DatosCierre(periodo=PERIODO, codigo="CPE"),
            _filtro(),
            Seleccion(),
            None,
            "incorrecta-123",
        )
    with web.fabrica() as s:
        assert (
            s.scalar(
                select(func.count())
                .select_from(CatReferenciaAdicional)
                .where(CatReferenciaAdicional.origen == "cierre")
            )
            == 0
        )
        assert usuario(s, "admin_bancos").intentos_fallidos == 1
    assert len(_filas(web, "REAUTH_FAIL")) == 1
    assert not _con_ref(web, 0) and cat


# --- P29: lote atómico --------------------------------------------------------------------


def test_p29_asigna_exactamente_las_200_y_deja_intactas_las_50(web) -> None:
    cat = preparar_lineas(web)
    with web.fabrica() as s:
        en_periodo, otros = cierres_service.conteos(s, "CPE", PERIODO)
        assert (en_periodo, otros) == (200, 0)
        totales = cierres_service.totales_candidatos(s, _filtro())
    cierre_id, valor, resultado = _crear(web, esperado=Esperado(totales.cantidad, totales.neta))
    assert valor == "CPE B1 06-26" and resultado == totales
    assert _con_ref(web, cierre_id) == set(cat["cpe"])
    with web.fabrica() as s:
        sin_tocar = s.scalar(
            select(func.count()).where(
                Asignacion.id.in_(cat["par"]), Asignacion.referencia_adicional_id.is_(None)
            )
        )
        assert sin_tocar == 50
        a = s.get(Asignacion, cat["cpe"][0])
        assert a.ref_asignada_en is not None
        assert a.ref_asignada_por_id == usuario(s, "admin_bancos").id
        assert cierres_service.totales_cierre(s, cierre_id) == totales


def test_p29_un_registro_de_otra_linea_rechaza_todo_el_lote(web) -> None:
    cat = preparar_lineas(web, cpe=20, otra=5)
    seleccion = Seleccion("ids", [*cat["cpe"], cat["par"][0]])
    with pytest.raises(ErrorEdicion) as info:
        _crear(web, seleccion)
    assert "Se rechazó todo el lote" in info.value.errores[0]
    assert f"Registro {cat['par'][0]}" in info.value.errores[1]
    with web.fabrica() as s:
        assert (
            s.scalar(select(func.count()).where(Asignacion.referencia_adicional_id.is_not(None)))
            == 0
        )
        assert (
            s.scalar(
                select(func.count())
                .select_from(CatReferenciaAdicional)
                .where(CatReferenciaAdicional.origen == "cierre")
            )
            == 0
        )
    assert _filas(web, "CIERRE_CREAR") == []


def test_v6_muestra_las_primeras_20_fallas(web) -> None:
    cat = preparar_lineas(web, cpe=1, otra=30)
    with pytest.raises(ErrorEdicion) as info:
        _crear(web, Seleccion("ids", [*cat["cpe"], *cat["par"]]))
    assert "30 registros" in info.value.errores[0] and "primeros 20" in info.value.errores[0]
    assert len(info.value.errores) == 21


def test_v8_maximo_por_lote(web, monkeypatch) -> None:
    cat = preparar_lineas(web, cpe=6, otra=0)
    from app.config import obtener_configuracion

    monkeypatch.setattr(obtener_configuracion(), "CIERRE_MAX_LOTE", 5)
    with pytest.raises(ErrorEdicion, match="como máximo 5"):
        _crear(web, Seleccion("ids", cat["cpe"]))


def test_v10_si_la_seleccion_cambio_no_guarda(web) -> None:
    preparar_lineas(web, cpe=10, otra=0)
    with web.fabrica() as s:
        totales = cierres_service.totales_candidatos(s, _filtro())
    with pytest.raises(ErrorEdicion, match="La selección cambió"):
        _crear(web, esperado=Esperado(totales.cantidad + 1, totales.neta))
    with web.fabrica() as s:
        assert (
            s.scalar(select(func.count()).where(Asignacion.referencia_adicional_id.is_not(None)))
            == 0
        )


# --- P30: exclusiones ---------------------------------------------------------------------


def test_p30_todo_lo_filtrado_menos_3(web) -> None:
    cat = preparar_lineas(web, cpe=30, otra=0)
    excluidos = cat["cpe"][:3]
    cierre_id, _, totales = _crear(web, Seleccion("todo", excluidos))
    assert totales.cantidad == 27
    assert _con_ref(web, cierre_id) == set(cat["cpe"][3:])


def test_candidatos_del_periodo_y_otros_pendientes(web) -> None:
    cat = preparar_lineas(web, cpe=5, otra=0, viejos=3)
    with web.fabrica() as s:
        assert cierres_service.conteos(s, "CPE", PERIODO) == (5, 3)
        assert cierres_service.totales_candidatos(s, _filtro()).cantidad == 5
        assert cierres_service.totales_candidatos(s, _filtro(incluir_todos=True)).cantidad == 8
        filas = cierres_service.candidatos(s, _filtro(incluir_todos=True))
        assert {f.asignacion.id for f in filas} == set(cat["cpe"] + cat["viejos"])
        assert (
            cierres_service.totales_candidatos(s, _filtro(monto_min=200, monto_max=300)).cantidad
            == 2
        )


def test_filtros_de_candidatos_y_advertencias(web) -> None:
    cat = preparar_lineas(web, cpe=4, otra=0)
    with web.fabrica.begin() as s:
        for asignacion_id in cat["cpe"][:3]:
            s.get(
                Movimiento, s.get(Asignacion, asignacion_id).movimiento_id
            ).monto_confirmado = True
        primero = s.get(Asignacion, cat["cpe"][0])
        s.get(Movimiento, primero.movimiento_id).por_confirmar = True
    with web.fabrica() as s:
        assert cierres_service.totales_candidatos(s, _filtro(sin_advertencias=True)).cantidad == 2
        fila = next(
            f for f in cierres_service.candidatos(s, _filtro()) if f.asignacion.id == cat["cpe"][0]
        )
        assert fila.advertencias == ["Por confirmar"]


# --- Agregar, quitar, cerrar y reabrir (V7, V11, V12 y V13) -------------------------------


def test_agregar_quitar_cerrar_y_reabrir(web) -> None:
    cat = preparar_lineas(web, cpe=10, otra=0)
    cierre_id, _, _ = _crear(web, Seleccion("ids", cat["cpe"][:6]))
    with web.fabrica() as s:
        admin = usuario(s, "admin_bancos")
        r = cierres_service.agregar(
            s, admin, cierre_id, _filtro(), Seleccion("ids", cat["cpe"][6:8]), None, PASSWORD_PRUEBA
        )
        assert r.totales.cantidad == 2
    assert len(_con_ref(web, cierre_id)) == 8
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="motivo"):
        cierres_service.quitar(
            s, usuario(s, "admin_bancos"), cierre_id, cat["cpe"][:2], "", PASSWORD_PRUEBA
        )
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="no están en el cierre"):
        cierres_service.quitar(
            s, usuario(s, "admin_bancos"), cierre_id, [cat["cpe"][9]], MOTIVO, PASSWORD_PRUEBA
        )
    with web.fabrica() as s:
        cierres_service.quitar(
            s, usuario(s, "admin_bancos"), cierre_id, cat["cpe"][:2], MOTIVO, PASSWORD_PRUEBA
        )
    assert _con_ref(web, cierre_id) == set(cat["cpe"][2:8])
    with web.fabrica() as s:
        assert s.get(Asignacion, cat["cpe"][0]).referencia_adicional_id is None
        r = cierres_service.cerrar(s, usuario(s, "admin_bancos"), cierre_id, PASSWORD_PRUEBA)
        # V11: quedan 4 identificados en el periodo sin referencia (2 quitados y 2 sin asignar).
        assert r.aviso and "Quedan 4 montos" in r.aviso
        assert s.get(CatReferenciaAdicional, cierre_id).estado == "cerrado"
    # P32: cerrado no se agrega, ni se quita, ni se cierra otra vez.
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="está cerrado"):
        cierres_service.agregar(
            s,
            usuario(s, "admin_bancos"),
            cierre_id,
            _filtro(),
            Seleccion("ids", cat["cpe"][8:]),
            None,
            PASSWORD_PRUEBA,
        )
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="está cerrado"):
        cierres_service.quitar(
            s, usuario(s, "admin_bancos"), cierre_id, cat["cpe"][2:3], MOTIVO, PASSWORD_PRUEBA
        )
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="motivo"):
        cierres_service.reabrir(s, usuario(s, "admin_bancos"), cierre_id, "corto", PASSWORD_PRUEBA)
    with web.fabrica() as s:
        cierres_service.reabrir(s, usuario(s, "admin_bancos"), cierre_id, MOTIVO, PASSWORD_PRUEBA)
        ref = s.get(CatReferenciaAdicional, cierre_id)
        assert (ref.estado, ref.cerrado_en) == ("abierto", None)
    for accion in ("CIERRE_CERRAR", "CIERRE_REABRIR"):
        (fila,) = _filas(web, accion)
        assert fila.entidad == "cierre" and fila.entidad_id == cierre_id
    assert _filas(web, "CIERRE_REABRIR")[0].detalle == MOTIVO


def test_v11_no_se_cierra_vacio(web) -> None:
    cat = preparar_lineas(web, cpe=2, otra=0)
    cierre_id, _, _ = _crear(web, Seleccion("ids", cat["cpe"][:1]))
    with web.fabrica() as s:
        cierres_service.quitar(
            s, usuario(s, "admin_bancos"), cierre_id, cat["cpe"][:1], MOTIVO, PASSWORD_PRUEBA
        )
    with web.fabrica() as s, pytest.raises(ErrorEdicion, match="sin registros"):
        cierres_service.cerrar(s, usuario(s, "admin_bancos"), cierre_id, PASSWORD_PRUEBA)


# --- P34: concurrencia --------------------------------------------------------------------


def test_p34_un_segundo_lote_de_la_misma_linea_falla_con_mensaje_claro(web) -> None:
    cat = preparar_lineas(web, cpe=4, otra=2)
    with web.fabrica() as s:
        otro = usuario(s, "analista").id
        bloqueos.tomar(s, "cierre:CPE", otro, cierres_service.DURACION_BLOQUEO)
    with pytest.raises(ErrorEdicion, match="otra operación de cierre en curso para la línea CPE"):
        _crear(web, Seleccion("ids", cat["cpe"][:2]))
    # Otra línea no espera.
    with web.fabrica() as s:
        r = cierres_service.crear_y_asignar(
            s,
            usuario(s, "admin_bancos"),
            DatosCierre(periodo=PERIODO, codigo="PAR"),
            FiltroCandidatos(codigo="PAR", periodo=PERIODO),
            Seleccion(),
            None,
            PASSWORD_PRUEBA,
        )
        assert r.cierre.valor == "PAR B1 06-26"
    with web.fabrica() as s:
        bloqueos.liberar(s, "cierre:CPE", otro)
    _crear(web, Seleccion("ids", cat["cpe"][:2]))
    _crear(web, Seleccion("ids", cat["cpe"][2:]))
    with web.fabrica() as s:
        numeros = list(
            s.scalars(
                select(CatReferenciaAdicional.numero_b).where(
                    CatReferenciaAdicional.lob_codigo == "CPE"
                )
            )
        )
        assert sorted(numeros) == [1, 2]
        # El bloqueo se liberó aunque las operaciones terminaron.
        assert s.scalar(select(func.count()).select_from(bloqueos.Bloqueo)) == 0


def test_p34_el_bloqueo_se_libera_si_la_operacion_falla(web) -> None:
    cat = preparar_lineas(web, cpe=1, otra=1)
    with pytest.raises(ErrorEdicion):
        _crear(web, Seleccion("ids", [cat["par"][0]]))
    with web.fabrica() as s:
        assert s.scalar(select(func.count()).select_from(bloqueos.Bloqueo)) == 0


# --- P36: auditoría -----------------------------------------------------------------------


def test_p36_lote_de_200_crea_1_resumen_y_200_filas_por_movimiento(web) -> None:
    cat = preparar_lineas(web, cpe=200, otra=0)
    cierre_id, valor, totales = _crear(web, nota="Cierre de junio")
    (crear,) = _filas(web, "CIERRE_CREAR")
    assert crear.entidad_id == cierre_id and json.loads(crear.despues)["referencia"] == valor
    filas = _filas(web, "CIERRE_ASIGNAR")
    resumen = [f for f in filas if f.movimiento_id is None]
    por_movimiento = [f for f in filas if f.movimiento_id is not None]
    assert len(resumen) == 1 and len(por_movimiento) == 200
    assert resumen[0].entidad == "cierre" and "200 registros" in resumen[0].detalle
    assert "Cierre de junio" in resumen[0].detalle
    assert json.loads(resumen[0].despues)["cantidad"] == 200
    with web.fabrica() as s:
        movimiento = s.get(Asignacion, cat["cpe"][0]).movimiento_id
    html = web.con_sesion("lectura").get(f"/registros/{cat['cpe'][0]}?pestana=historial").text
    assert "Asignó montos a un cierre" in html and valor in html
    fila = next(f for f in por_movimiento if f.movimiento_id == movimiento)
    assert json.loads(fila.despues)["referencia_adicional"] == valor
    assert totales.cantidad == 200


def test_p36_quitar_deja_fila_por_movimiento_con_motivo(web) -> None:
    cat = preparar_lineas(web, cpe=3, otra=0)
    cierre_id, _, _ = _crear(web)
    with web.fabrica() as s:
        cierres_service.quitar(
            s, usuario(s, "admin_bancos"), cierre_id, cat["cpe"][:2], MOTIVO, PASSWORD_PRUEBA
        )
    filas = _filas(web, "CIERRE_QUITAR")
    assert len(filas) == 3  # 1 resumen y 2 movimientos
    assert all(MOTIVO in (f.detalle or "") for f in filas)


def test_resumen_por_referencia_linea_y_pendientes(web) -> None:
    cat = preparar_lineas(web, cpe=10, otra=4, viejos=2)
    _crear(web, Seleccion("ids", cat["cpe"][:6]))
    with web.fabrica() as s:
        filas = cierres_service.resumen(s, cierres_service.FiltroResumen(periodo=PERIODO))
        assert [f.cierre.valor for f in filas] == ["CPE B1 06-26"]
        assert filas[0].totales == cierres_service.totales_de_ids(s, cat["cpe"][:6])
        lineas = cierres_service.por_linea(filas)
        assert [(x.codigo, x.cierres, x.totales.cantidad) for x in lineas] == [("CPE", 1, 6)]
        pendientes = {p.codigo: p for p in cierres_service.pendientes(s, PERIODO)}
        assert pendientes["CPE"].totales.cantidad == 6  # 4 del periodo y 2 viejos
        assert pendientes["CPE"].en_periodo == 4
        assert pendientes["PAR"].totales.cantidad == 4
        assert pendientes["CPE"].mas_antiguo == date(2026, 6, 1)
    reloj.fijar(datetime(2026, 6, 15, 15, tzinfo=UTC))
