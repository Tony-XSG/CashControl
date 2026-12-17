"""Bloqueos con nombre en la tabla bloqueos (cargas, cierre:<código>).

Cada bloqueo se toma y se libera en una transacción propia, para que otra petición lo vea
mientras dura la operación. Un bloqueo caducado se puede reemplazar.
"""

from datetime import timedelta

from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import reloj
from app.models.usuarios import Bloqueo


class BloqueoOcupado(Exception):
    """Otro usuario (u otra petición) tiene el bloqueo."""


def tomar(db: Session, nombre: str, usuario_id: int, duracion: timedelta) -> None:
    """Toma el bloqueo. Si otro lo tiene y no ha caducado, BloqueoOcupado."""
    ahora = reloj.ahora()
    with Session(bind=db.get_bind()) as propia:
        propia.add(Bloqueo(nombre=nombre, usuario_id=usuario_id, expira_en=ahora + duracion))
        try:
            propia.commit()
            return
        except IntegrityError:
            propia.rollback()
        # Existe: solo se reemplaza si ya caducó.
        tomado = propia.execute(
            update(Bloqueo)
            .where(Bloqueo.nombre == nombre, Bloqueo.expira_en < ahora)
            .values(usuario_id=usuario_id, expira_en=ahora + duracion)
        )
        propia.commit()
        if tomado.rowcount != 1:  # type: ignore[attr-defined]
            raise BloqueoOcupado(nombre)


def liberar(db: Session, nombre: str, usuario_id: int) -> None:
    """Libera el bloqueo si es de este usuario."""
    with Session(bind=db.get_bind()) as propia:
        propia.execute(
            delete(Bloqueo).where(Bloqueo.nombre == nombre, Bloqueo.usuario_id == usuario_id)
        )
        propia.commit()
