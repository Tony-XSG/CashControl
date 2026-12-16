"""Migración 0002 (Cambio 1): esquema, migración de datos de Additional Reference y reversión.

P35 con datos sintéticos: los 17 valores con la forma de la guía se normalizan, quedan
históricos y cerrados, y los estados Applied/Unapplied/Unallocated no cambian. La versión con
tests/fixtures/guia_anonima.xlsx está en test_guia_anonima.py.
"""

from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, inspect, text

from app.db import crear_motor, metadata
from tests.conftest import EN_POSTGRES, URL_POSTGRES
from tests.integration.test_migraciones import _config
from tests.unit.test_referencias import VALORES_GUIA_SINTETICOS

AHORA = "2026-12-01 12:00:00"
ESTADOS_SQL = """
    SELECT
      SUM(CASE WHEN referencia_adicional_id IS NOT NULL OR sin_comprobante THEN 1 ELSE 0 END),
      SUM(CASE WHEN NOT (referencia_adicional_id IS NOT NULL OR sin_comprobante)
               AND lob_id IS NOT NULL THEN 1 ELSE 0 END),
      SUM(CASE WHEN referencia_adicional_id IS NULL AND NOT sin_comprobante
               AND lob_id IS NULL THEN 1 ELSE 0 END)
    FROM asignaciones
"""


def _url(tmp_path: Path) -> str:
    if not EN_POSTGRES:
        return f"sqlite:///{(tmp_path / 'cierres.db').as_posix()}"
    previo = crear_motor(URL_POSTGRES)
    metadata.drop_all(previo)
    with previo.begin() as conexion:
        conexion.execute(text("DROP TABLE IF EXISTS alembic_version"))
    previo.dispose()
    return URL_POSTGRES


def _catalogo(conexion, tabla: str, valores: list[str]) -> dict[str, int]:  # type: ignore[no-untyped-def]
    ids = {}
    for orden, valor in enumerate(valores):
        conexion.execute(
            text(
                f"INSERT INTO {tabla} (valor, activo, orden, actualizado_en, creado_en) "
                "VALUES (:v, :a, :o, :t, :t)"
            ),
            {"v": valor, "a": True, "o": orden, "t": AHORA},
        )
        ids[valor] = conexion.execute(
            text(f"SELECT id FROM {tabla} WHERE valor = :v"), {"v": valor}
        ).scalar_one()
    return ids


def _sembrar_0001(motor: Engine) -> dict[str, int]:
    """Datos con el esquema 0001: LoB, 17 referencias más dos duplicadas y asignaciones."""
    refs_extra = ["cpe b86 09-26 ", "CPE  B86 09-26"]  # Se unen con «CPE B86 09-26».
    with motor.begin() as c:
        lobs = _catalogo(c, "cat_lob", ["CPE", "NR", "ART PAR", "LCF", "Otra Linea"])
        refs = _catalogo(c, "cat_referencia_adicional", VALORES_GUIA_SINTETICOS + refs_extra)
        c.execute(
            text("UPDATE cat_referencia_adicional SET periodo = '2026-06' WHERE valor = :v"),
            {"v": "BDX06-26 EVE CASH CALL"},
        )
        combinaciones = [
            ("CPE", "CPE B86 09-26", False),
            ("CPE", "cpe b86 09-26 ", False),
            ("CPE", "CPE  B86 09-26", False),
            ("CPE", "CPE B88 11-26 EXT", False),
            ("NR", "ENR B12 09-26", False),
            ("NR", "ENR B13 10-26", False),
            ("ART PAR", "PAR B5 10-26 EXT - 1", False),
            ("LCF", "BDX06-26 EVE CASH CALL", False),
            ("LCF", None, True),
            ("LCF", None, False),
            (None, None, False),
        ]
        for n, (lob, ref, sin_comprobante) in enumerate(combinaciones, 1):
            c.execute(
                text(
                    "INSERT INTO movimientos (id, hash_clave, post_date, monto_original_centavos,"
                    " moneda, por_confirmar, monto_confirmado, requiere_revision, eliminado,"
                    " creado_en) VALUES (:id, :h, :d, 100, 'USD', :f, :f, :f, :f, :t)"
                ),
                {"id": n, "h": f"h{n}", "d": "2026-09-01", "f": False, "t": AHORA},
            )
            c.execute(
                text(
                    "INSERT INTO asignaciones (movimiento_id, orden, lob_id,"
                    " referencia_adicional_id, sin_comprobante, monto_centavos, creado_en)"
                    " VALUES (:m, 1, :l, :r, :s, 100, :t)"
                ),
                {
                    "m": n,
                    "l": lobs.get(lob) if lob else None,
                    "r": refs.get(ref) if ref else None,
                    "s": sin_comprobante,
                    "t": AHORA,
                },
            )
    return refs


