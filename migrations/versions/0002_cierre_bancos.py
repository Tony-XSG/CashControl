"""Cierre de bancos: Additional Reference estructurada, código de cierre y trazas de asignación.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-15

Cambio 1, sección 4. Además del esquema, migra los datos:
- Cada valor de cat_referencia_adicional se normaliza (recortado, mayúsculas, espacios
  colapsados) y se interpreta con la expresión regular de la sección 4. Todos quedan con
  origen historico y estado cerrado.
- Si dos valores quedan iguales al normalizar, se unen: las asignaciones pasan al de menor id
  y el otro se borra (ver docs/DECISIONES.md).
- cat_lob.codigo_cierre se siembra con el prefijo histórico más frecuente de cada LoB o, si no
  hay, con la LoB en mayúsculas.
Toda la escritura es por lista de id (sin UPDATE con subconsulta sobre la misma tabla).
El downgrade quita las columnas; la normalización y las uniones de valores no se deshacen.
"""
import logging
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.config import obtener_configuracion
from app.services import referencias


# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

registro = logging.getLogger("alembic.runtime.migration")
LOTE = 500

refadic = sa.table(
    "cat_referencia_adicional",
    sa.column("id", sa.Integer),
    sa.column("valor", sa.String),
    sa.column("periodo", sa.String),
    sa.column("lob_codigo", sa.String),
    sa.column("numero_b", sa.Integer),
    sa.column("es_extraordinario", sa.Boolean),
    sa.column("sufijo_extraordinario", sa.String),
    sa.column("estado", sa.String),
    sa.column("origen", sa.String),
)
lob = sa.table("cat_lob", sa.column("id", sa.Integer), sa.column("valor", sa.String),
               sa.column("codigo_cierre", sa.String))
asig = sa.table("asignaciones", sa.column("id", sa.Integer), sa.column("lob_id", sa.Integer),
                sa.column("referencia_adicional_id", sa.Integer))


def _en_lotes(ids: list[int]) -> list[list[int]]:
    return [ids[i:i + LOTE] for i in range(0, len(ids), LOTE)]


def _migrar_referencias(conexion: sa.Connection, sufijo_base: str) -> None:
    """Normaliza, une duplicados e interpreta cada valor existente."""
    grupos: dict[str, list[int]] = {}
    for fila in conexion.execute(sa.select(refadic.c.id, refadic.c.valor).order_by(refadic.c.id)):
        grupos.setdefault(referencias.normalizar(fila.valor), []).append(fila.id)
    for normalizado, ids in grupos.items():
        conservar, sobrantes = ids[0], ids[1:]
        if sobrantes:
            registro.info("Additional Reference unidas en «%s»: %d valores", normalizado, len(ids))
            for lote in _en_lotes(sobrantes):
                conexion.execute(
                    sa.update(asig)
                    .where(asig.c.referencia_adicional_id.in_(lote))
                    .values(referencia_adicional_id=conservar)
                )
                conexion.execute(sa.delete(refadic).where(refadic.c.id.in_(lote)))
    for normalizado, ids in grupos.items():
        leida = referencias.interpretar(normalizado, sufijo_base)
        valores: dict[str, object] = {
            "valor": normalizado,
            "origen": "historico",
            "estado": "cerrado",
            "es_extraordinario": False,
        }
        if leida is not None:
            valores.update(
                lob_codigo=leida.lob_codigo[:30],
                numero_b=leida.numero_b,
                es_extraordinario=leida.es_extraordinario,
                sufijo_extraordinario=leida.sufijo,
            )
            if leida.periodo:
                valores["periodo"] = leida.periodo
        conexion.execute(sa.update(refadic).where(refadic.c.id == ids[0]).values(**valores))


def _sembrar_codigos(conexion: sa.Connection, sufijo_base: str) -> None:
    """codigo_cierre de cada LoB según sus referencias históricas (decisión C9)."""
    lobs = {f.id: f.valor for f in conexion.execute(sa.select(lob.c.id, lob.c.valor))}
    pares = [
        (f.lob_valor, f.ref_valor)
        for f in conexion.execute(
            sa.select(lob.c.valor.label("lob_valor"), refadic.c.valor.label("ref_valor"))
            .select_from(asig)
            .join(lob, lob.c.id == asig.c.lob_id)
            .join(refadic, refadic.c.id == asig.c.referencia_adicional_id)
        )
    ]
    codigos = referencias.deducir_codigos(lobs.values(), pares, sufijo_base)
    for lob_id, valor in lobs.items():
        conexion.execute(
            sa.update(lob).where(lob.c.id == lob_id).values(codigo_cierre=codigos[valor])
        )


