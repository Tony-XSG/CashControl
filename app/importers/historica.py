"""Carga histórica (B11.3): reconstrucción de movimientos a partir de filas de la hoja CC.

Arma un plan sin escribir en la base; cargas_service lo aplica dentro de una transacción.
"""

from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.importers import dedupe
from app.importers.excel_lector import leer_hoja
from app.importers.limpieza import (
    FilaLimpia,
    ResultadoLimpieza,
    alias_cc,
    clave_catalogo,
    limpiar_filas,
)
from app.models.catalogos import (
    CatDependency,
    CatLob,
    CatNextAction,
    CatOwner,
    CatReferenciaAdicional,
    CatStatus,
    CatStopper,
)
from app.services.normalizacion import formatear_monto, texto_decimal

# Catálogo -> (modelo, nombre de la columna en la hoja CC).
CATALOGOS_CARGA = {
    "lob": (CatLob, "LoB"),
    "referencia_adicional": (CatReferenciaAdicional, "Additional Reference"),
    "status": (CatStatus, "Comentarios_ Status"),
    "stopper": (CatStopper, "Comentarios_ Stopper"),
    "dependency": (CatDependency, "Comentarios_ Dependency"),
    "owner": (CatOwner, "Comentarios_ Owner"),
    "next_action": (CatNextAction, "Comentarios_ Next Action"),
}


@dataclass
class PlanMovimiento:
    """Un movimiento a crear con sus asignaciones (filas del archivo)."""

    filas: list[FilaLimpia]
    monto_original_centavos: int
    candidato: dedupe.Candidato
    requiere_revision: bool = False
    nota_revision: str | None = None

    @property
    def primera(self) -> FilaLimpia:
        """Fila que aporta los campos del banco."""
        return self.filas[0]

    @property
    def con_separacion(self) -> bool:
        """Viene de un grupo con Separación de cuentas."""
        return self.primera.separacion_centavos is not None


@dataclass
class PlanHistorico:
    """Resultado de leer y planear un archivo histórico."""

    limpieza: ResultadoLimpieza
    movimientos: list[PlanMovimiento] = field(default_factory=list)
    # (catálogo, valor tal como viene) que no existen en la base.
    desconocidos: dict[tuple[str, str], int] = field(default_factory=dict)
    columnas_desconocidas: list[str] = field(default_factory=list)

    @property
    def nuevos(self) -> list[PlanMovimiento]:
        """Movimientos que se crearían."""
        return [m for m in self.movimientos if m.candidato.resultado == dedupe.NUEVA]

    def contar(self, resultado: str) -> int:
        """Movimientos con un resultado de B11.2 (exacta, flexible, eliminada o nueva)."""
        return sum(1 for m in self.movimientos if m.candidato.resultado == resultado)

    @property
    def asignaciones_nuevas(self) -> int:
        """Asignaciones que se crearían."""
        return sum(len(m.filas) for m in self.nuevos)

    @property
    def suma_nuevos(self) -> int:
        """Suma de monto original de los movimientos nuevos, en centavos."""
        return sum(m.monto_original_centavos for m in self.nuevos)

    @property
    def con_separacion(self) -> int:
        """Movimientos con separación."""
        return sum(1 for m in self.movimientos if m.con_separacion)

    @property
    def descuadres(self) -> int:
        """Movimientos cuya suma de partes no coincide con la separación."""
        return sum(1 for m in self.movimientos if m.requiere_revision)

    @property
    def rango_fechas(self) -> tuple[date, date] | None:
        """Fecha mínima y máxima de las filas leídas."""
        fechas = [f.post_date for f in self.limpieza.filas]
        return (min(fechas), max(fechas)) if fechas else None


def mapa_catalogos(db: Session) -> dict[str, dict[str, tuple[int, str]]]:
    """Por catálogo: clave normalizada -> (id, valor). Incluye inactivos (registros antiguos)."""
    mapas: dict[str, dict[str, tuple[int, str]]] = {}
    for nombre, (modelo, _) in CATALOGOS_CARGA.items():
        filas = db.execute(
            select(modelo.id, modelo.valor).order_by(modelo.activo.desc(), modelo.id)
        )
        mapa: dict[str, tuple[int, str]] = {}
        for id_, valor in filas:
            mapa.setdefault(clave_catalogo(valor), (id_, valor))
        mapas[nombre] = mapa
    return mapas


