"""P02 a P05 y P21 (reimportación) con la guía anonimizada (cifras exactas de B15).

tests/fixtures/guia_anonima.xlsx se genera en la máquina local con
scripts/generar_fixtures.py. Si no existe, estas pruebas quedan pendientes (skip).
"""

from collections import Counter
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import reloj
from app.exporters import excel_cc
from app.importers import historica
from app.importers.limpieza import normalizar_encabezado
from app.models.catalogos import CatReferenciaAdicional
from app.models.movimientos import Asignacion, Movimiento
from app.models.usuarios import Usuario
from app.services import calculos, cargas_service
from app.services.auth_service import Cliente
from app.services.calculos import Parametros
from app.services.cargas_service import Confirmacion
from app.services.movimientos_service import Filtros, contar
from app.services.normalizacion import a_centavos
from seeds.catalogos_desde_excel import leer_guia, sembrar_catalogos

GUIA_ANONIMA = Path(__file__).resolve().parents[1] / "fixtures" / "guia_anonima.xlsx"
HOY_GUIA = date(2026, 12, 9)  # Fecha con la que la guía calculó sus días (B15).
P_GUIA = Parametros.crear(HOY_GUIA, "UTC", 30, 30)
CLIENTE = Cliente(ip="127.0.0.1", user_agent="pruebas")

pytestmark = pytest.mark.skipif(
    not GUIA_ANONIMA.exists(), reason="Pendiente: falta tests/fixtures/guia_anonima.xlsx"
)


@pytest.fixture
def guia(web):  # type: ignore[no-untyped-def]
    """Base con catálogos sembrados desde la guía anonimizada y reloj en el 9/12/2026."""
    reloj.fijar(datetime(2026, 12, 9, 12, tzinfo=UTC))
    with web.fabrica.begin() as s:
        sembrar_catalogos(s, leer_guia(GUIA_ANONIMA))
    return web


def _admin(s: Session) -> Usuario:
    return s.scalar(select(Usuario).where(Usuario.username == "u.admin_bancos"))  # type: ignore[return-value]


def _cargar(s: Session, ruta: Path, modo: str = "agregar"):  # type: ignore[no-untyped-def]
    carga = cargas_service.previa_historica(
        s, _admin(s), ruta.name, ruta.read_bytes(), modo, CLIENTE
    ).carga
    if carga.movs_nuevos:
        carga = cargas_service.confirmar(
            s, carga, _admin(s), Confirmacion(crear_valores=True), CLIENTE
        )
    return carga


def _contar(s: Session, consulta) -> int:  # type: ignore[no-untyped-def]
    return s.scalar(consulta) or 0


def _verificar_p03(s: Session) -> None:
    assert _contar(s, select(func.count()).select_from(Asignacion)) == 160
    assert _contar(s, select(func.count()).select_from(Movimiento)) == 119
    partes = (
        select(func.count(Asignacion.id))
        .group_by(Asignacion.movimiento_id)
        .having(func.count(Asignacion.id) >= 2)
    )
    tamanos = sorted(s.scalars(partes))
    assert tamanos == sorted([3, 5, 5, 21, 3, 4, 7])
    assert _contar(s, select(func.count()).where(Movimiento.requiere_revision.is_(True))) == 0
    suma_partes = s.scalar(select(func.sum(Asignacion.monto_centavos)))
    suma_original = s.scalar(select(func.sum(Movimiento.monto_original_centavos)))
    assert suma_partes == suma_original == a_centavos("32457100.35")


def test_p02_calculos_igual_que_la_guia() -> None:
    """Estado, Días, Banding y Comentario obligatorio (umbral 30) de las 160 filas."""
    plan = historica.leer_archivo(GUIA_ANONIMA, HOY_GUIA)
    assert plan.limpieza.leidas == 160 and plan.limpieza.rechazadas == 0
    libro = load_workbook(GUIA_ANONIMA, read_only=True, data_only=True)
    filas = {i: fila for i, fila in enumerate(libro["CC"].iter_rows(values_only=True), start=1)}
    libro.close()
    encabezados = [normalizar_encabezado(c) for c in filas[2]]
    col = {
        n: encabezados.index(n)
        for n in ("unapplied / unallocated", "dias", "banding", "comentario obligatorio")
    }
    diferencias = []
    for f in plan.limpieza.filas:
        c = calculos.calcular(
            P_GUIA,
            referencia_adicional_id=1 if f.referencia_adicional else None,
            sin_comprobante=f.sin_comprobante,
            lob_id=1 if f.lob else None,
            post_date=f.post_date,
            monto_original_centavos=0,
            num_asignaciones=1,
            fecha_ultimo_comentario=None,
        )
        excel = filas[f.fila]
        esperado = (
            excel[col["unapplied / unallocated"]],
            excel[col["dias"]],
            excel[col["banding"]],
            excel[col["comentario obligatorio"]],
        )
        obtenido = (c.estado, c.dias, c.banding, c.comentario_obligatorio)
        if obtenido != esperado:
            diferencias.append((f.fila, esperado, obtenido))
    assert diferencias == []


