"""Respaldo completo y cifrado de la base (sirve para SQLite y PostgreSQL).

Uso:
  python -m scripts.respaldar [--directorio data/respaldos] [--excel]
  python -m scripts.respaldar --generar-clave
  python -m scripts.respaldar --descifrar data/respaldos/AAAAMMDD_HHMMSS.db.cifrado

Crea data/respaldos/AAAAMMDD_HHMMSS.db con todas las tablas (copia verificada por conteos,
ver scripts/copiar_bd.py). Con --excel también guarda la hoja CC completa (incluye
eliminados). Si RESPALDO_CLAVE está definida, cada archivo se cifra (Fernet: AES-128 con
HMAC-SHA256), queda como .cifrado con permisos 600 y la copia sin cifrar se borra. En
producción RESPALDO_CLAVE es obligatoria (B10.17). Solo imprime nombres de archivo.
"""

import argparse
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from app import reloj
from app.config import obtener_configuracion
from app.db import crear_motor, metadata
from app.exporters import excel_cc
from scripts.copiar_bd import ErrorCopia, copiar

DIRECTORIO = Path("data") / "respaldos"
SUFIJO_CIFRADO = ".cifrado"


def _fernet(clave: str) -> Fernet:
    """Crea el cifrador; una clave mal formada da un error claro sin mostrarla."""
    try:
        return Fernet(clave.strip().encode("ascii"))
    except (ValueError, UnicodeEncodeError) as error:
        raise ErrorCopia("RESPALDO_CLAVE no es válida; genera una con --generar-clave.") from error


def _privado(ruta: Path) -> None:
    os.chmod(ruta, 0o600)


def cifrar_archivo(ruta: Path, clave: str) -> Path:
    """Cifra el archivo, borra el original y devuelve la ruta .cifrado."""
    destino = ruta.with_name(ruta.name + SUFIJO_CIFRADO)
    datos = _fernet(clave).encrypt(ruta.read_bytes())
    destino.write_bytes(datos)
    _privado(destino)
    ruta.unlink()
    return destino


def descifrar_archivo(ruta: Path, clave: str) -> Path:
    """Descifra un .cifrado junto a él (sin el sufijo). No sobrescribe."""
    if ruta.suffix != SUFIJO_CIFRADO:
        raise ErrorCopia(f"{ruta.name} no termina en {SUFIJO_CIFRADO}.")
    destino = ruta.with_suffix("")
    if destino.exists():
        raise ErrorCopia(f"Ya existe {destino.name}; muévelo antes de descifrar.")
    try:
        datos = _fernet(clave).decrypt(ruta.read_bytes())
    except InvalidToken as error:
        raise ErrorCopia("La clave no corresponde a este respaldo o el archivo cambió.") from error
    destino.write_bytes(datos)
    _privado(destino)
    return destino


def respaldar(
    url_origen: str, directorio: Path, con_excel: bool = False, clave: str = ""
) -> list[Path]:
    """Hace el respaldo y devuelve los archivos creados (cifrados si hay clave)."""
    if clave:
        _fernet(clave)  # Valida la clave antes de copiar nada.
    directorio.mkdir(parents=True, exist_ok=True)
    zona = ZoneInfo(obtener_configuracion().APP_TIMEZONE)
    marca = reloj.ahora().astimezone(zona).strftime("%Y%m%d_%H%M%S")
    ruta = directorio / f"{marca}.db"
    if ruta.exists() or ruta.with_name(ruta.name + SUFIJO_CIFRADO).exists():
        raise ErrorCopia(f"Ya existe un respaldo {marca}; espera un segundo y repite.")
    origen = crear_motor(url_origen)
    destino = crear_motor(f"sqlite:///{ruta.as_posix()}")
    creados = [ruta]
    try:
        metadata.create_all(destino)
        copiar(origen, destino, avisar=lambda _: None)
        destino.dispose()
        _privado(ruta)
        if con_excel:
            with Session(origen) as sesion:
                excel = excel_cc.respaldar(sesion, directorio)
            _privado(excel)
            creados.append(excel)
        if clave:
            creados = [cifrar_archivo(archivo, clave) for archivo in creados]
    except Exception:
        destino.dispose()
        for archivo in creados:
            archivo.unlink(missing_ok=True)
        raise
    finally:
        origen.dispose()
        destino.dispose()
    return creados


def main(argumentos: list[str] | None = None) -> int:
    lector = argparse.ArgumentParser(description=__doc__)
    lector.add_argument("--directorio", type=Path, default=DIRECTORIO)
    lector.add_argument("--excel", action="store_true", help="También la hoja CC en Excel.")
    lector.add_argument(
        "--generar-clave", action="store_true", help="Imprime una clave nueva y termina."
    )
    lector.add_argument("--descifrar", type=Path, help="Descifra un respaldo .cifrado.")
    opciones = lector.parse_args(argumentos)
    if opciones.generar_clave:
        print(Fernet.generate_key().decode("ascii"))
        return 0
    configuracion = obtener_configuracion()
    clave = configuracion.RESPALDO_CLAVE.strip()
    try:
        if opciones.descifrar:
            if not clave:
                raise ErrorCopia("Define RESPALDO_CLAVE para descifrar.")
            print(f"Respaldo descifrado: {descifrar_archivo(opciones.descifrar, clave)}")
            return 0
        if not clave and configuracion.es_produccion:
            raise ErrorCopia("En producción los respaldos van cifrados: define RESPALDO_CLAVE.")
        if not clave:
            print("Aviso: RESPALDO_CLAVE vacía; el respaldo queda sin cifrar.", file=sys.stderr)
        creados = respaldar(configuracion.DATABASE_URL, opciones.directorio, opciones.excel, clave)
    except ErrorCopia as error:
        print(f"No se hizo la operación: {error}", file=sys.stderr)
        return 1
    for archivo in creados:
        print(f"Respaldo creado: {archivo}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
