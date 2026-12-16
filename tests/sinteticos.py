"""Datos sintéticos para pruebas de Registros. Todo es inventado."""

from datetime import UTC, date, datetime
from itertools import count
from typing import Any

from sqlalchemy.orm import Session

from app.models.catalogos import (
    CatLob,
    CatOwner,
    CatReferenciaAdicional,
    CatStatus,
)
from app.models.comentarios import Comentario
from app.models.movimientos import Asignacion, Movimiento

_secuencia = count(1)


def sembrar_catalogos_prueba(s: Session) -> dict[str, list[int]]:
    """Unos pocos valores de catálogo inventados. Devuelve sus ids."""
    ids: dict[str, list[int]] = {}
    for clave, modelo, valores in (
        ("lob", CatLob, ("LOB PRUEBA A", "LOB PRUEBA B", "LOB PRUEBA C")),
        ("ref", CatReferenciaAdicional, ("LOB PRUEBA A 01-26", "LOB PRUEBA B 01-26")),
        ("status", CatStatus, ("Abierto", "En proceso")),
        ("owner", CatOwner, ("Owner Uno", "Owner Dos")),
    ):
        objetos = [modelo(valor=v, orden=i) for i, v in enumerate(valores)]
        if modelo is CatReferenciaAdicional:
            # Como las referencias migradas: históricas y cerradas (Cambio 1).
            for objeto in objetos:
                objeto.origen, objeto.estado = "historico", "cerrado"  # type: ignore[attr-defined]
        s.add_all(objetos)
        s.flush()
        ids[clave] = [o.id for o in objetos]
    return ids


def crear_movimiento(
    s: Session, post_date: date, partes: list[dict[str, Any]] | None = None, **campos: Any
) -> Movimiento:
    """Movimiento con sus asignaciones; cada parte acepta los campos de Asignacion."""
    partes = partes or [{}]
    montos = [p.get("monto_centavos", 10_000) for p in partes]
    numero = next(_secuencia)
    datos = {
        "hash_clave": f"PRUEBA-{numero}",
        "post_date": post_date,
        "monto_original_centavos": sum(montos),
        "reference": f"REF-{numero:05d}",
        **campos,
    }
    movimiento = Movimiento(**datos)
    s.add(movimiento)
    for orden, parte in enumerate(partes, start=1):
        valores = {"monto_centavos": 10_000, **parte}
        s.add(Asignacion(movimiento=movimiento, orden=orden, **valores))
    s.flush()
    return movimiento


def comentar(
    s: Session,
    asignacion: Asignacion,
    cuando: datetime,
    status_id: int,
    autor_id: int,
    **otros: Any,
) -> Comentario:
    """Agrega un comentario a la asignación."""
    comentario = Comentario(
        asignacion_id=asignacion.id,
        status_id=status_id,
        responsable_id=autor_id,
        fecha_comentario=cuando.astimezone(UTC),
        comentario=otros.pop("comentario", "Comentario de prueba"),
        **otros,
    )
    s.add(comentario)
    s.flush()
    return comentario
