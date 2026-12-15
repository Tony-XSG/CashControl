"""Siembra roles, permisos y catálogos desde la guía de Excel. Se puede repetir.

Uso: python -m scripts.sembrar_catalogos [--archivo referencia/GuiaProcesoBancos.xlsx]
                                        [--depurar-lob]
"""

import argparse
import sys
from pathlib import Path

from app.db import FabricaSesion
from seeds.catalogos_desde_excel import (
    ErrorGuia,
    desactivar_fuera_de_lista,
    leer_guia,
    sembrar_catalogos,
)
from seeds.roles_permisos import sembrar_roles_permisos

RUTA_GUIA = Path("referencia") / "GuiaProcesoBancos.xlsx"


def main(argumentos: list[str] | None = None) -> int:
    """Lee la guía y siembra todo en una sola transacción. Devuelve el código de salida."""
    lector = argparse.ArgumentParser(description=__doc__)
    lector.add_argument("--archivo", type=Path, default=RUTA_GUIA)
    lector.add_argument(
        "--depurar-lob",
        action="store_true",
        help="Desactiva las LoB activas que no estén en seeds/cat_lob.txt (no borra nada).",
    )
    opciones = lector.parse_args(argumentos)
    if not opciones.archivo.is_file():
        print(f"No se encontró la guía en {opciones.archivo}.", file=sys.stderr)
        return 1
    try:
        datos = leer_guia(opciones.archivo)
    except ErrorGuia as error:
        print(f"Error en la guía: {error}", file=sys.stderr)
        return 1
    with FabricaSesion.begin() as sesion:
        roles = sembrar_roles_permisos(sesion)
        resumen = sembrar_catalogos(sesion, datos)
        desactivadas = 0
        if opciones.depurar_lob:
            lob = [v.valor for v in datos["cat_lob"]]
            desactivadas = desactivar_fuera_de_lista(sesion, "cat_lob", lob)
    print(f"Roles creados: {roles.roles_creados}. Permisos creados: {roles.permisos_creados}.")
    print("Catálogo                   leídos  creados  ya existían")
    for tabla, (creados, existentes) in resumen.items():
        print(f"{tabla:<26} {creados + existentes:>6}  {creados:>7}  {existentes:>11}")
    if opciones.depurar_lob:
        print(f"LoB desactivadas por no estar en seeds/cat_lob.txt: {desactivadas}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
