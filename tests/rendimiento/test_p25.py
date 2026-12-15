"""P25 (primera versión): con 100 000 asignaciones una página de 50 con filtros típicos
responde en menos de 2 segundos en SQLite."""

import random
import time
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import insert
from sqlalchemy.orm import Session

from app.models.comentarios import Comentario
from app.models.movimientos import Asignacion, Movimiento
from app.services.calculos import Parametros
from app.services.movimientos_service import Filtros, consultar
from app.services.usuarios_service import DatosUsuario, crear_usuario
from seeds.roles_permisos import sembrar_roles_permisos
from tests.sinteticos import sembrar_catalogos_prueba

pytestmark = [pytest.mark.rendimiento, pytest.mark.solo_sqlite]

CANTIDAD = 100_000
HOY = date(2026, 6, 15)
P = Parametros.crear(HOY, "UTC", 30, 30)
LIMITE_SEGUNDOS = 2.0


def _poblar(s: Session) -> None:
    """Inserta en bloque movimientos, asignaciones y comentarios sintéticos."""
    r = random.Random(25)
    cat = sembrar_catalogos_prueba(s)
    sembrar_roles_permisos(s)
    autor = crear_usuario(
        s,
        DatosUsuario(
            username="autor.p25",
            nombre_completo="Autor P25",
            email="p25@ejemplo.com",
            password="tesoreria-2026-cash",
            rol_codigo="analista",
            debe_cambiar_password=False,
        ),
    ).id
    ahora = datetime(2026, 6, 15, 12, tzinfo=UTC)
    movimientos, asignaciones, comentarios = [], [], []
    for i in range(1, CANTIDAD + 1):
        tipo = r.random()
        movimientos.append(
            {
                "id": i,
                "hash_clave": f"P25-{i}",
                "account": r.randint(1, 25),
                "post_date": HOY - timedelta(days=r.randint(0, 1800)),
                "reference": f"REF-P25-{i:06d}",
                "monto_original_centavos": 10_000,
                "moneda": "USD",
                "por_confirmar": r.random() < 0.1,
                "monto_confirmado": False,
                "requiere_revision": r.random() < 0.05,
                "eliminado": False,
                "creado_en": ahora,
            }
        )
        asignaciones.append(
            {
                "id": i,
                "movimiento_id": i,
                "orden": 1,
                "lob_id": r.choice(cat["lob"]) if tipo < 0.8 else None,
                "referencia_adicional_id": r.choice(cat["ref"]) if tipo < 0.4 else None,
                "sin_comprobante": False,
                "insured": f"Asegurado {i}",
                "monto_centavos": 10_000,
                "creado_en": ahora,
            }
        )
        if r.random() < 0.3:
            comentarios.append(
                {
                    "asignacion_id": i,
                    "status_id": cat["status"][0],
                    "responsable_id": autor,
                    "fecha_comentario": ahora - timedelta(days=r.randint(0, 90)),
                    "comentario": "Comentario P25",
                    "anulado": False,
                    "creado_en": ahora,
                }
            )
    s.execute(insert(Movimiento), movimientos)
    s.execute(insert(Asignacion), asignaciones)
    s.execute(insert(Comentario), comentarios)
    s.commit()


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    from sqlalchemy.orm import sessionmaker

    from app.db import crear_motor, metadata

    ruta = tmp_path_factory.mktemp("p25") / "p25.db"
    motor = crear_motor(f"sqlite:///{ruta.as_posix()}")
    metadata.create_all(motor)
    fabrica = sessionmaker(bind=motor, expire_on_commit=False)
    with fabrica() as s:
        _poblar(s)
    yield fabrica
    motor.dispose()


@pytest.mark.parametrize(
    "filtros",
    [
        {},
        {"estado": "Unapplied", "obligatorio": "SI"},
        {"banding": "91-180 días", "account": 7},
        {"sin_comentario": True},
        {"seguimiento_vencido": True, "orden": "dias"},
        {"texto": "asegurado 9999"},
        {"por_confirmar": True, "orden": "amount", "descendente": False},
    ],
    ids=lambda f: ",".join(f) or "sin_filtros",
)
def test_pagina_de_50_en_menos_de_2_segundos(base, filtros: dict) -> None:  # type: ignore[no-untyped-def]
    with base() as s:
        inicio = time.perf_counter()
        pagina = consultar(s, Filtros(por_pagina=50, **filtros), P)
        segundos = time.perf_counter() - inicio
    assert pagina.total > 0
    assert segundos < LIMITE_SEGUNDOS, f"{segundos:.2f} s con {filtros}"