def _valores_de_catalogo(fila: FilaLimpia) -> list[tuple[str, str]]:
    valores = [("lob", fila.lob), ("referencia_adicional", fila.referencia_adicional)]
    for clave in ("status", "stopper", "dependency", "owner", "next_action"):
        valores.append((clave, fila.comentario.get(clave)))  # type: ignore[arg-type]
    return [(c, v) for c, v in valores if v]


def leer_archivo(ruta: Path, hoy: date) -> PlanHistorico:
    """Lee y limpia el archivo (B11.1) sin tocar la base."""
    hoja = leer_hoja(ruta, alias_cc())
    limpieza = limpiar_filas(hoja.filas, hoja.columnas, hoy, usar_separacion=True)
    if hoja.vacias:
        limpieza.ignoradas += hoja.vacias
        limpieza.aviso(None, None, f"{hoja.vacias} filas totalmente vacías: se ignoran.")
    for nombre in hoja.desconocidas:
        limpieza.aviso(hoja.fila_encabezado, nombre, "Columna desconocida: se ignora.")
    return PlanHistorico(limpieza=limpieza, columnas_desconocidas=hoja.desconocidas)


def planear(db: Session, plan: PlanHistorico, modo: str) -> PlanHistorico:
    """Agrupa filas en movimientos, revisa catálogos y, en modo agregar, clasifica con B11.2."""
    plan.movimientos = []
    plan.desconocidos = {}
    catalogos = mapa_catalogos(db)
    limpieza = plan.limpieza
    for fila in limpieza.filas:
        for catalogo, valor in _valores_de_catalogo(fila):
            if clave_catalogo(valor) not in catalogos[catalogo]:
                clave = (catalogo, valor)
                if clave not in plan.desconocidos:
                    columna = CATALOGOS_CARGA[catalogo][1]
                    limpieza.aviso(
                        fila.fila, columna, f"Valor de catálogo desconocido: {valor[:100]}"
                    )
                plan.desconocidos[clave] = plan.desconocidos.get(clave, 0) + 1

    grupos: OrderedDict[tuple[object, ...], list[FilaLimpia]] = OrderedDict()
    for fila in limpieza.filas:
        if fila.separacion_centavos is not None:
            clave: tuple[object, ...] = (
                "sep",
                fila.post_date,
                fila.cuenta_agrupacion,
                fila.separacion_centavos,
            )
        else:
            clave = ("fila", fila.fila)
        grupos.setdefault(clave, []).append(fila)

    for filas in grupos.values():
        primera = filas[0]
        partes = sum(f.monto_centavos for f in filas)
        original = (
            primera.separacion_centavos if primera.separacion_centavos is not None else partes
        )
        movimiento = PlanMovimiento(
            filas=filas,
            monto_original_centavos=original,
            candidato=dedupe.Candidato(
                hash_base=dedupe.hash_base(
                    primera.post_date,
                    primera.account_number,
                    primera.trc_number,
                    primera.reference,
                    primera.descripcion,
                    primera.tipo,
                    primera.texto,
                    original,
                ),
                post_date=primera.post_date,
                account_number=primera.account_number,
                monto_centavos=original,
            ),
        )
        if partes != original:
            movimiento.requiere_revision = True
            movimiento.nota_revision = (
                f"Descuadre al importar: original {formatear_monto(original)}, "
                f"partes {formatear_monto(partes)}"
            )
            limpieza.aviso(
                primera.fila,
                "Separación de cuentas",
                f"{movimiento.nota_revision} (diferencia {texto_decimal(original - partes)}).",
            )
        for atributo, nombre in (
            ("por_confirmar", "Status"),
            ("monto_confirmado", "Monto Confirmado ?"),
        ):
            if len({getattr(f, atributo) for f in filas}) > 1:
                limpieza.aviso(
                    primera.fila, nombre, "Las filas del grupo no coinciden: se toma verdadero."
                )
        plan.movimientos.append(movimiento)

    for m in plan.movimientos:
        confirmado = any(f.monto_confirmado for f in m.filas)
        asunto = next((f.correo_asunto for f in m.filas if f.correo_asunto), None)
        if confirmado and not asunto:
            limpieza.aviso(
                m.primera.fila, "Correo Monto de Confirmación", "Monto confirmado sin asunto."
            )
        for f in m.filas:
            if f.comentario and "status" not in f.comentario:
                limpieza.aviso(
                    f.fila, "Comentarios_ Status", "Comentario sin Status: no se importa."
                )

    dedupe.asignar_ocurrencias([m.candidato for m in plan.movimientos])
    if modo == "agregar":
        dedupe.clasificar(db, [m.candidato for m in plan.movimientos])
    return plan
