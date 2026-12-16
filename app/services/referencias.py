"""Formato de Additional Reference del Cierre de bancos (Cambio 1, secciones 3 y 4).

Funciones puras, sin base de datos: las usan la migración 0002, las semillas, la carga
histórica y el servicio de cierres. Forma: «CÓDIGO B<n> MM-AA[ SUFIJO]», en mayúsculas.
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

LONGITUD_REFERENCIA = 60
LONGITUD_CODIGO = 30
LONGITUD_SUFIJO = 60

# Expresión regular de la sección 4, sobre el valor ya normalizado.
PATRON_REFERENCIA = re.compile(
    r"^(?P<lob>.+?) B(?P<n>[0-9]+)"
    r"(?: (?P<mm>0[1-9]|1[0-2])-(?P<aa>[0-9]{2}))?"
    r"(?: (?P<ext>[A-Z][A-Z0-9]*(?:\s*-\s*[A-Z0-9]+)*))?$"
)
PATRON_SUFIJO = re.compile(r"^[A-Z][A-Z0-9]*(?:\s*-\s*[A-Z0-9]+)*$")
PATRON_PERIODO = re.compile(r"^(?P<anio>[0-9]{4})-(?P<mes>0[1-9]|1[0-2])$")
# Un código no puede contener « B<dígito>»: la referencia dejaría de leerse sin ambigüedad.
PATRON_CODIGO_AMBIGUO = re.compile(r"(?:^| )B[0-9]")
_ESPACIOS = re.compile(r"\s+")
_GUION = re.compile(r"\s*-\s*")


class ErrorReferencia(ValueError):
    """Un código, sufijo, periodo o referencia no cumple el formato."""


@dataclass(frozen=True)
class Interpretacion:
    """Partes estructuradas de una referencia."""

    lob_codigo: str
    numero_b: int
    periodo: str | None
    sufijo: str | None
    es_extraordinario: bool


def normalizar(valor: str | None) -> str:
    """Recorta, pasa a mayúsculas y colapsa espacios (incluye saltos y no separables)."""
    return _ESPACIOS.sub(" ", (valor or "").replace("\xa0", " ")).strip().upper()


def normalizar_sufijo(sufijo: str | None) -> str | None:
    """Sufijo extraordinario en forma canónica («EXT - 1»). Vacío pasa a None."""
    texto = normalizar(sufijo)
    if not texto:
        return None
    if not PATRON_SUFIJO.match(texto):
        raise ErrorReferencia(
            "El sufijo extraordinario empieza con una letra y solo lleva letras, números y "
            "guiones (por ejemplo EXT o EXT - 1)."
        )
    texto = _GUION.sub(" - ", texto)
    if len(texto) > LONGITUD_SUFIJO:
        raise ErrorReferencia(f"El sufijo extraordinario admite {LONGITUD_SUFIJO} caracteres.")
    return texto


def es_sufijo_extraordinario(sufijo: str | None, base: str) -> bool:
    """Verdadero si el sufijo es la base (EXT) o una variante numerada (EXT - 1)."""
    if not sufijo:
        return False
    base = normalizar(base)
    return sufijo == base or sufijo.startswith(f"{base} - ")


def normalizar_codigo(codigo: str | None) -> str | None:
    """Código de cierre de una LoB (puede llevar espacios o guiones). Vacío pasa a None."""
    texto = normalizar(codigo)
    if not texto:
        return None
    if len(texto) > LONGITUD_CODIGO:
        raise ErrorReferencia(f"El código de cierre admite {LONGITUD_CODIGO} caracteres.")
    if PATRON_CODIGO_AMBIGUO.search(texto):
        raise ErrorReferencia(
            "El código de cierre no puede tener una palabra que empiece con B seguida de un "
            "número, porque se confundiría con el número B."
        )
    return texto


def periodo_de_partes(mm: str, aa: str) -> str:
    """MM y AA de la referencia a periodo AAAA-MM (año 2000 más AA)."""
    return f"{2000 + int(aa):04d}-{mm}"


def validar_periodo(periodo: str | None) -> tuple[int, int]:
    """Devuelve (año, mes) de un periodo AAAA-MM válido."""
    coincidencia = PATRON_PERIODO.match((periodo or "").strip())
    if not coincidencia:
        raise ErrorReferencia("El periodo debe tener el formato AAAA-MM (por ejemplo 2026-12).")
    return int(coincidencia["anio"]), int(coincidencia["mes"])


def interpretar(valor: str | None, sufijo_extraordinario: str = "EXT") -> Interpretacion | None:
    """Lee una referencia con la expresión regular de la sección 4. None si no coincide."""
    texto = normalizar(valor)
    coincidencia = PATRON_REFERENCIA.match(texto)
    if not coincidencia:
        return None
    periodo = None
    if coincidencia["mm"]:
        periodo = periodo_de_partes(coincidencia["mm"], coincidencia["aa"])
    sufijo = _GUION.sub(" - ", coincidencia["ext"]) if coincidencia["ext"] else None
    return Interpretacion(
        lob_codigo=coincidencia["lob"],
        numero_b=int(coincidencia["n"]),
        periodo=periodo,
        sufijo=sufijo,
        es_extraordinario=es_sufijo_extraordinario(sufijo, sufijo_extraordinario),
    )


def formar(codigo: str, numero_b: int, periodo: str, sufijo: str | None = None) -> str:
    """Genera la referencia (V5): «CPE B89 12-26» o «CPE B90 12-26 EXT - 1»."""
    codigo_limpio = normalizar_codigo(codigo)
    if not codigo_limpio:
        raise ErrorReferencia("Define el código de cierre de esta línea en Catálogos.")
    if numero_b < 1:
        raise ErrorReferencia("El número B debe ser un entero positivo.")
    anio, mes = validar_periodo(periodo)
    referencia = f"{codigo_limpio} B{numero_b} {mes:02d}-{anio % 100:02d}"
    sufijo_limpio = normalizar_sufijo(sufijo)
    if sufijo_limpio:
        referencia = f"{referencia} {sufijo_limpio}"
    if len(referencia) > LONGITUD_REFERENCIA:
        raise ErrorReferencia(
            f"La referencia «{referencia}» pasa de {LONGITUD_REFERENCIA} caracteres."
        )
    return referencia


def codigo_por_defecto(lob: str) -> str | None:
    """Sin referencias históricas: la LoB en mayúsculas con espacios colapsados."""
    texto = normalizar(lob)[:LONGITUD_CODIGO].strip()
    try:
        return normalizar_codigo(texto)
    except ErrorReferencia:
        return None


def deducir_codigos(
    lobs: Iterable[str], pares: Iterable[tuple[str, str]], sufijo_extraordinario: str = "EXT"
) -> dict[str, str | None]:
    """Código de cierre de cada LoB a partir de pares (LoB, referencia histórica).

    Se usa el prefijo más frecuente de esa LoB; si empatan, el primero en orden alfabético.
    Sin prefijo válido, la LoB en mayúsculas (decisión C9 del plan del Cambio 1).
    """
    conteos: dict[str, Counter[str]] = {}
    for lob, referencia in pares:
        leida = interpretar(referencia, sufijo_extraordinario)
        if leida is None:
            continue
        try:
            codigo = normalizar_codigo(leida.lob_codigo)
        except ErrorReferencia:
            continue
        if codigo:
            conteos.setdefault(lob, Counter())[codigo] += 1
    resultado: dict[str, str | None] = {}
    for lob in lobs:
        contador = conteos.get(lob)
        if contador:
            mayor = max(contador.values())
            resultado[lob] = min(c for c, n in contador.items() if n == mayor)
        else:
            resultado[lob] = codigo_por_defecto(lob)
    return resultado


def campos_historico(valor: str, sufijo_extraordinario: str = "EXT") -> dict[str, object]:
    """Columnas de un valor histórico (carga histórica, semillas): siempre cerrado (R8)."""
    normalizado = normalizar(valor)
    campos: dict[str, object] = {
        "valor": normalizado,
        "origen": "historico",
        "estado": "cerrado",
        "es_extraordinario": False,
        "lob_codigo": None,
        "numero_b": None,
        "sufijo_extraordinario": None,
        "periodo": None,
    }
    leida = interpretar(normalizado, sufijo_extraordinario)
    if leida is not None:
        campos.update(
            lob_codigo=leida.lob_codigo[:LONGITUD_CODIGO],
            numero_b=leida.numero_b,
            es_extraordinario=leida.es_extraordinario,
            sufijo_extraordinario=leida.sufijo,
            periodo=leida.periodo,
        )
    return campos
