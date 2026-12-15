"""Exportación en el formato de la hoja CC (B7): 34 columnas, una fila de encabezados y
valores calculados incluidos. Se usa para el respaldo previo a reemplazar el histórico.

Protección contra inyección de fórmulas (B10.9): todo texto se escribe con tipo cadena
explícito y, si empieza con =, +, - o @, se le antepone una comilla simple.
"""

import os
from collections.abc import Iterable, Iterator
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from sqlalchemy.orm import Session

from app import reloj
from app.config import obtener_configuracion
from app.importers.limpieza import COLUMNAS_CC, SIN_COMPROBANTE
from app.services import calculos
from app.services.calculos import Parametros
from app.services.movimientos_service import Fila, Filtros, iterar_filas
from app.services.normalizacion import a_decimal

MAX_FILAS_EXPORTACION = 100_000
INICIOS_PELIGROSOS = ("=", "+", "-", "@")
POR_CONFIRMAR = "Por Confirmar"
FORMATO_FECHA = "yyyy-mm-dd"


def texto_seguro(valor: str) -> str:
    """Antepone una comilla simple a los textos que Excel podría tomar como fórmula."""
    return "'" + valor if valor.startswith(INICIOS_PELIGROSOS) else valor


def valores_cc(fila: Fila) -> list[object]:
    """Las 34 columnas de una asignación en el orden de B7."""
    a, m, c, u = fila.asignacion, fila.movimiento, fila.calculados, fila.ultimo
    comentario = u["comentario"] if u else None
    referencia = SIN_COMPROBANTE if a.sin_comprobante else fila.referencia_adicional
    return [
        m.id,
        fila.lob,
        POR_CONFIRMAR if m.por_confirmar else None,
        a.es_prima,
        m.account,
        m.trc_number,
        m.account_number,
        m.account_type,
        m.account_name,
        m.post_date,
        m.reference,
        referencia,
        a.policy_number,
        a_decimal(a.monto_centavos),
        m.descripcion_banco,
        m.tipo_banco,
        m.texto_banco,
        a.insured,
        a_decimal(c.separacion_centavos) if c.separacion_centavos is not None else None,
        u["status"] if u else None,
        u["stopper"] if u else None,
        u["dependency"] if u else None,
        u["owner"] if u else None,
        u["next_action"] if u else None,
        u["autor"] if u else None,
        comentario.fecha_objetivo if comentario else None,
        comentario.comentario if comentario else None,
        comentario.soporte if comentario else None,
        c.estado,
        c.dias,
        c.comentario_obligatorio,
        c.banding,
        m.monto_confirmado,
        m.correo_confirmacion_asunto,
    ]


def _celdas(hoja, valores: Iterable[object]) -> Iterator[WriteOnlyCell]:  # type: ignore[no-untyped-def]
    for valor in valores:
        if isinstance(valor, str):
            celda = WriteOnlyCell(hoja, value=None)
            celda.value = texto_seguro(valor)
            celda.data_type = "s"  # Tipo cadena explícito: nunca fórmula.
        elif isinstance(valor, date):
            celda = WriteOnlyCell(hoja, value=valor)
            celda.number_format = FORMATO_FECHA
        else:
            celda = WriteOnlyCell(hoja, value=valor)
        yield celda


def escribir(ruta: Path, filas: Iterable[list[object]]) -> int:
    """Escribe el libro con la hoja CC. Devuelve las filas de datos escritas."""
    libro = Workbook(write_only=True)
    hoja = libro.create_sheet("CC")
    hoja.append(list(_celdas(hoja, COLUMNAS_CC)))
    total = 0
    for valores in filas:
        hoja.append(list(_celdas(hoja, valores)))
        total += 1
    libro.save(ruta)
    return total


def exportar(
    db: Session,
    ruta: Path,
    filtros: Filtros | None = None,
    p: Parametros | None = None,
    limite: int | None = MAX_FILAS_EXPORTACION,
) -> int:
    """Exporta las asignaciones que cumplen los filtros (por defecto, todas las no eliminadas)."""
    p = p or calculos.parametros_actuales()
    filas = iterar_filas(db, filtros or Filtros(), p, limite)
    return escribir(ruta, (valores_cc(f) for f in filas))


def respaldar(db: Session, directorio: Path) -> Path:
    """Respaldo completo (incluye eliminados) en directorio/AAAAMMDD_HHMMSS.xlsx."""
    zona = obtener_configuracion().APP_TIMEZONE

    marca = reloj.ahora().astimezone(ZoneInfo(zona)).strftime("%Y%m%d_%H%M%S")
    ruta = directorio / f"{marca}.xlsx"
    sufijo = 1
    while ruta.exists():
        sufijo += 1
        ruta = directorio / f"{marca}_{sufijo}.xlsx"
    exportar(db, ruta, Filtros(mostrar_eliminados=True), limite=None)
    os.chmod(ruta, 0o600)
    return ruta
