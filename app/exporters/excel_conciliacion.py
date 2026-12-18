"""Resultado de «Conciliar lista de montos» en Excel, para responder a quien mandó la lista.

Una fila por renglón de la lista con su estado, el ID encontrado y la Additional Reference que
tiene hoy. Los textos pasan por la misma protección contra fórmulas que la hoja CC (B10.9).
"""

from collections.abc import Sequence
from pathlib import Path

from openpyxl import Workbook

from app.exporters.excel_cc import _celdas
from app.services.conciliacion_service import Fila
from app.services.normalizacion import a_decimal

ENCABEZADO = (
    "Renglón",
    "Post Date",
    "Amount",
    "ID en la lista",
    "Estado",
    "ID encontrado",
    "LoB",
    "Additional Reference",
    "Detalle",
)


def _fila(f: Fila) -> list[object]:
    r = f.renglon
    encontradas = f.opciones + f.ocupadas
    id_lista = ""
    if r.movimiento_id is not None:
        id_lista = f"{r.movimiento_id}.{r.orden}" if r.orden else str(r.movimiento_id)
    return [
        r.numero,
        r.post_date,
        a_decimal(r.monto) if r.monto is not None else None,
        id_lista,
        f.texto_estado,
        ", ".join(o.id_visible for o in encontradas),
        ", ".join(sorted({o.lob for o in encontradas if o.lob})),
        ", ".join(sorted({o.referencia for o in encontradas if o.referencia})),
        f.detalle or (r.texto if f.estado == "invalido" else ""),
    ]


def exportar(ruta: Path, filas: Sequence[Fila]) -> int:
    """Escribe el libro (hoja «Conciliación»). Devuelve los renglones escritos."""
    libro = Workbook(write_only=True)
    hoja = libro.create_sheet("Conciliación")
    hoja.append(list(_celdas(hoja, ENCABEZADO)))
    for f in filas:
        hoja.append(list(_celdas(hoja, _fila(f))))
    libro.save(ruta)
    return len(filas)
