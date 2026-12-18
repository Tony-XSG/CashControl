"""Conciliar lista de montos (ajuste del Cambio 1 del 2026-12-18).

La lista trae Post Date y Amount (y, opcional, el ID); se busca en todas las líneas y años,
la persona decide renglón por renglón y todo lo elegido recibe la misma referencia del cierre.
Todos los datos son inventados.
"""

import io
from datetime import UTC, date, datetime
from urllib.parse import urlencode

import pytest
from openpyxl import load_workbook
from sqlalchemy import func, select

from app import reloj
from app.models.auditoria import Auditoria
from app.models.catalogos import CatLob, CatReferenciaAdicional
from app.models.movimientos import Asignacion
from app.services import conciliacion_service as cs
from app.services.cierres_service import DatosCierre, Esperado
from app.services.validacion import ErrorEdicion
from tests.conftest import PASSWORD_PRUEBA
from tests.integration.edicion_comun import preparar, usuario
from tests.sinteticos import crear_movimiento

FORM = {"Content-Type": "application/x-www-form-urlencoded"}
PERIODO = "2026-12"


def _datos(web) -> dict:  # type: ignore[no-untyped-def,type-arg]
    """CPE (LoB A), PAR (LoB B) y montos de varios años, con y sin referencia."""
    cat = preparar(web)
    reloj.fijar(datetime(2026, 12, 18, 18, tzinfo=UTC))
    with web.fabrica.begin() as s:
        s.get(CatLob, cat["lob"][0]).codigo_cierre = "CPE"
        s.get(CatLob, cat["lob"][1]).codigo_cierre = "PAR"
        ref = CatReferenciaAdicional(valor="CPE B7 01-26", origen="historico")
        s.add(ref)
        s.flush()

        def nuevo(fecha: date, centavos: int, **parte) -> int:  # type: ignore[no-untyped-def]
            mov = crear_movimiento(s, fecha, [{"monto_centavos": centavos, **parte}])
            return mov.asignaciones[0].id

        cpe, par = cat["lob"][0], cat["lob"][1]
        cat["listo"] = nuevo(date(2026, 7, 17), 578_926, lob_id=cpe)
        cat["otra"] = nuevo(date(2026, 5, 12), 5_584_524, lob_id=par)
        cat["sin_lob"] = nuevo(date(2025, 11, 19), 1_120_326)
        cat["con_ref"] = nuevo(date(2025, 3, 1), 99_900, lob_id=cpe, referencia_adicional_id=ref.id)
        cat["varias"] = [
            nuevo(date(2024, 8, 2), 250_000, lob_id=cpe),
            nuevo(date(2024, 8, 2), 250_000, lob_id=cpe),
        ]
        cat["unico"] = nuevo(date(2024, 9, 9), 10_000_00, lob_id=cpe)
        cat["mov_unico"] = s.get(Asignacion, cat["unico"]).movimiento_id
    return cat


LISTA = "\n".join(
    [
        "Post Date\tAmount",
        "17/07/2026\t5,789.26",
        "12/05/2026\t55,845.24",
        "19/11/2025\t11,203.26",
        "01/03/2025\t999.00",
        "02/08/2024\t2,500.00",
        "17/07/2026\t5,789.26",
        "05/05/2020\t1.00",
        "31/02/2026\t1.00",
    ]
)


def _filas(web, lista: str = LISTA) -> list[cs.Fila]:  # type: ignore[no-untyped-def]
    with web.fabrica() as s:
        return cs.buscar(s, cs.leer_lista(lista), "CPE")


# --- Lectura de la lista -------------------------------------------------------------------


def test_leer_lista_con_y_sin_encabezado() -> None:
    con = cs.leer_lista("Post Date | Amount | ID\n17/07/2026 | $5,789.26 | 15.2\n")
    assert len(con) == 1
    r = con[0]
    assert (r.post_date, r.monto, r.movimiento_id, r.orden) == (date(2026, 7, 17), 578_926, 15, 2)
    sin = cs.leer_lista("2026-07-17;(1,000.50)\n\n17/07/26\t-3")
    assert [(r.post_date, r.monto) for r in sin] == [
        (date(2026, 7, 17), -100_050),
        (date(2026, 7, 17), -300),
    ]
    otra = cs.leer_lista("Amount\tFecha\n5.00\t01/02/2026")
    assert (otra[0].post_date, otra[0].monto) == (date(2026, 2, 1), 500)


