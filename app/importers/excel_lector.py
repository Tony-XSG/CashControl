"""Validación de archivos subidos (B10.8) y lectura de la hoja con encabezados (B11.1, 1-4)."""

import io
import os
import secrets
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import load_workbook

from app.config import obtener_configuracion
from app.importers.limpieza import normalizar_encabezado

# Carpeta de datos locales (fuera de git). Las pruebas la cambian por una temporal.
DIRECTORIO_DATOS = Path(__file__).resolve().parents[2] / "data"

FIRMA_ZIP = b"PK\x03\x04"
MAX_DESCOMPRIMIDO = 200 * 1024 * 1024
MAX_ENTRADAS_ZIP = 2000
MAX_FILAS = 200_000
FILAS_BUSQUEDA_ENCABEZADO = 15
HOJA_PREFERIDA = "CC"


class ErrorArchivo(ValueError):
    """El archivo no cumple las reglas de B10.8 o no tiene la forma esperada."""


def directorio_temporal() -> Path:
    """data/tmp, creada si no existe."""
    ruta = DIRECTORIO_DATOS / "tmp"
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def directorio_respaldos() -> Path:
    """data/respaldos, creada si no existe."""
    ruta = DIRECTORIO_DATOS / "respaldos"
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def limite_bytes() -> int:
    """Tamaño máximo de subida en bytes (MAX_UPLOAD_MB)."""
    return obtener_configuracion().MAX_UPLOAD_MB * 1024 * 1024


def validar_archivo(nombre: str, contenido: bytes) -> None:
    """Reglas de B10.8 sobre nombre y contenido. Lanza ErrorArchivo con un motivo claro."""
    if len(contenido) > limite_bytes():
        mb = obtener_configuracion().MAX_UPLOAD_MB
        raise ErrorArchivo(f"El archivo supera el máximo de {mb} MB.")
    if not nombre.lower().endswith(".xlsx"):
        raise ErrorArchivo("Solo se aceptan archivos .xlsx (no .xlsm ni .xls).")
    if not contenido.startswith(FIRMA_ZIP):
        raise ErrorArchivo("El archivo no es un .xlsx válido.")
    try:
        with zipfile.ZipFile(io.BytesIO(contenido)) as zip_:
            entradas = zip_.infolist()
    except zipfile.BadZipFile as error:
        raise ErrorArchivo("El archivo no es un .xlsx válido.") from error
    if len(entradas) > MAX_ENTRADAS_ZIP:
        raise ErrorArchivo("El archivo tiene demasiadas partes internas.")
    nombres = {e.filename for e in entradas}
    if "[Content_Types].xml" not in nombres:
        raise ErrorArchivo("El archivo no es un .xlsx válido.")
    if any(n.lower().endswith("vbaproject.bin") for n in nombres):
        raise ErrorArchivo("El archivo contiene macros y no se acepta.")
    if sum(e.file_size for e in entradas) > MAX_DESCOMPRIMIDO:
        raise ErrorArchivo("El archivo descomprimido supera 200 MB.")


def guardar_temporal(contenido: bytes) -> Path:
    """Guarda con nombre aleatorio en data/tmp con permisos 600."""
    ruta = directorio_temporal() / f"{secrets.token_hex(16)}.xlsx"
    descriptor = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as archivo:
        archivo.write(contenido)
    return ruta


def borrar_temporal(ruta: str | Path | None) -> None:
    """Borra el archivo temporal si existe; solo dentro de data/tmp."""
    if not ruta:
        return
    destino = Path(ruta).resolve()
    if destino.parent != directorio_temporal().resolve():
        return
    destino.unlink(missing_ok=True)


@dataclass
class Hoja:
    """Filas de datos de la hoja, con el mapa de columnas por nombre normalizado."""

    nombre: str
    fila_encabezado: int  # Número de fila del archivo (desde 1).
    columnas: dict[str, int]  # Nombre canónico -> índice de columna.
    desconocidas: list[str] = field(default_factory=list)
    filas: list[tuple[int, tuple[object, ...]]] = field(default_factory=list)
    vacias: int = 0  # Filas totalmente vacías debajo de los encabezados (no se guardan).


def _filas_de(ruta: Path) -> tuple[str, Iterator[tuple[object, ...]], object]:
    libro = load_workbook(ruta, read_only=True, data_only=True)
    nombre = HOJA_PREFERIDA if HOJA_PREFERIDA in libro.sheetnames else libro.sheetnames[0]
    return nombre, libro[nombre].iter_rows(values_only=True), libro


def leer_hoja(ruta: Path, alias: dict[str, str]) -> Hoja:
    """Abre en solo lectura, ubica los encabezados y devuelve las filas con su número.

    `alias` mapea cada nombre normalizado aceptado al nombre canónico de la columna.
    """
    try:
        nombre, iterador, libro = _filas_de(ruta)
    except Exception as error:  # openpyxl lanza varios tipos ante archivos dañados.
        raise ErrorArchivo("No se pudo abrir el archivo de Excel.") from error
    try:
        previas: list[tuple[object, ...]] = []
        encabezado: int | None = None
        for i, fila in enumerate(iterador, start=1):
            previas.append(tuple(fila))
            normalizados = {normalizar_encabezado(c) for c in fila}
            if {"post date", "amount"} <= {alias.get(n, n) for n in normalizados}:
                encabezado = i
                break
            if i >= FILAS_BUSQUEDA_ENCABEZADO:
                break
        if encabezado is None:
            raise ErrorArchivo("No se encontraron los encabezados Post Date y Amount.")
        columnas: dict[str, int] = {}
        desconocidas: list[str] = []
        for j, celda in enumerate(previas[-1]):
            normal = normalizar_encabezado(celda)
            if not normal:
                continue
            canonico = alias.get(normal)
            if canonico is None:
                desconocidas.append(str(celda).strip())
            elif canonico not in columnas:
                columnas[canonico] = j
        hoja = Hoja(nombre, encabezado, columnas, desconocidas)
        for numero, fila in enumerate(iterador, start=encabezado + 1):
            if all(c is None or (isinstance(c, str) and not c.strip()) for c in fila):
                hoja.vacias += 1
                continue
            if len(hoja.filas) >= MAX_FILAS:
                raise ErrorArchivo(f"El archivo supera el máximo de {MAX_FILAS} filas.")
            hoja.filas.append((numero, tuple(fila)))
        return hoja
    finally:
        libro.close()  # type: ignore[attr-defined]
