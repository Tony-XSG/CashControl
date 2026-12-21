"""Registro en la bitácora de auditoría (B13). Solo inserta."""

import json
from typing import Any

from sqlalchemy.orm import Session

from app.models.auditoria import Auditoria
from app.models.usuarios import Usuario

# Campos que nunca se guardan en antes ni despues.
CAMPOS_PROHIBIDOS = frozenset({"password", "password_hash", "token", "csrf_token", "mi_password"})

# Texto de cada acción de B13 para el tablero y el historial.
ETIQUETAS_ACCION: dict[str, str] = {
    "LOGIN_OK": "Inició sesión",
    "LOGIN_FAIL": "Intento fallido de inicio de sesión",
    "LOGOUT": "Cerró sesión",
    "PASSWORD_CAMBIO": "Cambió su contraseña",
    "USUARIO_CREAR": "Creó un usuario",
    "USUARIO_EDITAR": "Editó un usuario",
    "USUARIO_DESACTIVAR": "Activó o desactivó un usuario",
    "USUARIO_RESET_PASSWORD": "Restableció una contraseña",
    "CATALOGO_CREAR": "Agregó un valor de catálogo",
    "CATALOGO_EDITAR": "Editó un valor de catálogo",
    "CATALOGO_DESACTIVAR": "Desactivó un valor de catálogo",
    "CARGA_PREVIA": "Preparó una vista previa de carga",
    "CARGA_DIARIA_CONFIRMADA": "Confirmó una carga diaria",
    "CARGA_HISTORICA_CONFIRMADA": "Confirmó una carga histórica",
    "CARGA_CANCELADA": "Canceló una carga",
    "MOV_EDITAR": "Editó datos del banco",
    "MOV_ELIMINAR": "Eliminó el movimiento",
    "MOV_RESTAURAR": "Restauró el movimiento",
    "ASIG_EDITAR": "Clasificó",
    "ASIG_SEPARAR": "Separó la cuenta",
    "MOV_POR_CONFIRMAR": "Cambió Por confirmar",
    "COMENTARIO_CREAR": "Comentó",
    "COMENTARIO_ANULAR": "Anuló un comentario",
    "CONFIRMAR_MONTO": "Confirmó el monto",
    "REABRIR_CONFIRMACION": "Reabrió la confirmación",
    "EXPORTAR": "Exportó a Excel",
    "ACCESO_DENEGADO": "Acceso denegado",
    "REAUTH_FAIL": "Contraseña incorrecta al confirmar una acción",
    "REFADIC_ASIGNADA": "Asignó Additional Reference",
    "REFADIC_CAMBIADA": "Cambió Additional Reference",
    "REFADIC_QUITADA": "Quitó Additional Reference",
    "SIN_COMPROBANTE_MARCADO": "Marcó sin comprobante",
    "SIN_COMPROBANTE_QUITADO": "Quitó sin comprobante",
    "CIERRE_CREAR": "Creó un cierre de bancos",
    "CIERRE_ASIGNAR": "Asignó montos a un cierre",
    "CIERRE_QUITAR": "Quitó montos de un cierre",
    "CIERRE_CERRAR": "Cerró un cierre de bancos",
    "CIERRE_REABRIR": "Reabrió un cierre de bancos",
    "EXPORTAR_CIERRE": "Exportó un cierre de bancos",
    "PRIMA_SOLICITADA": "Solicitó un cambio de Prima",
    "PRIMA_APROBADA": "Aprobó un cambio de Prima",
    "PRIMA_RECHAZADA": "Rechazó un cambio de Prima",
    "PRIMA_CANCELADA": "Se canceló una solicitud de cambio de Prima",
}


def etiqueta_accion(accion: str) -> str:
    """Texto legible de una acción; si no se conoce, el código tal cual."""
    return ETIQUETAS_ACCION.get(accion, accion)


def _a_json(datos: dict[str, Any] | None) -> str | None:
    """Convierte un diccionario en texto JSON sin campos sensibles."""
    if not datos:
        return None
    limpio = {k: v for k, v in datos.items() if k not in CAMPOS_PROHIBIDOS}
    return json.dumps(limpio, ensure_ascii=False, sort_keys=True, default=str)


# Mismo formato JSON para filas armadas en lote (cierres_service).
a_json = _a_json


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