def upgrade() -> None:
    """Agrega columnas e índices, migra los datos y después crea las restricciones."""
    with op.batch_alter_table('asignaciones', schema=None) as batch_op:
        batch_op.add_column(sa.Column('lob_asignado_en', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('lob_asignado_por_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('ref_asignada_en', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('ref_asignada_por_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_asignaciones_lob_asi_32fcaf'), ['lob_asignado_por_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_asignaciones_lob_id__581ebb'), ['lob_id', 'referencia_adicional_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_asignaciones_ref_asi_47d4ed'), ['ref_asignada_por_id'], unique=False)
        batch_op.create_foreign_key(batch_op.f('fk_asignaciones_ref_asi_d3ec85'), 'usuarios', ['ref_asignada_por_id'], ['id'])
        batch_op.create_foreign_key(batch_op.f('fk_asignaciones_lob_asi_8fc34f'), 'usuarios', ['lob_asignado_por_id'], ['id'])

    with op.batch_alter_table('cat_lob', schema=None) as batch_op:
        batch_op.add_column(sa.Column('codigo_cierre', sa.String(length=30), nullable=True))

    with op.batch_alter_table('cat_referencia_adicional', schema=None) as batch_op:
        batch_op.add_column(sa.Column('lob_codigo', sa.String(length=30), nullable=True))
        batch_op.add_column(sa.Column('numero_b', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('es_extraordinario', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column('sufijo_extraordinario', sa.String(length=60), nullable=True))
        batch_op.add_column(sa.Column('estado', sa.String(length=10), nullable=False, server_default='abierto'))
        batch_op.add_column(sa.Column('origen', sa.String(length=10), nullable=False, server_default='cierre'))
        batch_op.add_column(sa.Column('nota', sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column('creado_por_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('cerrado_en', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('cerrado_por_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_cat_referencia_adici_4c2cb3'), ['periodo', 'lob_codigo'], unique=False)
        batch_op.create_index(batch_op.f('ix_cat_referencia_adici_b680f0'), ['creado_por_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_cat_referencia_adici_d78719'), ['cerrado_por_id'], unique=False)
        batch_op.create_foreign_key(batch_op.f('fk_cat_referencia_adici_eace5c'), 'usuarios', ['cerrado_por_id'], ['id'])
        batch_op.create_foreign_key(batch_op.f('fk_cat_referencia_adici_444e37'), 'usuarios', ['creado_por_id'], ['id'])

    conexion = op.get_bind()
    sufijo_base = obtener_configuracion().SUFIJO_EXTRAORDINARIO
    _migrar_referencias(conexion, sufijo_base)
    _sembrar_codigos(conexion, sufijo_base)

    with op.batch_alter_table('cat_referencia_adicional', schema=None) as batch_op:
        batch_op.create_check_constraint(op.f('ck_refadic_estado'), "estado IN ('abierto', 'cerrado')")
        batch_op.create_check_constraint(op.f('ck_refadic_origen'), "origen IN ('cierre', 'historico')")
        batch_op.create_check_constraint(op.f('ck_refadic_periodo'), "origen = 'historico' OR periodo IS NOT NULL")


def downgrade() -> None:
    """Quita restricciones, índices y columnas en orden inverso."""
    with op.batch_alter_table('cat_referencia_adicional', schema=None) as batch_op:
        batch_op.drop_constraint(op.f('ck_refadic_periodo'), type_='check')
        batch_op.drop_constraint(op.f('ck_refadic_origen'), type_='check')
        batch_op.drop_constraint(op.f('ck_refadic_estado'), type_='check')
        batch_op.drop_constraint(batch_op.f('fk_cat_referencia_adici_444e37'), type_='foreignkey')
        batch_op.drop_constraint(batch_op.f('fk_cat_referencia_adici_eace5c'), type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_cat_referencia_adici_d78719'))
        batch_op.drop_index(batch_op.f('ix_cat_referencia_adici_b680f0'))
        batch_op.drop_index(batch_op.f('ix_cat_referencia_adici_4c2cb3'))
        batch_op.drop_column('cerrado_por_id')
        batch_op.drop_column('cerrado_en')
        batch_op.drop_column('creado_por_id')
        batch_op.drop_column('nota')
        batch_op.drop_column('origen')
        batch_op.drop_column('estado')
        batch_op.drop_column('sufijo_extraordinario')
        batch_op.drop_column('es_extraordinario')
        batch_op.drop_column('numero_b')
        batch_op.drop_column('lob_codigo')

    with op.batch_alter_table('cat_lob', schema=None) as batch_op:
        batch_op.drop_column('codigo_cierre')

    with op.batch_alter_table('asignaciones', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('fk_asignaciones_lob_asi_8fc34f'), type_='foreignkey')
        batch_op.drop_constraint(batch_op.f('fk_asignaciones_ref_asi_d3ec85'), type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_asignaciones_ref_asi_47d4ed'))
        batch_op.drop_index(batch_op.f('ix_asignaciones_lob_id__581ebb'))
        batch_op.drop_index(batch_op.f('ix_asignaciones_lob_asi_32fcaf'))
        batch_op.drop_column('ref_asignada_por_id')
        batch_op.drop_column('ref_asignada_en')
        batch_op.drop_column('lob_asignado_por_id')
        batch_op.drop_column('lob_asignado_en')
