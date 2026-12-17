"""P37: asignar un lote de 2000 tarda menos de 10 segundos en SQLite y el resumen de cierres
con 100 000 asignaciones responde en menos de 2 segundos. Datos sintéticos."""

import time
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session, sessionmaker

from app import reloj
from app.models.catalogos import CatLob, CatReferenciaAdicional
from app.models.movimientos import Asignacion, Movimiento
from app.models.usuarios import Usuario
from app.services import cierres_service
from app.services.cierres_service import DatosCierre, FiltroCandidatos, FiltroResumen, Seleccion
from app.services.usuarios_service import DatosUsuario, crear_usuario
from seeds.roles_permisos import sembrar_roles_permisos

pytestmark = [pytest.mark.rendimiento, pytest.mark.solo_sqlite]

CANTIDAD = 100_000
CIERRES = 200
LOTE = 2000
PASSWORD = "tesoreria-2026-cash"
AHORA = datetime(2026, 6, 15, 12, tzinfo=UTC)


def _poblar(s: Session) -> None:
    """100 000 asignaciones: 98 000 en 200 cierres y 2000 candidatas de CPE en junio."""
    sembrar_roles_permisos(s)
    crear_usuario(
        s,
        DatosUsuario(
            username="admin.p37",
            nombre_completo="Admin P37",
            email="p37@ejemplo.com",
            password=PASSWORD,
            rol_codigo="admin_bancos",
            debe_cambiar_password=False,
        ),
    )
    lineas = [CatLob(valor=f"LOB P37 {i}", orden=i, codigo_cierre=f"L{i}") for i in range(10)]
    lineas.append(CatLob(valor="LOB P37 CPE", orden=99, codigo_cierre="CPE"))
    s.add_all(lineas)
    s.flush()
    refs = [
        CatReferenciaAdicional(
            valor=f"L{i % 10} B{i + 1} {1 + i % 6:02d}-26",
            lob_codigo=f"L{i % 10}",
            numero_b=i + 1,
            periodo=f"2026-{1 + i % 6:02d}",
            estado="cerrado" if i % 2 else "abierto",
            origen="cierre",
        )
        for i in range(CIERRES)
    ]
    s.add_all(refs)
    s.flush()
    cpe = lineas[-1].id
    movimientos, asignaciones = [], []
    for i in range(1, CANTIDAD + 1):
        candidata = i > CANTIDAD - LOTE
        ref = refs[i % CIERRES]
        movimientos.append(
            {
                "id": i,
                "hash_clave": f"P37-{i}",
                "account": i % 25,
                "post_date": date(2026, 6, 1) - timedelta(days=i % 300),
                "reference": f"REF-P37-{i:06d}",
                "monto_original_centavos": 10_000 if i % 3 else -5_000,
                "moneda": "USD",
                "por_confirmar": False,
                "monto_confirmado": False,
                "requiere_revision": False,
                "eliminado": False,
                "creado_en": AHORA,
            }
        )
        asignaciones.append(
            {
                "id": i,
                "movimiento_id": i,
                "orden": 1,
                "lob_id": cpe if candidata else lineas[int(ref.lob_codigo[1:])].id,
                "referencia_adicional_id": None if candidata else ref.id,
                "sin_comprobante": False,
                "insured": f"Asegurado {i}",
                "monto_centavos": 10_000 if i % 3 else -5_000,
                "lob_asignado_en": datetime(2026, 6, 10, tzinfo=UTC) if candidata else None,
                "creado_en": AHORA,
            }
        )
    s.execute(insert(Movimiento), movimientos)
    s.execute(insert(Asignacion), asignaciones)
    s.commit()


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    from app.db import crear_motor, metadata

    ruta = tmp_path_factory.mktemp("p37") / "p37.db"
    motor = crear_motor(f"sqlite:///{ruta.as_posix()}")
    metadata.create_all(motor)
    fabrica = sessionmaker(bind=motor, expire_on_commit=False)
    with fabrica() as s:
        _poblar(s)
    reloj.fijar(AHORA)
    yield fabrica
    reloj.fijar(None)
    motor.dispose()


def test_p37_resumen_con_100000_asignaciones_en_menos_de_2_segundos(base) -> None:  # type: ignore[no-untyped-def]
    with base() as s:
        inicio = time.perf_counter()
        filas = cierres_service.resumen(s, FiltroResumen(periodo="2026-03"))
        cierres_service.por_linea(filas)
        cierres_service.pendientes(s, "2026-06")
        segundos = time.perf_counter() - inicio
        assert sum(f.totales.cantidad for f in filas) > 0
    assert segundos < 2.0, f"{segundos:.2f} s"


def test_p37_lote_de_2000_en_menos_de_10_segundos(base) -> None:  # type: ignore[no-untyped-def]
    with base() as s:
        admin = s.scalars(select(Usuario).where(Usuario.username == "admin.p37")).one()
        inicio = time.perf_counter()
        resultado = cierres_service.crear_y_asignar(
            s,
            admin,
            DatosCierre(periodo="2026-06", codigo="CPE"),
            FiltroCandidatos(codigo="CPE", periodo="2026-06"),
            Seleccion(),
            None,
            PASSWORD,
        )
        segundos = time.perf_counter() - inicio
        asignadas = s.scalar(
            select(func.count()).where(Asignacion.referencia_adicional_id == resultado.cierre.id)
        )
    assert asignadas == LOTE
    assert segundos < 10.0, f"{segundos:.2f} s"
