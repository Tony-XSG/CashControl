"""Cambio 1, CR-4: pantallas del Cierre de bancos, Registros y Catálogos.

P31 (filtros y totales contra una consulta de control), P39 (exportación igual a la pantalla),
el asistente completo, el detalle y los permisos. Todos los datos son inventados.
"""

import io
import re
from urllib.parse import urlencode

from openpyxl import load_workbook
from sqlalchemy import case, func, select

from app.models.auditoria import Auditoria
from app.models.catalogos import CatLob, CatReferenciaAdicional
from app.models.movimientos import Asignacion, Movimiento
from app.services import cierres_service
from app.services.cierres_service import DatosCierre, FiltroCandidatos, Seleccion
from tests.conftest import PASSWORD_PRUEBA
from tests.integration.edicion_comun import usuario
from tests.integration.test_cierres_servicio import PERIODO, preparar_lineas

FORM = {"Content-Type": "application/x-www-form-urlencoded"}
MOTIVO = "Se asignaron por error al cierre equivocado."


def _post(web, cliente, url: str, datos: list | dict):  # type: ignore[no-untyped-def,type-arg]
    pares = list(datos.items()) if isinstance(datos, dict) else list(datos)
    pares.append(("csrf_token", web.token_sesion(cliente)))
    return cliente.post(url, content=urlencode(pares), headers=FORM)


def _crear(web, codigo: str, ids: list[int], **datos) -> int:  # type: ignore[no-untyped-def]
    with web.fabrica() as s:
        r = cierres_service.crear_y_asignar(
            s,
            usuario(s, "admin_bancos"),
            DatosCierre(periodo=PERIODO, codigo=codigo, **datos),
            FiltroCandidatos(codigo=codigo, periodo=PERIODO),
            Seleccion("ids", ids),
            None,
            PASSWORD_PRUEBA,
        )
        return r.cierre.id


def _control(web, condicion) -> tuple[int, int]:  # type: ignore[no-untyped-def]
    """Consulta de control independiente: (registros, suma) sin eliminados."""
    with web.fabrica() as s:
        fila = s.execute(
            select(func.count(), func.coalesce(func.sum(Asignacion.monto_centavos), 0))
            .select_from(Asignacion)
            .join(Movimiento, Movimiento.id == Asignacion.movimiento_id)
            .join(
                CatReferenciaAdicional,
                CatReferenciaAdicional.id == Asignacion.referencia_adicional_id,
            )
            .where(Movimiento.eliminado.is_(False), condicion)
        ).one()
        return int(fila[0]), int(fila[1])


def _monto(centavos: int) -> str:
    centavos = int(centavos)  # PostgreSQL devuelve Decimal en SUM
    signo = "-" if centavos < 0 else ""
    return f"{signo}{abs(centavos) // 100:,}.{abs(centavos) % 100:02d}"


def _barra(html: str) -> dict[str, str]:
    """Cifras de la primera barra de totales de la página."""
    barra = html.split('class="barra-totales"', 1)[1].split("</dl>", 1)[0]
    return dict(re.findall(r"<dt>([^<]+)</dt><dd[^>]*>([^<]+)</dd>", barra))


# --- P31: filtros y totales ---------------------------------------------------------------


def test_p31_filtrar_por_referencia_y_por_periodo(web) -> None:
    cat = preparar_lineas(web, cpe=200, otra=30)
    cpe = _crear(web, "CPE", cat["cpe"])
    par = _crear(web, "PAR", cat["par"])
    cliente = web.con_sesion("lectura")

    html = cliente.get(f"/registros?ref={cpe}").text
    cantidad, suma = _control(web, CatReferenciaAdicional.id == cpe)
    assert cantidad == 200
    barra = _barra(html)
    assert barra["Registros"] == "200" and barra["Suma neta"] == _monto(suma)

    html = cliente.get("/registros?periodo_cierre=2026-06").text
    cantidad, suma = _control(web, CatReferenciaAdicional.periodo == PERIODO)
    assert cantidad == 230
    barra = _barra(html)
    assert barra["Registros"] == "230" and barra["Suma neta"] == _monto(suma)

    # Subtotales por línea y total general en Cierre de bancos.
    html = cliente.get("/cierres?periodo=2026-06").text
    lineas = html.split("Por línea de negocio", 1)[1]
    for ref_id, codigo in ((cpe, "CPE"), (par, "PAR")):
        n, s = _control(web, CatReferenciaAdicional.id == ref_id)
        assert re.search(
            rf"<td>{codigo}</td><td class=\"numero\">1</td><td class=\"numero\">{n}</td>"
            rf"<td class=\"numero\">{re.escape(_monto(s))}</td>",
            lineas,
        )
    total_n, total_s = _control(web, CatReferenciaAdicional.periodo == PERIODO)
    assert f'>{total_n}</td><td class="numero">{_monto(total_s)}</td></tr>' in lineas
    barra = _barra(html)
    assert barra["Cierres"] == "2" and barra["Suma neta"] == _monto(total_s)


