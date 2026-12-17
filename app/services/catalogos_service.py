"""Catálogos editables (B12 Catálogos): agregar, renombrar, activar o desactivar y reordenar.

Los valores no se borran. No hay duplicados sin distinguir mayúsculas. Cada cambio se audita.
"""

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.catalogos import (
    CATALOGOS,
    CatalogoBase,
    CatLob,
    CatReferenciaAdicional,
)
from app.models.comentarios import Comentario
from app.models.movimientos import Asignacion
from app.models.usuarios import Usuario
from app.security.entradas import limpiar_texto
from app.services import auditoria_service, referencias
from app.services.auth_service import Cliente
from app.services.validacion import ErrorEdicion

REFERENCIAS = "cat_referencia_adicional"
VALOR_MAX = 150
DESCRIPCION_MAX = 500
PATRON_PERIODO = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")

# Tabla: (título, columna que lo usa).
DEFINICION: dict[str, tuple[str, Any]] = {
    "cat_lob": ("LoB", Asignacion.lob_id),
    "cat_referencia_adicional": ("Referencia adicional", Asignacion.referencia_adicional_id),
    "cat_status": ("Status", Comentario.status_id),
    "cat_stopper": ("Stopper", Comentario.stopper_id),
    "cat_dependency": ("Dependency", Comentario.dependency_id),
    "cat_owner": ("Owner", Comentario.owner_id),
    "cat_next_action": ("Next Action", Comentario.next_action_id),
}


@dataclass(frozen=True)
class ValorConUsos:
    """Valor del catálogo y cuántos registros lo usan."""

    valor: CatalogoBase
    usos: int


def modelo_de(tabla: str) -> type[CatalogoBase]:
    """Modelo del catálogo; ErrorEdicion si no existe."""
    if tabla not in DEFINICION:
        raise ErrorEdicion("El catálogo no existe")
    return CATALOGOS[tabla]


def titulo_de(tabla: str) -> str:
    return DEFINICION[tabla][0]


def _usos_por_valor(db: Session, tabla: str) -> dict[int, int]:
    columna = DEFINICION[tabla][1]
    consulta = select(columna, func.count()).where(columna.is_not(None)).group_by(columna)
    return {valor_id: cantidad for valor_id, cantidad in db.execute(consulta)}


def usos(db: Session, tabla: str, valor_id: int) -> int:
    """Registros (asignaciones o comentarios) que usan el valor."""
    columna = DEFINICION[tabla][1]
    return db.scalar(select(func.count()).where(columna == valor_id)) or 0


def listar(db: Session, tabla: str) -> list[ValorConUsos]:
    """Valores en su orden, activos e inactivos, con sus usos."""
    modelo = modelo_de(tabla)
    conteos = _usos_por_valor(db, tabla)
    valores = db.scalars(select(modelo).order_by(modelo.orden, modelo.valor))
    return [ValorConUsos(v, conteos.get(v.id, 0)) for v in valores]


def _limpiar_valor(valor: str | None) -> str:
    try:
        return limpiar_texto(valor or "", VALOR_MAX, 1, nombre="El valor")
    except ValueError as error:
        raise ErrorEdicion(str(error)) from error


def _limpiar_descripcion(texto: str | None) -> str | None:
    try:
        return limpiar_texto(texto or "", DESCRIPCION_MAX, nombre="La descripción") or None
    except ValueError as error:
        raise ErrorEdicion(str(error)) from error


def _limpiar_periodo(tabla: str, periodo: str | None) -> str | None:
    if tabla != REFERENCIAS:
        return None
    texto = (periodo or "").strip()
    if not texto:
        return None
    if not PATRON_PERIODO.match(texto):
        raise ErrorEdicion("El periodo debe tener el formato AAAA-MM (por ejemplo 2026-09).")
    return texto


def _limpiar_codigo(codigo: str | None) -> str | None:
    """Código de cierre de una LoB (Cambio 1, 7.6): mayúsculas, hasta 30 caracteres."""
    try:
        return referencias.normalizar_codigo(codigo)
    except referencias.ErrorReferencia as error:
        raise ErrorEdicion(str(error)) from error


def _existe(
    db: Session, modelo: type[CatalogoBase], valor: str, excepto: int | None = None
) -> bool:
    """Sin duplicados ignorando mayúsculas."""
    consulta = select(func.count()).where(func.lower(modelo.valor) == valor.lower())
    if excepto is not None:
        consulta = consulta.where(modelo.id != excepto)
    return bool(db.scalar(consulta))


def _foto(fila: CatalogoBase) -> dict[str, Any]:
    foto = {"valor": fila.valor, "descripcion": fila.descripcion, "activo": fila.activo}
    if isinstance(fila, CatReferenciaAdicional):
        foto["periodo"] = fila.periodo
    if isinstance(fila, CatLob):
        foto["codigo_cierre"] = fila.codigo_cierre
    return foto


def _auditar(
    db: Session,
    accion: str,
    tabla: str,
    fila: CatalogoBase,
    usuario: Usuario,
    antes: dict[str, Any] | None,
    despues: dict[str, Any] | None,
    cliente: Cliente | None,
    detalle: str | None = None,
) -> None:
    auditoria_service.registrar(
        db,
        accion,
        usuario=usuario,
        entidad=tabla,
        entidad_id=fila.id,
        antes=antes,
        despues=despues,
        detalle=detalle,
        ip=cliente.ip if cliente else None,
        user_agent=cliente.user_agent if cliente else None,
    )


