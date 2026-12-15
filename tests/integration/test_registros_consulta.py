"""Consulta de Registros: filtros, combinaciones, orden y paginación con datos sintéticos."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.services import calculos
from app.services.calculos import APPLIED, NA, UNALLOCATED, UNAPPLIED, Parametros
from app.services.movimientos_service import Filtros, consultar, contar
from app.services.usuarios_service import DatosUsuario, crear_usuario
from scripts.datos_demo import generar
from seeds.roles_permisos import sembrar_roles_permisos
from tests.sinteticos import comentar, crear_movimiento, sembrar_catalogos_prueba

HOY = date(2026, 6, 15)
P = Parametros.crear(HOY, "UTC", 30, 30)


def _autor(s: Session) -> int:
    sembrar_roles_permisos(s)
    datos = DatosUsuario(
        username="autor.prueba",
        nombre_completo="Autor Prueba",
        email="autor@ejemplo.com",
        password="tesoreria-2026-cash",
        rol_codigo="analista",
        debe_cambiar_password=False,
    )
    return crear_usuario(s, datos).id


def _todas(s: Session, f: Filtros) -> list:
    """Todas las filas que cumplen los filtros, recorriendo las páginas."""
    filas, pagina = [], 1
    while True:
        resultado = consultar(s, replace(f, pagina=pagina, por_pagina=200), P)
        filas.extend(resultado.filas)
        if pagina >= resultado.paginas:
            return filas
        pagina += 1


def _ids(s: Session, **filtros) -> set[int]:
    return {fila.asignacion.id for fila in _todas(s, Filtros(**filtros))}


@pytest.fixture
def escenario(sesion: Session) -> dict:
    """Escenario pequeño con resultados conocidos."""
    cat = sembrar_catalogos_prueba(sesion)
    autor = _autor(sesion)
    lob_a, lob_b, _ = cat["lob"]
    m = {}
    # Applied por referencia adicional, viejo.
    m["applied"] = crear_movimiento(
        sesion,
        HOY - timedelta(days=400),
        [{"lob_id": lob_a, "referencia_adicional_id": cat["ref"][0]}],
        account=1,
    )
    # Unapplied de 31 días, sin comentario, por confirmar.
    m["u31"] = crear_movimiento(
        sesion,
        HOY - timedelta(days=31),
        [{"lob_id": lob_a, "es_prima": "Prima", "insured": "Ana Prueba 100%"}],
        account=1,
        por_confirmar=True,
    )
    # Unapplied de 30 días (obligatorio NO).
    m["u30"] = crear_movimiento(
        sesion, HOY - timedelta(days=30), [{"lob_id": lob_b, "es_prima": "No Prima"}], account=2
    )
    # Unallocated de 100 días con comentario viejo (seguimiento vencido), requiere revisión.
    m["sin_lob"] = crear_movimiento(
        sesion,
        HOY - timedelta(days=100),
        [{"insured": "Empresa_Ejemplo"}],
        account=2,
        requiere_revision=True,
    )
    comentar(
        sesion,
        m["sin_lob"].asignaciones[0],
        datetime(2026, 4, 1, tzinfo=UTC),
        cat["status"][0],
        autor,
        owner_id=cat["owner"][0],
    )
    # Dividido en dos: una parte Applied sin comprobante y otra Unapplied con comentario reciente.
    m["dividido"] = crear_movimiento(
        sesion,
        HOY - timedelta(days=2000),
        [{"lob_id": lob_b, "sin_comprobante": True}, {"lob_id": lob_b, "monto_centavos": 5_000}],
        account=3,
        monto_confirmado=True,
    )
    comentar(
        sesion,
        m["dividido"].asignaciones[1],
        datetime(2026, 6, 10, tzinfo=UTC),
        cat["status"][1],
        autor,
        owner_id=cat["owner"][1],
    )
    # Eliminado.
    m["eliminado"] = crear_movimiento(
        sesion, HOY - timedelta(days=5), [{"lob_id": lob_a}], eliminado=True
    )
    sesion.commit()
    ids = {clave: [a.id for a in mov.asignaciones] for clave, mov in m.items()}
    return {"cat": cat, "ids": ids}


def test_calculados_de_cada_fila(sesion: Session, escenario: dict) -> None:
    ids = escenario["ids"]
    filas = {f.asignacion.id: f.calculados for f in _todas(sesion, Filtros())}
    assert filas[ids["applied"][0]].estado == APPLIED
    assert filas[ids["applied"][0]].banding == NA
    assert filas[ids["u31"][0]].comentario_obligatorio == "SI"
    assert filas[ids["u31"][0]].banding == "31-60 días"
    assert filas[ids["u30"][0]].comentario_obligatorio == "NO"
    assert filas[ids["sin_lob"][0]].estado == UNALLOCATED
    assert filas[ids["sin_lob"][0]].seguimiento_vencido is True
    assert filas[ids["dividido"][1]].separacion_centavos == 15_000
    assert filas[ids["dividido"][1]].banding == "Más de 3 años"
    assert filas[ids["u31"][0]].separacion_centavos is None


def test_eliminados_ocultos_por_defecto(sesion: Session, escenario: dict) -> None:
    ids = escenario["ids"]
    assert ids["eliminado"][0] not in _ids(sesion)
    assert ids["eliminado"][0] in _ids(sesion, mostrar_eliminados=True)


def test_filtros_simples(sesion: Session, escenario: dict) -> None:
    ids, cat = escenario["ids"], escenario["cat"]
    assert _ids(sesion, estado=UNALLOCATED) == {ids["sin_lob"][0]}
    assert _ids(sesion, estado=APPLIED) == {ids["applied"][0], ids["dividido"][0]}
    assert _ids(sesion, sin_comentario=True) == {ids["u31"][0]}
    assert _ids(sesion, seguimiento_vencido=True) == {ids["sin_lob"][0]}
    assert _ids(sesion, por_confirmar=True) == {ids["u31"][0]}
    assert _ids(sesion, requiere_revision=True) == {ids["sin_lob"][0]}
    assert _ids(sesion, confirmado=True) == set(ids["dividido"])
    assert _ids(sesion, prima="Prima") == {ids["u31"][0]}
    assert _ids(sesion, account=2) == {ids["u30"][0], ids["sin_lob"][0]}
    assert _ids(sesion, owner_id=cat["owner"][1]) == {ids["dividido"][1]}
    assert _ids(sesion, status_id=cat["status"][0]) == {ids["sin_lob"][0]}
    assert _ids(sesion, banding="61-90 días") == set()
    assert _ids(sesion, banding="91-180 días") == {ids["sin_lob"][0]}
    assert _ids(sesion, obligatorio="NO") == {ids["u30"][0]}
    assert _ids(sesion, obligatorio=NA) == {ids["applied"][0], ids["dividido"][0]}


def test_texto_escapa_comodines(sesion: Session, escenario: dict) -> None:
    ids = escenario["ids"]
    assert _ids(sesion, texto="100%") == {ids["u31"][0]}
    assert _ids(sesion, texto="empresa_ejemplo") == {ids["sin_lob"][0]}
    assert _ids(sesion, texto="_") == {ids["sin_lob"][0]}
    assert _ids(sesion, texto="ana prueba") == {ids["u31"][0]}


def test_filtros_combinados(sesion: Session, escenario: dict) -> None:
    ids, cat = escenario["ids"], escenario["cat"]
    lob_a, lob_b, _ = cat["lob"]
    assert _ids(sesion, estado=UNAPPLIED, lob_ids=[lob_a]) == {ids["u31"][0]}
    assert _ids(sesion, estado=UNAPPLIED, lob_ids=[lob_a, lob_b]) == {
        ids["u31"][0],
        ids["u30"][0],
        ids["dividido"][1],
    }
    assert _ids(sesion, estado=UNAPPLIED, obligatorio="SI", account=3) == {ids["dividido"][1]}
    desde = HOY - timedelta(days=100)
    assert _ids(sesion, desde=desde, hasta=HOY - timedelta(days=31)) == {
        ids["u31"][0],
        ids["sin_lob"][0],
    }
    assert _ids(sesion, desde=desde, estado=APPLIED) == set()
    assert _ids(sesion, lob_ids=[lob_a], mostrar_eliminados=True, por_confirmar=False) == {
        ids["applied"][0],
        ids["eliminado"][0],
    }


def test_orden_y_paginacion(sesion: Session, escenario: dict) -> None:
    filas = consultar(sesion, Filtros(orden="dias", descendente=True), P).filas
    dias = [f.calculados.dias for f in filas]
    assert dias == sorted(dias, reverse=True)
    filas = consultar(sesion, Filtros(orden="amount", descendente=False), P).filas
    montos = [f.asignacion.monto_centavos for f in filas]
    assert montos == sorted(montos)
    pagina = consultar(sesion, Filtros(por_pagina=25, pagina=1), P)
    assert pagina.total == 6 and pagina.paginas == 1
    assert consultar(sesion, Filtros(pagina=9), P).filas == []
    assert contar(sesion, Filtros(estado=APPLIED), P) == 2


# --- Coherencia SQL contra Python con datos de datos_demo -------------------------------


@pytest.fixture
def demo(sesion: Session) -> list:
    sembrar_catalogos_prueba(sesion)
    _autor(sesion)
    generar(sesion, 800, 11, HOY)
    sesion.commit()
    return _todas(sesion, Filtros())


def test_generador_crea_la_cantidad_pedida(demo: list) -> None:
    assert len(demo) == 800
    estados = {f.calculados.estado for f in demo}
    assert estados == {APPLIED, UNAPPLIED, UNALLOCATED}
    assert any(f.num_asignaciones > 1 for f in demo)
    assert {f.calculados.banding for f in demo} >= set(calculos.ETIQUETAS_BANDING)


@pytest.mark.parametrize("banda", (NA, *calculos.ETIQUETAS_BANDING))
def test_filtro_banding_coincide_con_python(sesion: Session, demo: list, banda: str) -> None:
    esperado = {f.asignacion.id for f in demo if f.calculados.banding == banda}
    assert _ids(sesion, banding=banda) == esperado


@pytest.mark.parametrize(
    ("filtro", "valor", "predicado"),
    [
        ("estado", APPLIED, lambda c: c.estado == APPLIED),
        ("estado", UNAPPLIED, lambda c: c.estado == UNAPPLIED),
        ("estado", UNALLOCATED, lambda c: c.estado == UNALLOCATED),
        ("obligatorio", "SI", lambda c: c.comentario_obligatorio == "SI"),
        ("obligatorio", "NO", lambda c: c.comentario_obligatorio == "NO"),
        ("obligatorio", NA, lambda c: c.comentario_obligatorio == NA),
        ("sin_comentario", True, lambda c: c.sin_comentario),
        ("seguimiento_vencido", True, lambda c: c.seguimiento_vencido),
    ],
)
def test_filtros_calculados_coinciden_con_python(sesion, demo, filtro, valor, predicado) -> None:
    esperado = {f.asignacion.id for f in demo if predicado(f.calculados)}
    assert esperado, "El escenario debe tener casos"
    assert _ids(sesion, **{filtro: valor}) == esperado


def test_combinado_coincide_con_python(sesion: Session, demo: list) -> None:
    esperado = {
        f.asignacion.id
        for f in demo
        if f.calculados.estado == UNAPPLIED
        and f.calculados.comentario_obligatorio == "SI"
        and f.movimiento.por_confirmar is False
        and f.asignacion.es_prima == "Prima"
    }
    assert esperado
    obtenido = _ids(sesion, estado=UNAPPLIED, obligatorio="SI", por_confirmar=False, prima="Prima")
    assert obtenido == esperado