def test_p31_positivos_negativos_y_otros_filtros(web) -> None:
    cat = preparar_lineas(web, cpe=40, otra=0)
    cpe = _crear(web, "CPE", cat["cpe"][:30], extraordinario=True)
    cliente = web.con_sesion("analista")
    with web.fabrica() as s:
        pos, neg = s.execute(
            select(
                func.sum(case((Asignacion.monto_centavos > 0, Asignacion.monto_centavos), else_=0)),
                func.sum(case((Asignacion.monto_centavos < 0, Asignacion.monto_centavos), else_=0)),
            ).where(Asignacion.referencia_adicional_id == cpe)
        ).one()
    barra = _barra(cliente.get("/registros?extraordinario=si&linea_cierre=CPE").text)
    assert barra["Registros"] == "30"
    assert barra["Positivos"] == _monto(pos) and barra["Negativos"] == _monto(neg)
    assert _barra(cliente.get("/registros?sin_cierre=1").text)["Registros"] == "11"
    assert _barra(cliente.get("/registros?estado_cierre=cerrado").text)["Registros"] == "0"
    html = cliente.get(f"/registros?ref={cpe}&col=id&col=ref_asignada_por&col=ref_asignada_en").text
    assert "Referencia asignada por" in html and "u.admin_bancos" in html


# --- Pantalla Cierre de bancos y permisos -------------------------------------------------


def test_todos_ven_el_modulo_y_solo_el_admin_las_acciones(web) -> None:
    cat = preparar_lineas(web, cpe=5, otra=0)
    cierre = _crear(web, "CPE", cat["cpe"][:3])
    for rol in ("analista", "lectura"):
        cliente = web.con_sesion(rol)
        assert "Cierre de bancos" in cliente.get("/").text
        html = cliente.get("/cierres?periodo=2026-06").text
        assert "CPE B1 06-26" in html and "/cierres/asignar" not in html
        detalle = cliente.get(f"/cierres/{cierre}").text
        assert "Cerrar bordero" not in detalle and "Quitar seleccionados" not in detalle
        assert cliente.get("/cierres/asignar?codigo=CPE").status_code == 403
        respuesta = _post(
            web, cliente, f"/cierres/{cierre}/cerrar", {"mi_password": PASSWORD_PRUEBA}
        )
        assert respuesta.status_code == 403
    admin = web.con_sesion("admin_bancos")
    html = admin.get("/cierres?periodo=2026-06").text
    assert "/cierres/asignar?codigo=CPE" in html  # botón Asignar en Pendientes
    assert "Cerrar bordero" in admin.get(f"/cierres/{cierre}").text


def test_pendientes_por_linea_en_pantalla(web) -> None:
    preparar_lineas(web, cpe=6, otra=2, viejos=1)
    html = web.con_sesion("lectura").get("/cierres?periodo=2026-06").text
    pendientes = html.split("Pendientes de cierre por línea", 1)[1]
    assert re.search(r"<td>CPE</td>\s*<td class=\"numero\">7</td>", pendientes)
    assert re.search(r"<td>PAR</td>\s*<td class=\"numero\">2</td>", pendientes)


# --- Asistente completo -------------------------------------------------------------------