def test_leer_lista_errores() -> None:
    malos = cs.leer_lista("31/02/2026\t1.00\n01/01/2026\tabc\n01/01/2026")
    assert [r.error for r in malos] == [
        "Post Date inválida (usa dd/mm/aaaa)",
        "Amount inválido",
        "faltan Post Date o Amount",
    ]
    with pytest.raises(ErrorEdicion):
        cs.leer_lista("   \n")
    with pytest.raises(ErrorEdicion, match="Post Date y Amount"):
        cs.leer_lista("Cliente\tImporte\nx\t1")
    with pytest.raises(ErrorEdicion, match="como máximo"):
        cs.leer_lista("\n".join(["01/01/2026\t1.00"] * (cs.MAX_RENGLONES + 1)))


# --- Búsqueda ------------------------------------------------------------------------------


def test_buscar_clasifica_cada_renglon(web) -> None:
    cat = _datos(web)
    filas = _filas(web)
    estados = [f.estado for f in filas]
    assert estados == [
        "listo",
        "otra_linea",
        "otra_linea",
        "con_referencia",
        "varias",
        "repetido",
        "no_existe",
        "invalido",
    ]
    listo, otra, sin_lob, con_ref, varias = filas[:5]
    assert listo.predeterminada == f"a:{cat['listo']}"
    assert otra.predeterminada == cs.NO_INCLUIR
    assert otra.decisiones[0][0] == f"p:{cat['otra']}:{cat['lob'][0]}"
    assert "a la LoB" in otra.decisiones[0][1] and otra.decisiones[-1] == ("x", "No incluir")
    assert sin_lob.opciones[0].lob is None
    assert "CPE B7 01-26" in con_ref.detalle and not con_ref.decisiones
    assert {o.asignacion_id for o in varias.opciones} == set(cat["varias"])
    assert len(varias.decisiones) == 3
    totales = cs.totales_elegidos(filas, None)
    assert (totales.cantidad, totales.neta) == (1, 578_926)


def test_buscar_por_id(web) -> None:
    cat = _datos(web)
    mov = cat["mov_unico"]
    filas = _filas(web, f"Post Date\tAmount\tID\n\t\t{mov}\n09/09/2024\t1.00\t{mov}")
    assert filas[0].estado == "listo" and filas[0].opciones[0].asignacion_id == cat["unico"]
    assert filas[1].estado == "no_existe" and "ID" in filas[1].detalle


# --- Confirmación (servicio) ----------------------------------------------------------------


def _conciliar(
    web, decisiones: dict[int, str], esperado: Esperado | None = None, lista: str = LISTA, **datos
):  # type: ignore[no-untyped-def]
    with web.fabrica() as s:
        return cs.conciliar(
            s,
            usuario(s, "admin_bancos"),
            DatosCierre(periodo=PERIODO, codigo="CPE", **datos),
            None,
            lista,
            decisiones,
            esperado,
            PASSWORD_PRUEBA,
        )


def test_conciliar_asigna_una_sola_referencia_y_pasa_de_linea(web) -> None:
    cat = _datos(web)
    decisiones = {
        1: f"a:{cat['listo']}",
        2: f"p:{cat['otra']}:{cat['lob'][0]}",
        3: f"p:{cat['sin_lob']}:{cat['lob'][0]}",
        5: f"a:{cat['varias'][1]}",
    }
    esperado = Esperado(4, 578_926 + 5_584_524 + 1_120_326 + 250_000)
    r = _conciliar(web, decisiones, esperado, numero_b=89, confirmo_no_consecutivo=True)
    assert r.resultado.cierre.valor == "CPE B89 12-26"
    assert (r.movidos, r.excluidos, r.renglones) == (2, 4, 8)
    with web.fabrica() as s:
        ref = s.scalars(
            select(CatReferenciaAdicional).where(CatReferenciaAdicional.valor == "CPE B89 12-26")
        ).one()
        asignadas = set(
            s.scalars(select(Asignacion.id).where(Asignacion.referencia_adicional_id == ref.id))
        )
        assert asignadas == {cat["listo"], cat["otra"], cat["sin_lob"], cat["varias"][1]}
        assert s.get(Asignacion, cat["otra"]).lob_id == cat["lob"][0]
        assert s.get(Asignacion, cat["varias"][0]).referencia_adicional_id is None
        cambios = s.scalars(select(Auditoria).where(Auditoria.accion == "ASIG_EDITAR")).all()
        assert {a.entidad_id for a in cambios} == {cat["otra"], cat["sin_lob"]}
        resumen = s.scalars(
            select(Auditoria).where(
                Auditoria.accion == "CIERRE_ASIGNAR", Auditoria.entidad == "cierre"
            )
        ).one()
        assert "Conciliación por lista: 8 renglones, 2 pasados" in resumen.detalle


