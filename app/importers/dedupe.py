"""Decisión de qué movimientos son nuevos (B11.2, algoritmo determinista).

Lo usan la carga diaria y la histórica en modo agregar.
"""

import hashlib
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.movimientos import Movimiento

EXACTA, FLEXIBLE, ELIMINADA, NUEVA = "exacta", "flexible", "eliminada", "nueva"


def _normalizar(valor: str | None) -> str:
    return " ".join((valor or "").upper().split())


def hash_base(
    post_date: date,
    account_number: str | None,
    trc_number: str | None,
    reference: str | None,
    descripcion_banco: str | None,
    tipo_banco: str | None,
    texto_banco: str | None,
    monto_centavos: int,
) -> str:
    """SHA-256 de los campos del banco unidos con | (B11.2, paso 1)."""
    partes = [
        post_date.isoformat(),
        *(
            _normalizar(v)
            for v in (
                account_number,
                trc_number,
                reference,
                descripcion_banco,
                tipo_banco,
                texto_banco,
            )
        ),
        str(monto_centavos),
    ]
    return hashlib.sha256("|".join(partes).encode("utf-8")).hexdigest()


@dataclass
class Candidato:
    """Un movimiento del archivo que se compara con la base."""

    hash_base: str
    post_date: date
    account_number: str | None
    monto_centavos: int
    hash_clave: str = ""
    resultado: str = NUEVA
    movimiento_id: int | None = None


def asignar_ocurrencias(candidatos: list[Candidato]) -> None:
    """hash_clave = hash_base-ocurrencia, en el orden del archivo (paso 2)."""
    contador: dict[str, int] = defaultdict(int)
    for c in candidatos:
        contador[c.hash_base] += 1
        c.hash_clave = f"{c.hash_base}-{contador[c.hash_base]}"


def clasificar(db: Session, candidatos: list[Candidato]) -> None:
    """Marca cada candidato como exacta, eliminada, flexible o nueva (pasos 3 a 6)."""
    if not candidatos:
        return
    desde = min(c.post_date for c in candidatos)
    hasta = max(c.post_date for c in candidatos)
    existentes = list(
        db.execute(
            select(
                Movimiento.id,
                Movimiento.hash_clave,
                Movimiento.post_date,
                Movimiento.account_number,
                Movimiento.monto_original_centavos,
                Movimiento.eliminado,
            ).where(Movimiento.post_date >= desde, Movimiento.post_date <= hasta)
        )
    )
    por_hash = {e.hash_clave: e for e in existentes}
    cubiertos: set[int] = set()
    for c in candidatos:
        e = por_hash.get(c.hash_clave)
        if e is not None:
            c.resultado = ELIMINADA if e.eliminado else EXACTA
            c.movimiento_id = e.id
            cubiertos.add(e.id)
    libres: dict[tuple[date, int], list] = defaultdict(list)  # type: ignore[type-arg]
    for e in existentes:
        if e.id not in cubiertos:
            libres[(e.post_date, e.monto_original_centavos)].append(e)
    for c in candidatos:
        if c.resultado != NUEVA:
            continue
        opciones = libres.get((c.post_date, c.monto_centavos), [])
        for e in opciones:
            if not c.account_number or not e.account_number or c.account_number == e.account_number:
                c.resultado = ELIMINADA if e.eliminado else FLEXIBLE
                c.movimiento_id = e.id
                opciones.remove(e)
                break


def hash_libre(db: Session, candidato: Candidato, usados: set[str]) -> str:
    """Si el hash_clave ya existe por colisión, sube la ocurrencia hasta uno libre (paso 6)."""
    base, _, ocurrencia = candidato.hash_clave.rpartition("-")
    numero = int(ocurrencia)
    clave = candidato.hash_clave
    while clave in usados or db.scalar(select(Movimiento.id).where(Movimiento.hash_clave == clave)):
        numero += 1
        clave = f"{base}-{numero}"
    usados.add(clave)
    return clave