def test_asistente_definir_revisar_y_crear(web) -> None:
    cat = preparar_lineas(web, cpe=12, otra=3)
    admin = web.con_sesion("admin_bancos")
    html = admin.get("/cierres/asignar?codigo=CPE&periodo=2026-06").text
    assert "CPE B1 06-26" in html and "Identificados en el periodo: <strong>12</strong>" in html
    assert html.count('class="sel-fila"') == 12
    propuesta = admin.get(
        "/cierres/asignar/propuesta?codigo=CPE&periodo=2026-06&extraordinario=1&sufijo=ext-2"
    ).text
    assert "CPE B1 06-26 EXT - 2" in propuesta

    base = [("codigo", "CPE"), ("periodo", "2026-06"), ("nota", "Junio")]
    excluidos = ",".join(str(i) for i in cat["cpe"][:2])
    revision = _post(
        web,
        admin,
        "/cierres/asignar",
        [*base, ("sel_modo", "todo"), ("sel_lista", excluidos), ("accion", "revisar")],
    )
    assert revision.status_code == 200
    texto = revision.text.split("3. Confirmar", 1)[1]
    with web.fabrica() as s:
        esperado = cierres_service.totales_de_ids(s, cat["cpe"][2:])
    assert f'name="esperado_cantidad" value="{esperado.cantidad}"' in texto
    assert f'name="esperado_neta" value="{esperado.neta}"' in texto

    confirmar = [
        *base,
        ("sel_modo", "todo"),
        ("sel_lista", excluidos),
        ("esperado_cantidad", str(esperado.cantidad)),
        ("esperado_neta", str(esperado.neta)),
        ("mi_password", PASSWORD_PRUEBA),
    ]
    sin_revisar = _post(web, admin, "/cierres/asignar/confirmar", confirmar)
    assert sin_revisar.status_code == 400 and "Revisé la selección" in sin_revisar.text
    resultado = _post(web, admin, "/cierres/asignar/confirmar", [*confirmar, ("revise", "1")])
    assert resultado.status_code == 200 and "Cierre creado" in resultado.text
    assert "Se asignaron <strong>10</strong> registros" in resultado.text
    with web.fabrica() as s:
        ref = s.scalars(
            select(CatReferenciaAdicional).where(CatReferenciaAdicional.valor == "CPE B1 06-26")
        ).one()
        assert ref.nota == "Junio"
        asignadas = set(
            s.scalars(select(Asignacion.id).where(Asignacion.referencia_adicional_id == ref.id))
        )
    assert asignadas == set(cat["cpe"][2:])


def test_asistente_seleccion_por_ids_y_agregar_a_un_cierre_abierto(web) -> None:
    cat = preparar_lineas(web, cpe=6, otra=0)
    cierre = _crear(web, "CPE", cat["cpe"][:2])
    admin = web.con_sesion("admin_bancos")
    html = admin.get(f"/cierres/asignar?cierre_id={cierre}").text
    assert "Agregar montos a CPE B1 06-26" in html
    lista = ",".join(str(i) for i in cat["cpe"][2:4])
    with web.fabrica() as s:
        esperado = cierres_service.totales_de_ids(s, cat["cpe"][2:4])
    datos = [
        ("cierre_id", str(cierre)),
        ("sel_modo", "ids"),
        ("sel_lista", lista),
        ("esperado_cantidad", "2"),
        ("esperado_neta", str(esperado.neta)),
        ("revise", "1"),
        ("mi_password", PASSWORD_PRUEBA),
    ]
    resultado = _post(web, admin, "/cierres/asignar/confirmar", datos)
    assert resultado.status_code == 200 and "Montos agregados" in resultado.text
    with web.fabrica() as s:
        total = s.scalar(select(func.count()).where(Asignacion.referencia_adicional_id == cierre))
        assert total == 4


def test_asistente_v10_y_contrasena_incorrecta(web) -> None:
    cat = preparar_lineas(web, cpe=3, otra=0)
    admin = web.con_sesion("admin_bancos")
    datos = [
        ("codigo", "CPE"),
        ("periodo", "2026-06"),
        ("sel_modo", "todo"),
        ("sel_lista", ""),
        ("esperado_cantidad", "99"),
        ("esperado_neta", "0"),
        ("revise", "1"),
        ("mi_password", PASSWORD_PRUEBA),
    ]
    respuesta = _post(web, admin, "/cierres/asignar/confirmar", datos)
    assert respuesta.status_code == 400 and "La selección cambió" in respuesta.text
    datos[-1] = ("mi_password", "incorrecta-123")
    respuesta = _post(web, admin, "/cierres/asignar/confirmar", datos)
    assert respuesta.status_code == 400 and "contraseña no es correcta" in respuesta.text
    with web.fabrica() as s:
        assert (
            s.scalar(select(func.count()).where(Asignacion.referencia_adicional_id.is_not(None)))
            == 0
        )
    assert cat


