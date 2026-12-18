"""Pantalla Registros, panel lateral y Tablero."""

import re
from datetime import UTC, date, datetime, timedelta

from app import reloj
from app.models.auditoria import Auditoria
from tests.sinteticos import comentar, crear_movimiento, sembrar_catalogos_prueba

HOY = date(2026, 6, 15)


def _preparar(web) -> dict:
    """Catálogos y tres movimientos; fija el reloj en HOY."""
    reloj.fijar(datetime(2026, 6, 15, 15, tzinfo=UTC))
    with web.fabrica.begin() as s:
        cat = sembrar_catalogos_prueba(s)
        lob = cat["lob"][0]
        viejo = crear_movimiento(
            s,
            HOY - timedelta(days=45),
            [{"lob_id": lob, "insured": "Asegurado Uno"}],
            por_confirmar=True,
        )
        sin_lob = crear_movimiento(
            s, HOY - timedelta(days=10), [{"insured": "Asegurado Dos"}], requiere_revision=True
        )
        dividido = crear_movimiento(
            s,
            HOY - timedelta(days=5),
            [{"lob_id": lob, "referencia_adicional_id": cat["ref"][0]}, {"lob_id": lob}],
        )
        comentar(
            s,
            dividido.asignaciones[1],
            datetime(2026, 4, 1, tzinfo=UTC),
            cat["status"][0],
            1,
            comentario="Seguimiento con el broker",
        )
        borrado = crear_movimiento(s, HOY, [{"insured": "Asegurado Borrado"}], eliminado=True)
        s.add(
            Auditoria(
                usuario_id=2,
                username="u.analista",
                accion="editar_asignacion",
                entidad="asignacion",
                movimiento_id=viejo.id,
                antes='{"lob": null}',
                despues='{"lob": "LOB PRUEBA A"}',
                ip="10.1.2.3",
            )
        )
        return {
            "cat": cat,
            "viejo": viejo.asignaciones[0].id,
            "sin_lob": sin_lob.asignaciones[0].id,
            "dividido": [a.id for a in dividido.asignaciones],
            "borrado": borrado.asignaciones[0].id,
        }


def _filas(html: str) -> int:
    return len(re.findall(r'hx-get="/registros/\d+" hx-target', html))


def test_lista_muestra_calculados_y_columnas_por_defecto(web) -> None:
    datos = _preparar(web)
    cliente = web.con_sesion("lectura")
    html = cliente.get("/registros").text
    assert _filas(html) == 4
    for texto in ("Unapplied", "Unallocated", "Applied", "Additional Reference", "Policy Number"):
        assert texto in html
    encabezados = re.findall(r'<th scope="col"><a [^>]*>([^<▼▲]+?)\s*(?:[▼▲])?</a>', html)
    assert encabezados == [
        "ID",
        "Prima",
        "LoB",
        "Reference",
        "Additional Reference",
        "Post Date",
        "Amount",
        "Separación de cuentas",
        "Policy Number",
        "Insured",
        "Estado",
        "Confirmado",
        "Último comentario",
        "Última modificación",
    ]
    opcional = cliente.get("/registros?col=id&col=dias&col=banding").text
    for texto in ("31-60 días", "0-30 días", "Días"):
        assert texto in opcional
    assert "Asegurado Borrado" not in html
    assert f'href="/registros/{datos["viejo"]}"' in html


def test_filtros_en_la_url(web) -> None:
    datos = _preparar(web)
    cliente = web.con_sesion("analista")
    assert _filas(cliente.get("/registros?estado=Unallocated").text) == 1
    assert _filas(cliente.get("/registros?seguimiento_vencido=1").text) == 1
    assert _filas(cliente.get("/registros?obligatorio=SI").text) == 1
    assert (
        _filas(cliente.get(f"/registros?lob={datos['cat']['lob'][0]}&estado=Unapplied").text) == 2
    )
    assert _filas(cliente.get("/registros?q=asegurado+dos&requiere_revision=si").text) == 1
    assert _filas(cliente.get("/registros?banding=NA").text) == 1


def test_valores_invalidos_se_ignoran(web) -> None:
    _preparar(web)
    cliente = web.con_sesion("analista")
    respuesta = cliente.get(
        "/registros?estado=Otro&desde=ayer&account=x&pagina=-3&orden=drop&lob=abc"
    )
    assert respuesta.status_code == 200
    assert _filas(respuesta.text) == 4