def test_p03_y_p04_carga_en_base_vacia(guia) -> None:  # type: ignore[no-untyped-def]
    with guia.fabrica() as s:
        carga = _cargar(s, GUIA_ANONIMA)
        assert carga.estado == "confirmada"
        assert carga.filas_leidas == 160 and carga.filas_rechazadas == 0
        _verificar_p03(s)
        # P04
        estados = {e: contar(s, Filtros(estado=e), P_GUIA) for e in calculos.ESTADOS}
        assert estados == {"Applied": 114, "Unapplied": 42, "Unallocated": 4}
        por_asignacion = select(func.count(Asignacion.id)).join(Movimiento)
        assert _contar(s, por_asignacion.where(Movimiento.por_confirmar.is_(True))) == 5
        confirmados = por_asignacion.where(
            Movimiento.monto_confirmado.is_(True),
            Movimiento.correo_confirmacion_asunto.is_not(None),
        )
        assert _contar(s, confirmados) == 63
        assert _contar(s, select(func.count()).where(Asignacion.sin_comprobante.is_(True))) == 59
        primas = Counter(s.scalars(select(Asignacion.es_prima)))
        assert primas == {"Prima": 122, "No Prima": 38}
        assert _contar(s, select(func.count()).select_from(CatReferenciaAdicional)) == 17
        # P35 con la guía (Cambio 1): todas históricas y cerradas. La guía trae 12 con formato
        # completo, 4 sin mes y 1 sin estructura; el Cambio 1 decía 13 y 3 (ver DECISIONES).
        refs = list(s.scalars(select(CatReferenciaAdicional)))
        assert {(r.origen, r.estado) for r in refs} == {("historico", "cerrado")}
        completas = [r for r in refs if r.numero_b is not None and r.periodo]
        sin_mes = [r for r in refs if r.numero_b is not None and not r.periodo]
        libres = [r.valor for r in refs if r.numero_b is None]
        assert (len(completas), len(sin_mes), libres) == (12, 4, ["BDX06-26 EVE CASH CALL"])
        assert _contar(s, select(func.count(func.distinct(Movimiento.account)))) == 14
        assert _contar(s, select(func.count(func.distinct(Asignacion.lob_id)))) == 11


def test_p05_reimportar_no_crea_nada(guia) -> None:  # type: ignore[no-untyped-def]
    with guia.fabrica() as s:
        _cargar(s, GUIA_ANONIMA)
        segunda = _cargar(s, GUIA_ANONIMA)
        assert segunda.movs_nuevos == 0
        assert segunda.movs_omitidos_exactos == 119
        assert segunda.movs_omitidos_flexibles == segunda.movs_omitidos_eliminados == 0
        _verificar_p03(s)


def test_p21_reimportar_el_export_da_los_mismos_conteos(guia, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    exportado = tmp_path / "export.xlsx"
    with guia.fabrica() as s:
        _cargar(s, GUIA_ANONIMA)
        assert excel_cc.exportar(s, exportado) == 160
    libro = load_workbook(exportado, read_only=True)
    encabezados = next(libro["CC"].iter_rows(max_row=1, values_only=True))
    libro.close()
    assert len(encabezados) == 34
    with guia.fabrica() as s:
        carga = cargas_service.previa_historica(
            s, _admin(s), exportado.name, exportado.read_bytes(), "reemplazar", CLIENTE
        ).carga
        cargas_service.confirmar(
            s,
            carga,
            _admin(s),
            Confirmacion(password="tesoreria-2026-cash", palabra="REEMPLAZAR"),
            CLIENTE,
        )
        _verificar_p03(s)
        total = s.scalar(select(func.sum(Asignacion.monto_centavos)))
        assert Decimal(total) / 100 == Decimal("32457100.35")
