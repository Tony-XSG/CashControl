"""Carga diaria (B11.2): movimientos nuevos del archivo acumulado de Tesorería.

Solo usa las columnas del banco (hoja CC: E a K y N a Q). Cada fila nueva crea un movimiento
con una asignación por el monto completo, sin clasificar. El algoritmo de qué es nuevo está
en dedupe.py.
"""

from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session

from app.importers import dedupe
from app.importers.excel_lector import Hoja, leer_hoja
from app.importers.historica import PlanHistorico, PlanMovimiento
from app.importers.limpieza import CALCULADAS, SEPARACION, alias_cc, limpiar_filas

# Columnas del banco (nombres normalizados).
COLUMNAS_BANCO = frozenset(
    {
        "account",
        "trc number",
        "account number",
        "account type",
        "account name",
        "post date",
        "reference",
        "amount",
        "description",
        "type",
        "text",
    }
)
# Se ignoran sin aviso: calculadas y Separación de cuentas (B11.1.4).
IGNORADAS_SIN_AVISO = CALCULADAS | {SEPARACION}


def avisos_de_hoja(plan: PlanHistorico, hoja: Hoja) -> None:
    """Avisos comunes de la hoja: filas vacías y columnas desconocidas."""
    if hoja.vacias:
        plan.limpieza.ignoradas += hoja.vacias
        plan.limpieza.aviso(None, None, f"{hoja.vacias} filas totalmente vacías: se ignoran.")
    for nombre in hoja.desconocidas:
        plan.limpieza.aviso(hoja.fila_encabezado, nombre, "Columna desconocida: se ignora.")


def leer_archivo(ruta: Path, hoy: date) -> PlanHistorico:
    """Lee y limpia solo las columnas del banco. Las de trabajo se ignoran con aviso."""
    hoja = leer_hoja(ruta, alias_cc())
    banco = {k: v for k, v in hoja.columnas.items() if k in COLUMNAS_BANCO}
    limpieza = limpiar_filas(hoja.filas, banco, hoy, usar_separacion=False)
    plan = PlanHistorico(limpieza=limpieza, columnas_desconocidas=hoja.desconocidas)
    avisos_de_hoja(plan, hoja)
    for nombre in hoja.columnas:
        if nombre not in COLUMNAS_BANCO and nombre not in IGNORADAS_SIN_AVISO:
            limpieza.aviso(
                hoja.fila_encabezado,
                nombre,
                "Columna de trabajo ignorada: la carga diaria solo crea movimientos "
                "sin clasificar.",
            )
    for nombre, titulo in (("account number", "Account Number"), ("reference", "Reference")):
        if nombre not in hoja.columnas:
            limpieza.aviso(hoja.fila_encabezado, titulo, f"El archivo no trae la columna {titulo}.")
    return plan


def planear(db: Session, plan: PlanHistorico) -> PlanHistorico:
    """Un movimiento por fila; ocurrencias y clasificación exacta, flexible o eliminada."""
    plan.movimientos = []
    for fila in plan.limpieza.filas:
        plan.movimientos.append(
            PlanMovimiento(
                filas=[fila],
                monto_original_centavos=fila.monto_centavos,
                candidato=dedupe.Candidato(
                    hash_base=dedupe.hash_base(
                        fila.post_date,
                        fila.account_number,
                        fila.trc_number,
                        fila.reference,
                        fila.descripcion,
                        fila.tipo,
                        fila.texto,
                        fila.monto_centavos,
                    ),
                    post_date=fila.post_date,
                    account_number=fila.account_number,
                    monto_centavos=fila.monto_centavos,
                ),
            )
        )
    candidatos = [m.candidato for m in plan.movimientos]
    dedupe.asignar_ocurrencias(candidatos)
    dedupe.clasificar(db, candidatos)
    return plan