def test_eliminados_solo_con_permiso(web) -> None:
    datos = _preparar(web)
    lectura = web.con_sesion("lectura")
    assert "Asegurado Borrado" not in lectura.get("/registros?eliminados=1").text
    assert lectura.get(f"/registros/{datos['borrado']}").status_code == 404
    admin = web.con_sesion("admin_bancos")
    assert "Asegurado Borrado" in admin.get("/registros?eliminados=1&col=insured").text
    assert admin.get(f"/registros/{datos['borrado']}").status_code == 200


def test_selector_de_columnas(web) -> None:
    _preparar(web)
    html = web.con_sesion("lectura").get("/registros?col=id&col=insured&col=noexiste").text
    cabecera = html[html.index("<thead>") : html.index("</thead>")]
    assert "Insured" in cabecera and "Amount" not in cabecera
    assert 'value="insured" checked' in html


def test_orden_y_paginacion_conservan_filtros(web) -> None:
    _preparar(web)
    html = web.con_sesion("lectura").get("/registros?estado=Unapplied&por_pagina=25").text
    assert "/registros?estado=Unapplied&amp;por_pagina=25&amp;orden=amount&amp;dir=desc" in html


def test_panel_detalle_e_historial(web) -> None:
    datos = _preparar(web)
    cliente = web.con_sesion("lectura")
    parcial = cliente.get(f"/registros/{datos['viejo']}", headers={"HX-Request": "true"}).text
    assert "<html" not in parcial
    assert "Campos calculados" in parcial and "45" in parcial and "SI" in parcial
    completo = cliente.get(f"/registros/{datos['viejo']}").text
    assert "<html" in completo and "Volver a Registros" in completo
    historial = cliente.get(f"/registros/{datos['viejo']}?pestana=historial").text
    assert "editar_asignacion" in historial and "u.analista" in historial
    assert "10.1.2.3" not in historial
    dividido = cliente.get(f"/registros/{datos['dividido'][1]}").text
    assert "Partes del movimiento" in dividido and "parte 2 de 2" in dividido
    assert "Seguimiento con el broker" in dividido
    assert cliente.get("/registros/999999").status_code == 404


def test_tablero_cuenta_y_enlaza(web) -> None:
    datos = _preparar(web)
    html = web.con_sesion("analista").get("/").text
    patron = r'<span class="titulo-tarjeta">([^<]+)</span>\s*<span class="cifra">(\d+)</span>'
    tarjetas = {titulo: int(cifra) for titulo, cifra in re.findall(patron, html)}
    assert tarjetas == {
        "Sin comentario": 1,
        "Seguimiento vencido": 1,
        "Por confirmar": 1,
        "Sin clasificar": 1,
        "Sin Additional Reference": 3,
        "Con revisión pendiente": 1,
    }
    assert "Registros por estado" in html and 'class="barra-estados"' in html
    for enlace in (
        "/registros?sin_comentario=1",
        "/registros?seguimiento_vencido=1",
        "/registros?por_confirmar=si",
        "/registros?estado=Unallocated",
        "/registros?requiere_revision=si",
        "/registros?sin_cierre=1",
    ):
        assert f'href="{enlace}"' in html
    assert "Mi actividad reciente" in html
    assert html.count(f'href="/registros/{datos["viejo"]}"') == 2
    assert "10.1.2.3" not in html


def test_mi_actividad_solo_del_usuario(web) -> None:
    datos = _preparar(web)
    html = web.con_sesion("lectura").get("/").text
    mia = html[html.index("Mi actividad reciente") : html.index("Últimos cambios de todos")]
    assert "Sin cambios todavía" in mia
    assert f'href="/registros/{datos["viejo"]}"' in html


def test_busqueda_por_amount_y_separacion_de_cuentas(web) -> None:
    datos = _preparar(web)
    with web.fabrica.begin() as s:
        crear_movimiento(s, HOY, [{"monto_centavos": -123_456, "insured": "Monto negativo"}])
    cliente = web.con_sesion("lectura")
    assert _filas(cliente.get("/registros?monto=1,234.56").text) == 1
    assert _filas(cliente.get("/registros?monto=%241234.56").text) == 1
    html = cliente.get("/registros?separacion=200.00").text
    assert _filas(html) == 2
    assert all(f'href="/registros/{i}"' in html for i in datos["dividido"])
    assert _filas(cliente.get("/registros?separacion=100").text) == 0
    assert _filas(cliente.get("/registros?monto=abc").text) == 5