# --- Detalle del cierre -------------------------------------------------------------------


def test_detalle_quitar_cerrar_y_reabrir(web) -> None:
    cat = preparar_lineas(web, cpe=4, otra=0)
    cierre = _crear(web, "CPE", cat["cpe"])
    admin = web.con_sesion("admin_bancos")
    url = f"/cierres/{cierre}"
    quitar = [
        ("asignacion_id", str(cat["cpe"][0])),
        ("motivo", MOTIVO),
        ("mi_password", PASSWORD_PRUEBA),
    ]
    assert _post(web, admin, f"{url}/quitar", quitar).status_code == 303
    respuesta = _post(web, admin, f"{url}/cerrar", {"mi_password": PASSWORD_PRUEBA})
    assert respuesta.status_code == 303
    html = admin.get(respuesta.headers["location"]).text
    assert "Cierre cerrado" in html and "Quedan 1 montos" in html and "Reabrir" in html
    sin_motivo = _post(web, admin, f"{url}/reabrir", {"motivo": "", "mi_password": PASSWORD_PRUEBA})
    assert sin_motivo.status_code == 400
    ok = _post(web, admin, f"{url}/reabrir", {"motivo": MOTIVO, "mi_password": PASSWORD_PRUEBA})
    assert ok.status_code == 303
    with web.fabrica() as s:
        assert s.get(CatReferenciaAdicional, cierre).estado == "abierto"


# --- P39: exportación ---------------------------------------------------------------------


def test_p39_exportacion_igual_a_la_pantalla(web) -> None:
    cat = preparar_lineas(web, cpe=20, otra=5)
    cpe = _crear(web, "CPE", cat["cpe"])
    _crear(web, "PAR", cat["par"])
    cliente = web.con_sesion("admin_bancos")
    html = cliente.get("/cierres?periodo=2026-06").text
    respuesta = cliente.get("/cierres/exportar?periodo=2026-06")
    assert respuesta.status_code == 200
    libro = load_workbook(io.BytesIO(respuesta.content), read_only=True)
    assert libro.sheetnames == ["Resumen", "Registros"]
    resumen = [list(f) for f in libro["Resumen"].iter_rows(values_only=True)]
    por_ref = {f[0]: f for f in resumen if f and isinstance(f[0], str) and " B" in f[0]}
    with web.fabrica() as s:
        filas = {
            f.cierre.valor: f
            for f in cierres_service.resumen(s, cierres_service.FiltroResumen(periodo=PERIODO))
        }
    for valor, fila in filas.items():
        exportada = por_ref[valor]
        assert exportada[6] == fila.totales.cantidad
        assert _monto(round(exportada[7] * 100)) == _monto(fila.totales.neta)
        assert valor in html and _monto(fila.totales.neta) in html
    total = next(f for f in resumen if f and f[0] == "Total")
    assert total[6] == 25
    registros = list(libro["Registros"].iter_rows(values_only=True))
    assert len(registros) == 1 + 25
    columna_ref = registros[0].index("Additional Reference")
    assert {r[columna_ref] for r in registros[1:]} == {"CPE B1 06-26", "PAR B1 06-26"}
    with web.fabrica() as s:
        (fila,) = s.scalars(select(Auditoria).where(Auditoria.accion == "EXPORTAR_CIERRE"))
        assert "25 registros" in fila.detalle
    assert cpe


# --- Catálogos: código de cierre ----------------------------------------------------------


def test_catalogos_edita_el_codigo_de_cierre(web) -> None:
    cat = preparar_lineas(web, cpe=1, otra=0)
    admin = web.con_sesion("admin_bancos")
    html = admin.get("/catalogos/cat_lob").text
    assert "Código de cierre" in html and "CPE" in html
    lob = cat["lob"][2]
    respuesta = _post(
        web,
        admin,
        f"/catalogos/cat_lob/{lob}",
        {"valor": "LOB PRUEBA C", "codigo_cierre": " lcf  evt "},
    )
    assert respuesta.status_code == 303
    with web.fabrica() as s:
        assert s.get(CatLob, lob).codigo_cierre == "LCF EVT"
        assert "LCF EVT" in cierres_service.codigos(s)
    malo = _post(
        web, admin, f"/catalogos/cat_lob/{lob}", {"valor": "LOB PRUEBA C", "codigo_cierre": "X B1"}
    )
    assert malo.status_code == 400 and "número B" in malo.text
