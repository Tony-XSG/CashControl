"""Lee los valores semilla de los catálogos desde la guía de Excel (final de B7).

Solo se ejecuta en la máquina local: la guía tiene datos sensibles y nunca se copia.
Ningún valor se escribe a mano aquí, salvo los cuatro ejemplos de cat_next_action que
la especificación transcribe de la hoja DefinicionesCatalogos.
"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.catalogos import CATALOGOS
from app.services import auditoria_service

HOJA_CATALOGOS = "Catalogos"
HOJA_CC = "CC"
FILAS_BUSQUEDA_ENCABEZADO = 15

# Encabezado normalizado de la hoja Catalogos -> tabla destino.
# cat_lob ya no sale de la hoja: viene de seeds/cat_lob.txt (ver DECISIONES).
COLUMNAS_CATALOGOS: dict[str, str] = {
    "stopper": "cat_stopper",
    "dependency": "cat_dependency",
    "status": "cat_status",
    "responsable": "cat_owner",
}

# Errores de captura conocidos (en minúsculas) -> grafía corregida.
CORRECCIONES: dict[str, str] = {"falta de resgitro": "Falta de registro"}

# Cuatro ejemplos de la hoja DefinicionesCatalogos transcritos en B7.
NEXT_ACTION_INICIAL: tuple[str, ...] = (
    "Solicitar soporte al broker",
    "Pedir creación del registro a Control Desk",
    "Validar sobrepago con UW",
    "Devolver pago erróneo",
)

RUTA_LOB = Path(__file__).resolve().parent / "cat_lob.txt"

SIN_COMPROBANTE = "sin comprobante"
PATRON_PERIODO = re.compile(r"(\d{2})-(\d{2})$")


class ErrorGuia(ValueError):
    """La guía no tiene la forma esperada."""


@dataclass(frozen=True)
class ValorCatalogo:
    """Un valor semilla con su orden y, en referencia adicional, su periodo."""

    valor: str
    orden: int
    periodo: str | None = None


def normalizar_encabezado(texto: object) -> str:
    """Minúsculas, sin acentos y con espacios colapsados."""
    if texto is None:
        return ""
    sin_acentos = unicodedata.normalize("NFKD", str(texto))
    sin_acentos = "".join(c for c in sin_acentos if not unicodedata.combining(c))
    return " ".join(sin_acentos.lower().split())


def limpiar_valor(valor: object) -> str | None:
    """Convierte a texto sin espacios sobrantes. Vacío pasa a None."""
    if valor is None:
        return None
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    texto = " ".join(str(valor).replace(" ", " ").split())
    if not texto:
        return None
    return CORRECCIONES.get(texto.lower(), texto)


def deducir_periodo(valor: str) -> str | None:
    """Si el valor termina en MM-AA devuelve AAAA-MM (B86 09-26 -> 2026-09)."""
    coincidencia = PATRON_PERIODO.search(valor)
    if not coincidencia:
        return None
    mes, anio = int(coincidencia.group(1)), int(coincidencia.group(2))
    if not 1 <= mes <= 12:
        return None
    return f"{2000 + anio:04d}-{mes:02d}"


def _distintos(valores: Iterable[str | None]) -> list[str]:
    """Quita vacíos y duplicados (sin distinguir mayúsculas), conservando el orden."""
    vistos: set[str] = set()
    resultado: list[str] = []
    for valor in valores:
        if valor and valor.lower() not in vistos:
            vistos.add(valor.lower())
            resultado.append(valor)
    return resultado


def _filas(ruta: Path, hoja: str) -> list[tuple[object, ...]]:
    """Lee todas las filas de una hoja en modo de solo lectura."""
    libro = load_workbook(ruta, read_only=True, data_only=True)
    try:
        if hoja not in libro.sheetnames:
            raise ErrorGuia(f"La guía no tiene la hoja {hoja}.")
        return [tuple(fila) for fila in libro[hoja].iter_rows(values_only=True)]
    finally:
        libro.close()


def _ubicar_encabezados(
    filas: list[tuple[object, ...]], buscados: Iterable[str]
) -> dict[str, tuple[int, int]]:
    """Ubica (fila, columna) de cada encabezado buscado en las primeras filas."""
    encontrados: dict[str, tuple[int, int]] = {}
    for i, fila in enumerate(filas[:FILAS_BUSQUEDA_ENCABEZADO]):
        for j, celda in enumerate(fila):
            nombre = normalizar_encabezado(celda)
            if nombre in buscados and nombre not in encontrados:
                encontrados[nombre] = (i, j)
    return encontrados


def leer_hoja_catalogos(filas: list[tuple[object, ...]]) -> dict[str, list[str]]:
    """Extrae los valores de cada columna de catálogo de la hoja Catalogos."""
    ubicaciones = _ubicar_encabezados(filas, COLUMNAS_CATALOGOS)
    faltantes = sorted(set(COLUMNAS_CATALOGOS) - set(ubicaciones))
    if faltantes:
        raise ErrorGuia(f"Faltan columnas en la hoja Catalogos: {', '.join(faltantes)}.")
    resultado: dict[str, list[str]] = {}
    for encabezado, (fila, columna) in ubicaciones.items():
        valores = (
            limpiar_valor(f[columna]) if columna < len(f) else None for f in filas[fila + 1 :]
        )
        resultado[COLUMNAS_CATALOGOS[encabezado]] = _distintos(valores)
    return resultado


def leer_referencias_adicionales(filas: list[tuple[object, ...]]) -> list[str]:
    """Valores distintos de Additional Reference en filas con Post Date o Amount."""
    buscados = {"additional reference", "post date", "amount"}
    ubicaciones = _ubicar_encabezados(filas, buscados)
    if set(ubicaciones) != buscados:
        raise ErrorGuia(
            "La hoja CC no tiene los encabezados Additional Reference, Post Date y Amount."
        )
    fila_encabezado, col_ref = ubicaciones["additional reference"]
    col_fecha = ubicaciones["post date"][1]
    col_monto = ubicaciones["amount"][1]
    valores: list[str | None] = []
    for fila in filas[fila_encabezado + 1 :]:
        celdas = list(fila) + [None] * (max(col_ref, col_fecha, col_monto) + 1 - len(fila))
        if celdas[col_fecha] is None and celdas[col_monto] is None:
            continue  # Totales o notas debajo de los datos (B7, B11.1.5).
        valor = limpiar_valor(celdas[col_ref])
        if valor and valor.lower() != SIN_COMPROBANTE:
            valores.append(valor)
    return _distintos(valores)


def leer_lista_lob(ruta: Path = RUTA_LOB) -> list[str]:
    """Lee la lista oficial de LoB: una por línea, sin comentarios ni repetidos."""
    lineas = ruta.read_text(encoding="utf-8").splitlines()
    return _distintos(limpiar_valor(x) for x in lineas if not x.lstrip().startswith("#"))


def leer_guia(ruta: Path) -> dict[str, list[ValorCatalogo]]:
    """Devuelve los valores semilla de los siete catálogos a partir de la guía."""
    catalogos = leer_hoja_catalogos(_filas(ruta, HOJA_CATALOGOS))
    catalogos["cat_lob"] = leer_lista_lob()
    resultado = {
        tabla: [ValorCatalogo(v, i) for i, v in enumerate(valores, start=1)]
        for tabla, valores in catalogos.items()
    }
    resultado["cat_next_action"] = [
        ValorCatalogo(v, i) for i, v in enumerate(NEXT_ACTION_INICIAL, start=1)
    ]
    referencias = leer_referencias_adicionales(_filas(ruta, HOJA_CC))
    resultado["cat_referencia_adicional"] = [
        ValorCatalogo(v, i, deducir_periodo(v)) for i, v in enumerate(referencias, start=1)
    ]
    return resultado


def sembrar_catalogos(
    sesion: Session, datos: dict[str, list[ValorCatalogo]]
) -> dict[str, tuple[int, int]]:
    """Inserta los valores que falten. Devuelve por tabla (creados, ya existentes).

    Compara sin distinguir mayúsculas; ejecutarlo dos veces no duplica nada.
    Cada valor creado deja su auditoría CATALOGO_CREAR. No hace commit.
    """
    resumen: dict[str, tuple[int, int]] = {}
    for tabla, valores in datos.items():
        modelo = CATALOGOS[tabla]
        existentes = {v.lower() for v in sesion.scalars(select(modelo.valor))}
        creados = 0
        for semilla in valores:
            if semilla.valor.lower() in existentes:
                continue
            fila = modelo(valor=semilla.valor, orden=semilla.orden)
            if semilla.periodo is not None:
                fila.periodo = semilla.periodo  # type: ignore[attr-defined]
            sesion.add(fila)
            sesion.flush()
            auditoria_service.registrar(
                sesion,
                "CATALOGO_CREAR",
                entidad=tabla,
                entidad_id=fila.id,
                despues={"valor": semilla.valor, "periodo": semilla.periodo},
                detalle="Semilla desde la guía",
            )
            existentes.add(semilla.valor.lower())
            creados += 1
        resumen[tabla] = (creados, len(valores) - creados)
    return resumen


def desactivar_fuera_de_lista(sesion: Session, tabla: str, valores: list[str]) -> int:
    """Desactiva (sin borrar) los valores activos de un catálogo que no están en la lista.

    Se usa una sola vez para depurar cat_lob; la siembra normal nunca desactiva nada,
    para no tocar los valores que el administrador agregue después. No hace commit.
    """
    modelo = CATALOGOS[tabla]
    permitidos = {v.lower() for v in valores}
    desactivados = 0
    for fila in sesion.scalars(select(modelo).where(modelo.activo.is_(True))):
        if fila.valor.lower() in permitidos:
            continue
        fila.activo = False
        sesion.flush()
        auditoria_service.registrar(
            sesion,
            "CATALOGO_DESACTIVAR",
            entidad=tabla,
            entidad_id=fila.id,
            antes={"activo": True},
            despues={"activo": False},
            detalle="Depuración con la lista oficial",
        )
        desactivados += 1
    return desactivados
