"""Registro en la bitácora de auditoría (B13). Solo inserta."""

import json
from typing import Any

from sqlalchemy.orm import Session

from app.models.auditoria import Auditoria
from app.models.usuarios import Usuario

# Campos que nunca se guardan en antes ni despues.
CAMPOS_PROHIBIDOS = frozenset({"password", "password_hash", "token", "csrf_token"})

# TODO fase 3: completar con ip y user_agent de la petición y la consulta de historial.


def _a_json(datos: dict[str, Any] | None) -> str | None:
    """Convierte un diccionario en texto JSON sin campos sensibles."""
    if not datos:
        return None
    limpio = {k: v for k, v in datos.items() if k not in CAMPOS_PROHIBIDOS}
    return json.dumps(limpio, ensure_ascii=False, sort_keys=True, default=str)


def registrar(
    sesion: Session,
    accion: str,
    *,
    usuario: Usuario | None = None,
    entidad: str | None = None,
    entidad_id: int | None = None,
    movimiento_id: int | None = None,
    antes: dict[str, Any] | None = None,
    despues: dict[str, Any] | None = None,
    detalle: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> Auditoria:
    """Agrega una fila de auditoría a la transacción en curso (no hace commit)."""
    fila = Auditoria(
        usuario_id=usuario.id if usuario else None,
        username=usuario.username if usuario else None,
        accion=accion,
        entidad=entidad,
        entidad_id=entidad_id,
        movimiento_id=movimiento_id,
        antes=_a_json(antes),
        despues=_a_json(despues),
        detalle=detalle[:500] if detalle else None,
        ip=ip,
        user_agent=user_agent[:255] if user_agent else None,
    )
    sesion.add(fila)
    return fila
