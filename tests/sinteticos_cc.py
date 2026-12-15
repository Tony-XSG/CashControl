"""Libros de Excel inventados con el formato de la hoja CC (B7) para pruebas de carga."""

from datetime import date
from pathlib import Path
from typing import Any

from openpyxl import Workbook

from app.importers.limpieza import COLUMNAS_CC


def fila_cc(**valores: Any) -> dict[str, Any]:
    """Fila con valores por omisión razonables; las claves son los encabezados de B7."""
    base: dict[str, Any] = {
        "Post Date": date(2026, 1, 15),
        "Amount": 100.0,
        "Account": 1234,
        "Account Number": 9876541234,
        "Prima": "Prima",
        "Monto Confirmado ?": False,
    }
    base.update(valores)
    return base


def escribir_cc(
    ruta: Path,
    filas: list[dict[str, Any]],
    *,
    columnas: tuple[str, ...] = COLUMNAS_CC,
    total: bool = True,
    hoja: str = "CC",
) -> Path:
    """Escribe una hoja CC: notas en la fila 1, encabezados en la 2, datos y un total."""
    libro = Workbook()
    ws = libro.active
    ws.title = hoja
    ws.append(["Notas de la guía (se ignoran)"])
    ws.append(list(columnas))
    for fila in filas:
        ws.append([fila.get(c) for c in columnas])
    if total:
        ws.append([])
        suma = sum(f["Amount"] for f in filas if isinstance(f.get("Amount"), (int, float)))
        ws.append([None] * columnas.index("Amount") + [suma])
    libro.save(ruta)
    return ruta


def libro_basico(ruta: Path, lob: str = "LOB PRUEBA A", ref: str = "LOB PRUEBA A 01-26") -> Path:
    """Diez filas: tres sueltas, un grupo de 3 cuadrado, uno de 2 descuadrado y extras."""
    filas = [
        fila_cc(ID=1, LoB=lob, Amount=1500.25, Reference="REF-1", Insured="Asegurado Uno"),
        fila_cc(
            ID=2,
            Amount=200,
            Reference=12345,
            **{"Additional Reference": "Sin Comprobante", "Monto Confirmado ?": True},
            **{"Correo Monto de Confirmación": "RE: pago 2"},
        ),
        fila_cc(
            ID=3, Status="Por Confirmar", Prima="No prima", Amount="(50.00)", Reference="REF-3"
        ),
        # Grupo cuadrado: 300 = 100 + 150 + 50.
        fila_cc(ID=4, LoB=lob, Amount=100, Reference="REF-G1", **{"Separación de cuentas": 300}),
        fila_cc(ID=5, LoB=lob, Amount=150, Reference="REF-G1", **{"Separación de cuentas": 300}),
        fila_cc(
            ID=6,
            Amount=50,
            Reference="REF-G1",
            **{"Separación de cuentas": 300, "Additional Reference": ref},
        ),
        # Grupo descuadrado: 1000 contra 990.
        fila_cc(
            ID=7, Amount=900, Reference="REF-G2", Account=5678, **{"Separación de cuentas": 1000}
        ),
        fila_cc(
            ID=8, Amount=90, Reference="REF-G2", Account=5678, **{"Separación de cuentas": 1000}
        ),
        # Valor de LoB desconocido y comentario completo.
        fila_cc(
            ID=9,
            LoB="LOB QUE NO EXISTE",
            Amount=75.5,
            Reference="REF-9",
            **{
                "Comentarios_ Status": "abierto",
                "Comentarios_ Comment": "Se pidió soporte",
                "Comentarios_ Follow up Date / Target": date(2026, 2, 1),
            },
        ),
        # Comentario sin status: se omite con aviso.
        fila_cc(ID=10, Amount=10, Reference="REF-10", **{"Comentarios_ Comment": "Sin status"}),
    ]
    return escribir_cc(ruta, filas)
