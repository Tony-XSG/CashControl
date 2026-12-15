"""Copia todos los datos entre dos bases (por ejemplo, de SQLite a PostgreSQL).

Uso:
  python -m scripts.copiar_bd --origen URL_ORIGEN --destino URL_DESTINO

Las URL se pueden dar también con las variables COPIA_ORIGEN y COPIA_DESTINO (recomendado:
así las contraseñas no quedan en el historial de la terminal). El destino debe tener las
tablas creadas (alembic upgrade head) y estar vacío. Copia en orden de dependencias, en lotes
de 1000 filas y en una sola transacción; al final compara los conteos de cada tabla. Solo
imprime conteos, nunca datos.
"""

import argparse
import os
import sys
from collections.abc import Callable

from sqlalchemy import Engine, Integer, Table, func, insert, inspect, select, text
from sqlalchemy.engine import make_url

import app.models  # noqa: F401  Registra todas las tablas.
from app.db import crear_motor, metadata

TAMANO_LOTE = 1000


class ErrorCopia(RuntimeError):
    """La copia no se puede hacer o no cuadró."""


def tablas_en_orden() -> list[Table]:
    """Tablas en orden de dependencias (primero las referenciadas)."""
    return list(metadata.sorted_tables)


def contar(motor: Engine) -> dict[str, int]:
    """Filas por tabla."""
    with motor.connect() as conexion:
        return {
            t.name: conexion.scalar(select(func.count()).select_from(t)) or 0
            for t in tablas_en_orden()
        }


def _verificar_destino(destino: Engine) -> None:
    faltan = set(metadata.tables) - set(inspect(destino).get_table_names())
    if faltan:
        raise ErrorCopia(
            f"Al destino le faltan {len(faltan)} tablas. Ejecuta antes: alembic upgrade head"
        )
    con_datos = {t: n for t, n in contar(destino).items() if n}
    if con_datos:
        raise ErrorCopia(f"El destino no está vacío ({sum(con_datos.values())} filas).")


def _ajustar_secuencias(conexion, tablas: list[Table]) -> None:  # type: ignore[no-untyped-def]
    """En PostgreSQL, las secuencias de los id siguen después del id más alto copiado.

    Es el único SQL propio de un motor del proyecto (justificado en docs/DECISIONES.md):
    sin esto, el siguiente INSERT del sistema chocaría con un id copiado.
    """
    for tabla in tablas:
        if "id" not in tabla.c or not isinstance(tabla.c.id.type, Integer):
            continue
        conexion.execute(
            text(
                "SELECT setval(pg_get_serial_sequence(:tabla, 'id'), "
                "COALESCE((SELECT MAX(id) FROM " + tabla.name + "), 0) + 1, false)"
            ),
            {"tabla": tabla.name},
        )


def copiar(
    origen: Engine, destino: Engine, avisar: Callable[[str], None] = print
) -> dict[str, int]:
    """Copia todas las tablas y verifica conteos. Devuelve las filas por tabla."""
    _verificar_destino(destino)
    tablas = tablas_en_orden()
    esperados = contar(origen)
    with origen.connect() as lectura, destino.begin() as escritura:
        for tabla in tablas:
            resultado = lectura.execution_options(yield_per=TAMANO_LOTE).execute(
                select(tabla).order_by(*tabla.primary_key.columns)
            )
            copiadas = 0
            for lote in resultado.mappings().partitions(TAMANO_LOTE):
                escritura.execute(insert(tabla), [dict(f) for f in lote])
                copiadas += len(lote)
            avisar(f"{tabla.name}: {copiadas} filas")
        if destino.dialect.name == "postgresql":
            _ajustar_secuencias(escritura, tablas)
        obtenidos = {
            t.name: escritura.scalar(select(func.count()).select_from(t)) or 0 for t in tablas
        }
        diferentes = [t for t in esperados if esperados[t] != obtenidos[t]]
        if diferentes:
            raise ErrorCopia(f"Los conteos no coinciden en: {', '.join(diferentes)}")
    return obtenidos


def _url(valor: str | None, variable: str) -> str:
    url = valor or os.environ.get(variable)
    if not url:
        raise ErrorCopia(f"Falta la URL (opción o variable {variable}).")
    return url


def _sin_credenciales(url: str) -> str:
    return make_url(url).render_as_string(hide_password=True)


def main(argumentos: list[str] | None = None) -> int:
    lector = argparse.ArgumentParser(description=__doc__)
    lector.add_argument("--origen")
    lector.add_argument("--destino")
    opciones = lector.parse_args(argumentos)
    try:
        url_origen = _url(opciones.origen, "COPIA_ORIGEN")
        url_destino = _url(opciones.destino, "COPIA_DESTINO")
        if make_url(url_origen) == make_url(url_destino):
            raise ErrorCopia("El origen y el destino son la misma base.")
        print(f"Origen: {_sin_credenciales(url_origen)}")
        print(f"Destino: {_sin_credenciales(url_destino)}")
        origen, destino = crear_motor(url_origen), crear_motor(url_destino)
        try:
            conteos = copiar(origen, destino)
        finally:
            origen.dispose()
            destino.dispose()
    except ErrorCopia as error:
        print(f"No se copió nada: {error}", file=sys.stderr)
        return 1
    print(f"Copia verificada: {sum(conteos.values())} filas en {len(conteos)} tablas.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