def crear(
    db: Session,
    tabla: str,
    valor: str | None,
    usuario: Usuario,
    *,
    descripcion: str | None = None,
    periodo: str | None = None,
    codigo_cierre: str | None = None,
    cliente: Cliente | None = None,
) -> CatalogoBase:
    """Agrega un valor activo al final del catálogo (CATALOGO_CREAR)."""
    _exigir_editable(tabla)
    modelo = modelo_de(tabla)
    texto = _limpiar_valor(valor)
    if _existe(db, modelo, texto):
        raise ErrorEdicion(f"Ya existe el valor «{texto}» (sin distinguir mayúsculas).")
    ultimo = db.scalar(select(func.max(modelo.orden))) or 0
    fila = modelo(valor=texto, descripcion=_limpiar_descripcion(descripcion), orden=ultimo + 1)
    if tabla == REFERENCIAS:
        fila.periodo = _limpiar_periodo(tabla, periodo)  # type: ignore[attr-defined]
    if isinstance(fila, CatLob):
        fila.codigo_cierre = _limpiar_codigo(codigo_cierre)
    db.add(fila)
    db.flush()
    _auditar(db, "CATALOGO_CREAR", tabla, fila, usuario, None, _foto(fila), cliente)
    return fila


SOLO_LECTURA = (
    "Additional Reference es de solo lectura en Catálogos: sus valores nacen en Cierre de "
    "bancos o en la carga histórica."
)


def _exigir_editable(tabla: str) -> None:
    """Cambio 1 (7.6): cat_referencia_adicional no se edita desde Catálogos."""
    if tabla == REFERENCIAS:
        raise ErrorEdicion(SOLO_LECTURA)


def _obtener(db: Session, tabla: str, valor_id: int) -> CatalogoBase:
    fila = db.get(modelo_de(tabla), valor_id)
    if fila is None:
        raise ErrorEdicion("El valor no existe")
    return fila


def editar(
    db: Session,
    tabla: str,
    valor_id: int,
    valor: str | None,
    usuario: Usuario,
    *,
    descripcion: str | None = None,
    periodo: str | None = None,
    codigo_cierre: str | None = None,
    cliente: Cliente | None = None,
) -> int:
    """Renombra o cambia descripción y periodo (CATALOGO_EDITAR). Devuelve los usos."""
    _exigir_editable(tabla)
    fila = _obtener(db, tabla, valor_id)
    texto = _limpiar_valor(valor)
    if _existe(db, type(fila), texto, excepto=fila.id):
        raise ErrorEdicion(f"Ya existe el valor «{texto}» (sin distinguir mayúsculas).")
    antes = _foto(fila)
    fila.valor = texto
    fila.descripcion = _limpiar_descripcion(descripcion)
    if isinstance(fila, CatReferenciaAdicional):
        fila.periodo = _limpiar_periodo(tabla, periodo)
    if isinstance(fila, CatLob):
        fila.codigo_cierre = _limpiar_codigo(codigo_cierre)
    despues = _foto(fila)
    cambios = [k for k in despues if antes.get(k) != despues[k]]
    if not cambios:
        raise ErrorEdicion("No hay cambios que guardar.")
    db.flush()
    cantidad = usos(db, tabla, fila.id)
    _auditar(
        db,
        "CATALOGO_EDITAR",
        tabla,
        fila,
        usuario,
        {k: antes[k] for k in cambios},
        {k: despues[k] for k in cambios},
        cliente,
        detalle=f"Lo usan {cantidad} registros",
    )
    return cantidad


def cambiar_activo(
    db: Session,
    tabla: str,
    valor_id: int,
    activo: bool,
    usuario: Usuario,
    cliente: Cliente | None = None,
) -> CatalogoBase:
    """Activa o desactiva. Desactivar audita CATALOGO_DESACTIVAR; activar, CATALOGO_EDITAR."""
    _exigir_editable(tabla)
    fila = _obtener(db, tabla, valor_id)
    if fila.activo == activo:
        raise ErrorEdicion("No hay cambios que guardar.")
    fila.activo = activo
    db.flush()
    accion = "CATALOGO_EDITAR" if activo else "CATALOGO_DESACTIVAR"
    _auditar(db, accion, tabla, fila, usuario, {"activo": not activo}, {"activo": activo}, cliente)
    return fila


def mover(
    db: Session,
    tabla: str,
    valor_id: int,
    direccion: str,
    usuario: Usuario,
    cliente: Cliente | None = None,
) -> None:
    """Sube o baja un lugar el valor (CATALOGO_EDITAR). Renumera el orden de 1 a n."""
    _exigir_editable(tabla)
    if direccion not in ("arriba", "abajo"):
        raise ErrorEdicion("Dirección inválida.")
    modelo = modelo_de(tabla)
    filas = list(db.scalars(select(modelo).order_by(modelo.orden, modelo.valor)))
    posicion = next((i for i, f in enumerate(filas) if f.id == valor_id), None)
    if posicion is None:
        raise ErrorEdicion("El valor no existe")
    destino = posicion - 1 if direccion == "arriba" else posicion + 1
    if not 0 <= destino < len(filas):
        raise ErrorEdicion("El valor ya está en ese extremo.")
    antes = filas[posicion].orden
    filas[posicion], filas[destino] = filas[destino], filas[posicion]
    for orden, fila in enumerate(filas, start=1):
        fila.orden = orden
    db.flush()
    _auditar(
        db,
        "CATALOGO_EDITAR",
        tabla,
        filas[destino],
        usuario,
        {"orden": antes},
        {"orden": filas[destino].orden},
        cliente,
    )