def test_conciliar_rechaza_y_no_escribe(web) -> None:
    cat = _datos(web)
    with pytest.raises(ErrorEdicion, match="La selección cambió"):
        _conciliar(web, {1: f"a:{cat['listo']}"}, Esperado(1, 1))
    with pytest.raises(ErrorEdicion, match="Renglón 4"):
        _conciliar(web, {4: f"a:{cat['con_ref']}"})
    with pytest.raises(ErrorEdicion, match="mismo registro"):
        doble = "02/08/2024\t2,500.00\n02/08/2024\t2,500.00"
        elegido = f"a:{cat['varias'][0]}"
        _conciliar(web, {1: elegido, 2: elegido}, lista=doble)
    with pytest.raises(ErrorEdicion, match="al menos un renglón"):
        _conciliar(web, {1: "x"})
    with web.fabrica() as s:
        assert s.scalar(select(func.count()).where(CatReferenciaAdicional.origen == "cierre")) == 0
        assert s.get(Asignacion, cat["otra"]).lob_id == cat["lob"][1]


# --- Pantallas -----------------------------------------------------------------------------


def _post(web, cliente, url: str, pares: list):  # type: ignore[no-untyped-def,type-arg]
    pares = [*pares, ("csrf_token", web.token_sesion(cliente))]
    return cliente.post(url, content=urlencode(pares), headers=FORM)


def test_pantalla_buscar_confirmar_y_exportar(web) -> None:
    cat = _datos(web)
    admin = web.con_sesion("admin_bancos")
    assert "Conciliar lista de montos" in admin.get("/cierres").text
    assert admin.get("/cierres/conciliar").status_code == 200
    base = [("codigo", "CPE"), ("periodo", PERIODO), ("lista", LISTA)]
    html = _post(web, admin, "/cierres/conciliar", base).text
    assert "Encontrado: <strong>1</strong>" in html
    assert "Varias coincidencias: <strong>1</strong>" in html
    assert 'name="d2"' in html and "CPE B1 12-26" in html
    assert 'name="esperado_neta" value="578926"' in html

    confirmar = [
        *base,
        ("d1", f"a:{cat['listo']}"),
        ("d2", f"p:{cat['otra']}:{cat['lob'][0]}"),
        ("esperado_cantidad", "2"),
        ("esperado_neta", str(578_926 + 5_584_524)),
        ("mi_password", PASSWORD_PRUEBA),
    ]
    sin_revisar = _post(web, admin, "/cierres/conciliar/confirmar", confirmar)
    assert sin_revisar.status_code == 400 and "Revisé la lista" in sin_revisar.text
    assert f'value="p:{cat["otra"]}:{cat["lob"][0]}" data-monto="5584524" selected' in (
        sin_revisar.text
    )
    ok = _post(web, admin, "/cierres/conciliar/confirmar", [*confirmar, ("revise", "1")])
    assert ok.status_code == 200 and "Se asignaron <strong>2</strong> registros" in ok.text
    assert "1 pasados a la línea CPE" in ok.text

    respuesta = _post(web, admin, "/cierres/conciliar/exportar", base)
    assert respuesta.status_code == 200
    libro = load_workbook(io.BytesIO(respuesta.content), read_only=True)
    filas = list(libro["Conciliación"].iter_rows(values_only=True))
    assert filas[0][:5] == ("Renglón", "Post Date", "Amount", "ID en la lista", "Estado")
    assert filas[1][4] == "Ya tiene Additional Reference" and filas[1][7] == "CPE B1 12-26"
    assert filas[8][4] == "Renglón inválido"
    with web.fabrica() as s:
        auditoria = s.scalars(select(Auditoria).where(Auditoria.accion == "EXPORTAR_CIERRE")).one()
        assert "Conciliación de lista, línea CPE: 8 renglones" in auditoria.detalle


def test_pantalla_solo_admin(web) -> None:
    _datos(web)
    for rol in ("analista", "lectura"):
        cliente = web.con_sesion(rol)
        assert cliente.get("/cierres/conciliar").status_code == 403
        assert "/cierres/conciliar" not in cliente.get("/cierres").text
        respuesta = _post(web, cliente, "/cierres/conciliar/exportar", [("lista", LISTA)])
        assert respuesta.status_code == 403
