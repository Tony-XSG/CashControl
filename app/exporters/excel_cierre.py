"""Exportación del Cierre de bancos (Cambio 1, 7.1 y P39).

Hoja Resumen: por Additional Reference y por línea, con totales (las mismas cifras de la
pantalla). Hoja Registros: los registros de esos cierres en el formato de la hoja CC.
Los textos pasan por la misma protección contra fórmulas que la hoja CC (B10.9).
"""

from pathlib import Path

from openpyxl import Workbook
from sqlalchemy.orm import Session

from app.exporters.excel_cc import _celdas, valores_cc
from app.importers.limpieza import COLUMNAS_CC
from app.services import calculos, cierres_service
from app.services.cierres_service import FiltroResumen, Totales
from app.services.movimientos_service import Filtros, iterar_filas
from app.services.normalizacion import a_decimal

ENCABEZADO_REFERENCIAS = (
    "Additional Reference",
    "Línea",
    "B",
    "Periodo",
    "Extraordinario",
    "Estado",
    "Registros",
    "Suma neta",
    "Positivos",
    "Negativos",
    "Creado por",
    "Fecha de cierre",
)
ENCABEZADO_LINEAS = ("Línea", "Cierres", "Registros", "Suma neta", "Positivos", "Negativos")


def _cifras(t: Totales) -> list[object]:
    return [t.cantidad, a_decimal(t.neta), a_decimal(t.positivos), a_decimal(t.negativos)]


def filas_resumen(db: Session, f: FiltroResumen) -> tuple[list[list[object]], list[list[object]]]:
    """(filas por referencia con fila Total, filas por línea con fila Total del mes)."""
    filas = cierres_service.resumen(db, f)
    por_referencia: list[list[object]] = []
    for fila in filas:
        c = fila.cierre
        por_referencia.append(
            [
                c.valor,
                c.lob_codigo,
                c.numero_b,
                c.periodo,
                "Sí" if c.es_extraordinario else "No",
                c.estado,
                *_cifras(fila.totales),
                fila.creado_por,
                c.cerrado_en.replace(tzinfo=None) if c.cerrado_en else None,
            ]
        )
    total = cierres_service.total_general(filas)
    por_referencia.append(["Total", None, None, None, None, None, *_cifras(total), None, None])
    por_linea: list[list[object]] = [
        [linea.codigo, linea.cierres, *_cifras(linea.totales)]
        for linea in cierres_service.por_linea(filas)
    ]
    por_linea.append(["Total del mes", len(filas), *_cifras(total)])
    return por_referencia, por_linea


def exportar(db: Session, ruta: Path, f: FiltroResumen) -> int:
    """Escribe el libro. Devuelve la cantidad de registros de la hoja Registros."""
    por_referencia, por_linea = filas_resumen(db, f)
    libro = Workbook(write_only=True)
    resumen = libro.create_sheet("Resumen")
    resumen.append(list(_celdas(resumen, ["Por Additional Reference"])))
    resumen.append(list(_celdas(resumen, ENCABEZADO_REFERENCIAS)))
    for fila in por_referencia:
        resumen.append(list(_celdas(resumen, fila)))
    resumen.append([])
    resumen.append(list(_celdas(resumen, ["Por línea de negocio"])))
    resumen.append(list(_celdas(resumen, ENCABEZADO_LINEAS)))
    for fila in por_linea:
        resumen.append(list(_celdas(resumen, fila)))

    registros = libro.create_sheet("Registros")
    registros.append(list(_celdas(registros, COLUMNAS_CC)))
    ids = [fila.cierre.id for fila in cierres_service.resumen(db, f)]
    total = 0
    if ids:
        filtros = Filtros(referencia_ids=ids)
        for fila in iterar_filas(db, filtros, calculos.parametros_actuales()):
            registros.append(list(_celdas(registros, valores_cc(fila))))
            total += 1
    libro.save(ruta)
    return total
