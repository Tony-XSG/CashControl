"""Datos comunes para las pruebas de edición de registros (Fase 6). Todo es inventado."""

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import reloj
from app.models.catalogos import CatDependency, CatNextAction, CatStatus, CatStopper
from app.models.usuarios import Usuario
from tests.sinteticos import crear_movimiento, sembrar_catalogos_prueba

HOY = date(2026, 6, 15)


def preparar(web) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    """Catálogos (incluidos Conciliado y Stopped) y un movimiento de 100.00 con una parte."""
    reloj.fijar(datetime(2026, 6, 15, 15, tzinfo=UTC))
    with web.fabrica.begin() as s:
        cat = sembrar_catalogos_prueba(s)
        extra = {
            "conciliado": CatStatus(valor="Conciliado", orden=10),
            "stopped": CatStatus(valor="Stopped", orden=11),
            "inactivo": CatStatus(valor="Status viejo", orden=12, activo=False),
            "stopper": CatStopper(valor="Falta de registro"),
            "dependency": CatDependency(valor="Broker"),
            "next": CatNextAction(valor="Solicitar soporte al broker"),
        }
        s.add_all(extra.values())
        s.flush()
        cat.update({k: v.id for k, v in extra.items()})
        mov = crear_movimiento(s, date(2026, 6, 1), [{"monto_centavos": 10_000}])
        cat["mov"] = mov.id
        cat["asig"] = mov.asignaciones[0].id
    return cat


def usuario(s: Session, rol: str) -> Usuario:
    """Usuario de prueba del rol dado (lo crea el fixture web)."""
    return s.scalars(select(Usuario).where(Usuario.username == f"u.{rol}")).one()