def test_p35_migracion_de_datos_y_reversion(tmp_path: Path) -> None:
    url = _url(tmp_path)
    config = _config(url)
    motor = crear_motor(url)
    command.upgrade(config, "0001")
    refs_0001 = _sembrar_0001(motor)
    with motor.connect() as c:
        estados_antes = tuple(c.execute(text(ESTADOS_SQL)).one())

    command.upgrade(config, "head")
    with motor.connect() as c:
        assert compare_metadata(MigrationContext.configure(c), metadata) == []
        assert tuple(c.execute(text(ESTADOS_SQL)).one()) == estados_antes == (9, 1, 1)
        filas = c.execute(
            text(
                "SELECT id, valor, lob_codigo, numero_b, periodo, es_extraordinario,"
                " sufijo_extraordinario, estado, origen FROM cat_referencia_adicional"
            )
        ).all()
        por_valor = {f.valor: f for f in filas}
        # 19 valores originales: los dos duplicados se unen y quedan los 17.
        assert len(filas) == 17
        assert {f.estado for f in filas} == {"cerrado"}
        assert {f.origen for f in filas} == {"historico"}
        completas = [f for f in filas if f.numero_b is not None and f.periodo]
        sin_mes = [f for f in filas if f.numero_b is not None and not f.periodo]
        libres = [f for f in filas if f.numero_b is None]
        assert (len(completas), len(sin_mes), len(libres)) == (13, 3, 1)
        libre = por_valor["BDX06-26 EVE CASH CALL"]
        assert libre.lob_codigo is None and libre.periodo == "2026-06"
        cpe = por_valor["CPE B87 10-26"]  # Venía como «cpe  b87 10-26».
        assert (cpe.lob_codigo, cpe.numero_b, cpe.periodo) == ("CPE", 87, "2026-10")
        ext1 = por_valor["PAR B5 10-26 EXT - 1"]
        assert ext1.es_extraordinario and ext1.sufijo_extraordinario == "EXT - 1"
        assert por_valor["PAR B2 EXT"].es_extraordinario
        assert not por_valor["CPE B86 09-26"].es_extraordinario
        # Las tres asignaciones de la referencia duplicada apuntan al valor conservado.
        conservado = refs_0001["CPE B86 09-26"]
        assert por_valor["CPE B86 09-26"].id == conservado
        apuntan = c.execute(
            text("SELECT COUNT(*) FROM asignaciones WHERE referencia_adicional_id = :r"),
            {"r": conservado},
        ).scalar_one()
        assert apuntan == 3
        codigos = dict(c.execute(text("SELECT valor, codigo_cierre FROM cat_lob")).all())
        assert codigos == {
            "CPE": "CPE",
            "NR": "ENR",
            "ART PAR": "PAR",
            "LCF": "LCF",
            "Otra Linea": "OTRA LINEA",
        }
        nuevas = c.execute(
            text("SELECT COUNT(*) FROM asignaciones WHERE lob_asignado_en IS NOT NULL")
        ).scalar_one()
        assert nuevas == 0

    command.downgrade(config, "0001")
    columnas = {c["name"] for c in inspect(motor).get_columns("cat_referencia_adicional")}
    assert "estado" not in columnas and "numero_b" not in columnas
    assert "codigo_cierre" not in {c["name"] for c in inspect(motor).get_columns("cat_lob")}
    with motor.connect() as c:
        assert tuple(c.execute(text(ESTADOS_SQL)).one()) == estados_antes

    command.upgrade(config, "head")
    with motor.connect() as c:
        assert compare_metadata(MigrationContext.configure(c), metadata) == []
        total = c.execute(text("SELECT COUNT(*) FROM cat_referencia_adicional")).scalar_one()
        assert total == 17
    command.downgrade(config, "base")
    if EN_POSTGRES:
        with motor.begin() as c:
            c.execute(text("DROP TABLE alembic_version"))
    motor.dispose()


def test_checks_de_estado_y_periodo_en_la_base(tmp_path: Path) -> None:
    url = _url(tmp_path)
    config = _config(url)
    motor = crear_motor(url)
    command.upgrade(config, "head")
    try:
        with pytest.raises(Exception, match="(?i)check|constraint"), motor.begin() as c:
            c.execute(
                text(
                    "INSERT INTO cat_referencia_adicional (valor, activo, orden, actualizado_en,"
                    " creado_en, es_extraordinario, estado, origen, periodo)"
                    " VALUES ('X B1 01-26', :a, 0, :t, :t, :f, :e, 'cierre', '2026-01')"
                ),
                {"a": True, "t": AHORA, "f": False, "e": "otro"},
            )
        with pytest.raises(Exception, match="(?i)check|constraint"), motor.begin() as c:
            c.execute(
                text(
                    "INSERT INTO cat_referencia_adicional (valor, activo, orden, actualizado_en,"
                    " creado_en, es_extraordinario, estado, origen)"
                    " VALUES ('X B2 01-26', :a, 0, :t, :t, :f, 'abierto', 'cierre')"
                ),
                {"a": True, "t": AHORA, "f": False},
            )
    finally:
        command.downgrade(config, "base")
        if EN_POSTGRES:
            with motor.begin() as c:
                c.execute(text("DROP TABLE alembic_version"))
        motor.dispose()
