"""Solicitudes de Prima: el analista pide el cambio y el administrador lo aprueba.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-20

Solo crea la tabla solicitudes_prima; no toca datos existentes. El downgrade la borra
(se pierden las solicitudes, no los valores de Prima de las asignaciones).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0003'
down_revision: Union[str, Sequence[str], None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Crea la tabla y sus índices."""
    op.create_table('solicitudes_prima',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('asignacion_id', sa.Integer(), nullable=True),
    sa.Column('movimiento_id', sa.Integer(), nullable=False),
    sa.Column('valor_anterior', sa.String(length=10), nullable=True),
    sa.Column('valor_nuevo', sa.String(length=10), nullable=True),
    sa.Column('estado', sa.String(length=10), nullable=False),
    sa.Column('solicitado_por_id', sa.Integer(), nullable=False),
    sa.Column('resuelto_por_id', sa.Integer(), nullable=True),
    sa.Column('resuelto_en', sa.DateTime(), nullable=True),
    sa.Column('nota_resolucion', sa.String(length=300), nullable=True),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.CheckConstraint("estado IN ('pendiente', 'aprobada', 'rechazada', 'cancelada')", name=op.f('ck_solicitudes_prima_estado')),
    sa.ForeignKeyConstraint(['asignacion_id'], ['asignaciones.id'], name=op.f('fk_solicitudes_prima_as_aed448'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['movimiento_id'], ['movimientos.id'], name=op.f('fk_solicitudes_prima_mo_8d9850')),
    sa.ForeignKeyConstraint(['resuelto_por_id'], ['usuarios.id'], name=op.f('fk_solicitudes_prima_re_5bcf7d')),
    sa.ForeignKeyConstraint(['solicitado_por_id'], ['usuarios.id'], name=op.f('fk_solicitudes_prima_so_99d68c')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_solicitudes_prima'))
    )
    with op.batch_alter_table('solicitudes_prima', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_solicitudes_prima_as_29953d'), ['asignacion_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_solicitudes_prima_es_d8633f'), ['estado', 'asignacion_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_solicitudes_prima_mo_ee34c9'), ['movimiento_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_solicitudes_prima_re_21d71d'), ['resuelto_por_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_solicitudes_prima_so_4ae700'), ['solicitado_por_id'], unique=False)



def downgrade() -> None:
    """Borra la tabla."""
    with op.batch_alter_table('solicitudes_prima', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_solicitudes_prima_so_4ae700'))
        batch_op.drop_index(batch_op.f('ix_solicitudes_prima_re_21d71d'))
        batch_op.drop_index(batch_op.f('ix_solicitudes_prima_mo_ee34c9'))
        batch_op.drop_index(batch_op.f('ix_solicitudes_prima_es_d8633f'))
        batch_op.drop_index(batch_op.f('ix_solicitudes_prima_as_29953d'))

    op.drop_table('solicitudes_prima')
