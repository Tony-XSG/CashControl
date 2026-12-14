"""Esquema inicial: todas las tablas de B6.

Revision ID: 0001
Revises: 
Create Date: 2026-12-14 23:36:01.153509

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0001'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Crea todas las tablas."""
    # Generado con alembic --autogenerate y revisado.
    op.create_table('cat_dependency',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('valor', sa.String(length=150), nullable=False),
    sa.Column('descripcion', sa.String(length=500), nullable=True),
    sa.Column('activo', sa.Boolean(), nullable=False),
    sa.Column('orden', sa.Integer(), nullable=False),
    sa.Column('actualizado_en', sa.DateTime(), nullable=False),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_cat_dependency')),
    sa.UniqueConstraint('valor', name=op.f('uq_cat_dependency_valor'))
    )
    op.create_table('cat_lob',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('valor', sa.String(length=150), nullable=False),
    sa.Column('descripcion', sa.String(length=500), nullable=True),
    sa.Column('activo', sa.Boolean(), nullable=False),
    sa.Column('orden', sa.Integer(), nullable=False),
    sa.Column('actualizado_en', sa.DateTime(), nullable=False),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_cat_lob')),
    sa.UniqueConstraint('valor', name=op.f('uq_cat_lob_valor'))
    )
    op.create_table('cat_next_action',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('valor', sa.String(length=150), nullable=False),
    sa.Column('descripcion', sa.String(length=500), nullable=True),
    sa.Column('activo', sa.Boolean(), nullable=False),
    sa.Column('orden', sa.Integer(), nullable=False),
    sa.Column('actualizado_en', sa.DateTime(), nullable=False),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_cat_next_action')),
    sa.UniqueConstraint('valor', name=op.f('uq_cat_next_action_valor'))
    )
    op.create_table('cat_owner',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('valor', sa.String(length=150), nullable=False),
    sa.Column('descripcion', sa.String(length=500), nullable=True),
    sa.Column('activo', sa.Boolean(), nullable=False),
    sa.Column('orden', sa.Integer(), nullable=False),
    sa.Column('actualizado_en', sa.DateTime(), nullable=False),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_cat_owner')),
    sa.UniqueConstraint('valor', name=op.f('uq_cat_owner_valor'))
    )
    op.create_table('cat_referencia_adicional',
    sa.Column('periodo', sa.String(length=7), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('valor', sa.String(length=150), nullable=False),
    sa.Column('descripcion', sa.String(length=500), nullable=True),
    sa.Column('activo', sa.Boolean(), nullable=False),
    sa.Column('orden', sa.Integer(), nullable=False),
    sa.Column('actualizado_en', sa.DateTime(), nullable=False),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_cat_referencia_adicional')),
    sa.UniqueConstraint('valor', name=op.f('uq_cat_referencia_adici_16545e'))
    )
    op.create_table('cat_status',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('valor', sa.String(length=150), nullable=False),
    sa.Column('descripcion', sa.String(length=500), nullable=True),
    sa.Column('activo', sa.Boolean(), nullable=False),
    sa.Column('orden', sa.Integer(), nullable=False),
    sa.Column('actualizado_en', sa.DateTime(), nullable=False),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_cat_status')),
    sa.UniqueConstraint('valor', name=op.f('uq_cat_status_valor'))
    )
    op.create_table('cat_stopper',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('valor', sa.String(length=150), nullable=False),
    sa.Column('descripcion', sa.String(length=500), nullable=True),
    sa.Column('activo', sa.Boolean(), nullable=False),
    sa.Column('orden', sa.Integer(), nullable=False),
    sa.Column('actualizado_en', sa.DateTime(), nullable=False),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_cat_stopper')),
    sa.UniqueConstraint('valor', name=op.f('uq_cat_stopper_valor'))
    )
    op.create_table('permisos',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('codigo', sa.String(length=60), nullable=False),
    sa.Column('descripcion', sa.String(length=200), nullable=False),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_permisos')),
    sa.UniqueConstraint('codigo', name=op.f('uq_permisos_codigo'))
    )
    op.create_table('roles',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('codigo', sa.String(length=30), nullable=False),
    sa.Column('nombre', sa.String(length=60), nullable=False),
    sa.Column('descripcion', sa.String(length=300), nullable=True),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_roles')),
    sa.UniqueConstraint('codigo', name=op.f('uq_roles_codigo'))
    )
    op.create_table('rol_permisos',
    sa.Column('rol_id', sa.Integer(), nullable=False),
    sa.Column('permiso_id', sa.Integer(), nullable=False),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['permiso_id'], ['permisos.id'], name=op.f('fk_rol_permisos_permiso_cc91a1')),
    sa.ForeignKeyConstraint(['rol_id'], ['roles.id'], name=op.f('fk_rol_permisos_rol_id_roles')),
    sa.PrimaryKeyConstraint('rol_id', 'permiso_id', name=op.f('pk_rol_permisos'))
    )
    with op.batch_alter_table('rol_permisos', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_rol_permisos_permiso_id'), ['permiso_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_rol_permisos_rol_id'), ['rol_id'], unique=False)

    op.create_table('usuarios',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('username', sa.String(length=50), nullable=False),
    sa.Column('nombre_completo', sa.String(length=120), nullable=False),
    sa.Column('email', sa.String(length=254), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('rol_id', sa.Integer(), nullable=False),
    sa.Column('activo', sa.Boolean(), nullable=False),
    sa.Column('debe_cambiar_password', sa.Boolean(), nullable=False),
    sa.Column('intentos_fallidos', sa.Integer(), nullable=False),
    sa.Column('bloqueado_hasta', sa.DateTime(), nullable=True),
    sa.Column('ultimo_login_en', sa.DateTime(), nullable=True),
    sa.Column('password_cambiado_en', sa.DateTime(), nullable=True),
    sa.Column('creado_por_id', sa.Integer(), nullable=True),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['creado_por_id'], ['usuarios.id'], name=op.f('fk_usuarios_creado_por__c4da0d')),
    sa.ForeignKeyConstraint(['rol_id'], ['roles.id'], name=op.f('fk_usuarios_rol_id_roles')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_usuarios')),
    sa.UniqueConstraint('email', name=op.f('uq_usuarios_email')),
    sa.UniqueConstraint('username', name=op.f('uq_usuarios_username'))
    )
    with op.batch_alter_table('usuarios', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_usuarios_creado_por_id'), ['creado_por_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_usuarios_rol_id'), ['rol_id'], unique=False)

    op.create_table('auditoria',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('ocurrido_en', sa.DateTime(), nullable=False),
    sa.Column('usuario_id', sa.Integer(), nullable=True),
    sa.Column('username', sa.String(length=50), nullable=True),
    sa.Column('accion', sa.String(length=40), nullable=False),
    sa.Column('entidad', sa.String(length=30), nullable=True),
    sa.Column('entidad_id', sa.Integer(), nullable=True),
    sa.Column('movimiento_id', sa.Integer(), nullable=True),
    sa.Column('antes', sa.Text(), nullable=True),
    sa.Column('despues', sa.Text(), nullable=True),
    sa.Column('detalle', sa.String(length=500), nullable=True),
    sa.Column('ip', sa.String(length=45), nullable=True),
    sa.Column('user_agent', sa.String(length=255), nullable=True),
    sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], name=op.f('fk_auditoria_usuario_id_acff30')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_auditoria'))
    )
    with op.batch_alter_table('auditoria', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_auditoria_accion'), ['accion'], unique=False)
        batch_op.create_index(batch_op.f('ix_auditoria_movimiento_id'), ['movimiento_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_auditoria_ocurrido_en'), ['ocurrido_en'], unique=False)
        batch_op.create_index(batch_op.f('ix_auditoria_usuario_id'), ['usuario_id'], unique=False)

    op.create_table('bloqueos',
    sa.Column('nombre', sa.String(length=50), nullable=False),
    sa.Column('usuario_id', sa.Integer(), nullable=False),
    sa.Column('expira_en', sa.DateTime(), nullable=False),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], name=op.f('fk_bloqueos_usuario_id__ace12d')),
    sa.PrimaryKeyConstraint('nombre', name=op.f('pk_bloqueos'))
    )
    with op.batch_alter_table('bloqueos', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_bloqueos_usuario_id'), ['usuario_id'], unique=False)

    op.create_table('cargas',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('tipo', sa.String(length=20), nullable=False),
    sa.Column('modo', sa.String(length=20), nullable=True),
    sa.Column('estado', sa.String(length=20), nullable=False),
    sa.Column('nombre_archivo', sa.String(length=255), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('usuario_id', sa.Integer(), nullable=False),
    sa.Column('confirmada_en', sa.DateTime(), nullable=True),
    sa.Column('filas_leidas', sa.Integer(), nullable=False),
    sa.Column('filas_rechazadas', sa.Integer(), nullable=False),
    sa.Column('movs_nuevos', sa.Integer(), nullable=False),
    sa.Column('movs_omitidos_exactos', sa.Integer(), nullable=False),
    sa.Column('movs_omitidos_flexibles', sa.Integer(), nullable=False),
    sa.Column('movs_omitidos_eliminados', sa.Integer(), nullable=False),
    sa.Column('asignaciones_creadas', sa.Integer(), nullable=False),
    sa.Column('avisos', sa.Integer(), nullable=False),
    sa.Column('ruta_temporal', sa.String(length=500), nullable=True),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.CheckConstraint("estado IN ('previa', 'confirmada', 'cancelada', 'fallida', 'expirada')", name=op.f('ck_cargas_estado')),
    sa.CheckConstraint("modo IS NULL OR modo IN ('agregar', 'reemplazar')", name=op.f('ck_cargas_modo')),
    sa.CheckConstraint("tipo IN ('diaria', 'historica')", name=op.f('ck_cargas_tipo')),
    sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], name=op.f('fk_cargas_usuario_id_usuarios')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_cargas'))
    )
    with op.batch_alter_table('cargas', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_cargas_usuario_id'), ['usuario_id'], unique=False)

    op.create_table('sesiones',
    sa.Column('id', sa.String(length=64), nullable=False),
    sa.Column('usuario_id', sa.Integer(), nullable=False),
    sa.Column('creada_en', sa.DateTime(), nullable=False),
    sa.Column('ultimo_uso_en', sa.DateTime(), nullable=False),
    sa.Column('expira_en', sa.DateTime(), nullable=False),
    sa.Column('csrf_token', sa.String(length=64), nullable=False),
    sa.Column('ip', sa.String(length=45), nullable=True),
    sa.Column('user_agent', sa.String(length=255), nullable=True),
    sa.Column('revocada', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], name=op.f('fk_sesiones_usuario_id__c2d8f7')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sesiones'))
    )
    with op.batch_alter_table('sesiones', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_sesiones_usuario_id'), ['usuario_id'], unique=False)

    op.create_table('carga_rechazos',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('carga_id', sa.Integer(), nullable=False),
    sa.Column('fila_archivo', sa.Integer(), nullable=True),
    sa.Column('campo', sa.String(length=60), nullable=True),
    sa.Column('motivo', sa.String(length=300), nullable=False),
    sa.Column('gravedad', sa.String(length=10), nullable=False),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.CheckConstraint("gravedad IN ('error', 'aviso')", name=op.f('ck_carga_rechazos_gravedad')),
    sa.ForeignKeyConstraint(['carga_id'], ['cargas.id'], name=op.f('fk_carga_rechazos_carga_2a8ba7')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_carga_rechazos'))
    )
    with op.batch_alter_table('carga_rechazos', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_carga_rechazos_carga_id'), ['carga_id'], unique=False)

    op.create_table('movimientos',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('carga_id', sa.Integer(), nullable=True),
    sa.Column('legacy_id', sa.Integer(), nullable=True),
    sa.Column('hash_clave', sa.String(length=80), nullable=False),
    sa.Column('account', sa.Integer(), nullable=True),
    sa.Column('trc_number', sa.String(length=50), nullable=True),
    sa.Column('account_number', sa.String(length=40), nullable=True),
    sa.Column('account_type', sa.String(length=60), nullable=True),
    sa.Column('account_name', sa.String(length=200), nullable=True),
    sa.Column('post_date', sa.Date(), nullable=False),
    sa.Column('reference', sa.String(length=500), nullable=True),
    sa.Column('descripcion_banco', sa.Text(), nullable=True),
    sa.Column('tipo_banco', sa.String(length=500), nullable=True),
    sa.Column('texto_banco', sa.Text(), nullable=True),
    sa.Column('monto_original_centavos', sa.BigInteger(), nullable=False),
    sa.Column('moneda', sa.String(length=3), nullable=False),
    sa.Column('por_confirmar', sa.Boolean(), nullable=False),
    sa.Column('monto_confirmado', sa.Boolean(), nullable=False),
    sa.Column('correo_confirmacion_asunto', sa.String(length=500), nullable=True),
    sa.Column('confirmado_por_id', sa.Integer(), nullable=True),
    sa.Column('confirmado_en', sa.DateTime(), nullable=True),
    sa.Column('requiere_revision', sa.Boolean(), nullable=False),
    sa.Column('nota_revision', sa.String(length=500), nullable=True),
    sa.Column('eliminado', sa.Boolean(), nullable=False),
    sa.Column('eliminado_en', sa.DateTime(), nullable=True),
    sa.Column('eliminado_por_id', sa.Integer(), nullable=True),
    sa.Column('motivo_eliminacion', sa.String(length=300), nullable=True),
    sa.Column('actualizado_en', sa.DateTime(), nullable=True),
    sa.Column('actualizado_por_id', sa.Integer(), nullable=True),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['actualizado_por_id'], ['usuarios.id'], name=op.f('fk_movimientos_actualiz_e70bf1')),
    sa.ForeignKeyConstraint(['carga_id'], ['cargas.id'], name=op.f('fk_movimientos_carga_id_cargas')),
    sa.ForeignKeyConstraint(['confirmado_por_id'], ['usuarios.id'], name=op.f('fk_movimientos_confirma_43137a')),
    sa.ForeignKeyConstraint(['eliminado_por_id'], ['usuarios.id'], name=op.f('fk_movimientos_eliminad_de6673')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_movimientos')),
    sa.UniqueConstraint('hash_clave', name=op.f('uq_movimientos_hash_clave'))
    )
    with op.batch_alter_table('movimientos', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_movimientos_account__d58eb1'), ['account_number', 'post_date'], unique=False)
        batch_op.create_index(batch_op.f('ix_movimientos_actualiz_faea7b'), ['actualizado_por_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_movimientos_carga_id'), ['carga_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_movimientos_confirma_64d37c'), ['confirmado_por_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_movimientos_eliminad_4bf305'), ['eliminado_por_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_movimientos_eliminado'), ['eliminado'], unique=False)
        batch_op.create_index(batch_op.f('ix_movimientos_legacy_id'), ['legacy_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_movimientos_monto_or_71d0d4'), ['monto_original_centavos', 'post_date'], unique=False)
        batch_op.create_index(batch_op.f('ix_movimientos_post_date'), ['post_date'], unique=False)

    op.create_table('asignaciones',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('movimiento_id', sa.Integer(), nullable=False),
    sa.Column('orden', sa.Integer(), nullable=False),
    sa.Column('lob_id', sa.Integer(), nullable=True),
    sa.Column('es_prima', sa.String(length=10), nullable=True),
    sa.Column('referencia_adicional_id', sa.Integer(), nullable=True),
    sa.Column('sin_comprobante', sa.Boolean(), nullable=False),
    sa.Column('policy_number', sa.String(length=100), nullable=True),
    sa.Column('insured', sa.String(length=300), nullable=True),
    sa.Column('monto_centavos', sa.BigInteger(), nullable=False),
    sa.Column('actualizado_en', sa.DateTime(), nullable=True),
    sa.Column('actualizado_por_id', sa.Integer(), nullable=True),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.CheckConstraint("es_prima IS NULL OR es_prima IN ('Prima', 'No Prima')", name=op.f('ck_asignaciones_es_prima')),
    sa.ForeignKeyConstraint(['actualizado_por_id'], ['usuarios.id'], name=op.f('fk_asignaciones_actuali_c4515e')),
    sa.ForeignKeyConstraint(['lob_id'], ['cat_lob.id'], name=op.f('fk_asignaciones_lob_id_cat_lob')),
    sa.ForeignKeyConstraint(['movimiento_id'], ['movimientos.id'], name=op.f('fk_asignaciones_movimie_9fd4a8')),
    sa.ForeignKeyConstraint(['referencia_adicional_id'], ['cat_referencia_adicional.id'], name=op.f('fk_asignaciones_referen_f40f80')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_asignaciones')),
    sa.UniqueConstraint('movimiento_id', 'orden', name=op.f('uq_asignaciones_movimie_c9d144'))
    )
    with op.batch_alter_table('asignaciones', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_asignaciones_actuali_41d17c'), ['actualizado_por_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_asignaciones_lob_id'), ['lob_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_asignaciones_movimiento_id'), ['movimiento_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_asignaciones_referen_68bae5'), ['referencia_adicional_id'], unique=False)

    op.create_table('comentarios',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('asignacion_id', sa.Integer(), nullable=False),
    sa.Column('status_id', sa.Integer(), nullable=False),
    sa.Column('stopper_id', sa.Integer(), nullable=True),
    sa.Column('dependency_id', sa.Integer(), nullable=True),
    sa.Column('owner_id', sa.Integer(), nullable=True),
    sa.Column('next_action_id', sa.Integer(), nullable=True),
    sa.Column('responsable_id', sa.Integer(), nullable=False),
    sa.Column('fecha_comentario', sa.DateTime(), nullable=False),
    sa.Column('fecha_objetivo', sa.Date(), nullable=True),
    sa.Column('comentario', sa.String(length=4000), nullable=False),
    sa.Column('soporte', sa.String(length=1000), nullable=True),
    sa.Column('anulado', sa.Boolean(), nullable=False),
    sa.Column('anulado_por_id', sa.Integer(), nullable=True),
    sa.Column('anulado_en', sa.DateTime(), nullable=True),
    sa.Column('motivo_anulacion', sa.String(length=300), nullable=True),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['anulado_por_id'], ['usuarios.id'], name=op.f('fk_comentarios_anulado__0c4dda')),
    sa.ForeignKeyConstraint(['asignacion_id'], ['asignaciones.id'], name=op.f('fk_comentarios_asignaci_00fd1f')),
    sa.ForeignKeyConstraint(['dependency_id'], ['cat_dependency.id'], name=op.f('fk_comentarios_dependen_2ca627')),
    sa.ForeignKeyConstraint(['next_action_id'], ['cat_next_action.id'], name=op.f('fk_comentarios_next_act_1ebe5f')),
    sa.ForeignKeyConstraint(['owner_id'], ['cat_owner.id'], name=op.f('fk_comentarios_owner_id_124188')),
    sa.ForeignKeyConstraint(['responsable_id'], ['usuarios.id'], name=op.f('fk_comentarios_responsa_1f5367')),
    sa.ForeignKeyConstraint(['status_id'], ['cat_status.id'], name=op.f('fk_comentarios_status_i_d8b18c')),
    sa.ForeignKeyConstraint(['stopper_id'], ['cat_stopper.id'], name=op.f('fk_comentarios_stopper__37014c')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_comentarios'))
    )
    with op.batch_alter_table('comentarios', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_comentarios_anulado_por_id'), ['anulado_por_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_comentarios_asignacion_id'), ['asignacion_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_comentarios_dependency_id'), ['dependency_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_comentarios_next_action_id'), ['next_action_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_comentarios_owner_id'), ['owner_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_comentarios_responsable_id'), ['responsable_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_comentarios_status_id'), ['status_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_comentarios_stopper_id'), ['stopper_id'], unique=False)




def downgrade() -> None:
    """Elimina todas las tablas."""
    # Generado con alembic --autogenerate y revisado.
    with op.batch_alter_table('comentarios', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_comentarios_stopper_id'))
        batch_op.drop_index(batch_op.f('ix_comentarios_status_id'))
        batch_op.drop_index(batch_op.f('ix_comentarios_responsable_id'))
        batch_op.drop_index(batch_op.f('ix_comentarios_owner_id'))
        batch_op.drop_index(batch_op.f('ix_comentarios_next_action_id'))
        batch_op.drop_index(batch_op.f('ix_comentarios_dependency_id'))
        batch_op.drop_index(batch_op.f('ix_comentarios_asignacion_id'))
        batch_op.drop_index(batch_op.f('ix_comentarios_anulado_por_id'))

    op.drop_table('comentarios')
    with op.batch_alter_table('asignaciones', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_asignaciones_referen_68bae5'))
        batch_op.drop_index(batch_op.f('ix_asignaciones_movimiento_id'))
        batch_op.drop_index(batch_op.f('ix_asignaciones_lob_id'))
        batch_op.drop_index(batch_op.f('ix_asignaciones_actuali_41d17c'))

    op.drop_table('asignaciones')
    with op.batch_alter_table('movimientos', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_movimientos_post_date'))
        batch_op.drop_index(batch_op.f('ix_movimientos_monto_or_71d0d4'))
        batch_op.drop_index(batch_op.f('ix_movimientos_legacy_id'))
        batch_op.drop_index(batch_op.f('ix_movimientos_eliminado'))
        batch_op.drop_index(batch_op.f('ix_movimientos_eliminad_4bf305'))
        batch_op.drop_index(batch_op.f('ix_movimientos_confirma_64d37c'))
        batch_op.drop_index(batch_op.f('ix_movimientos_carga_id'))
        batch_op.drop_index(batch_op.f('ix_movimientos_actualiz_faea7b'))
        batch_op.drop_index(batch_op.f('ix_movimientos_account__d58eb1'))

    op.drop_table('movimientos')
    with op.batch_alter_table('carga_rechazos', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_carga_rechazos_carga_id'))

    op.drop_table('carga_rechazos')
    with op.batch_alter_table('sesiones', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_sesiones_usuario_id'))

    op.drop_table('sesiones')
    with op.batch_alter_table('cargas', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_cargas_usuario_id'))

    op.drop_table('cargas')
    with op.batch_alter_table('bloqueos', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_bloqueos_usuario_id'))

    op.drop_table('bloqueos')
    with op.batch_alter_table('auditoria', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_auditoria_usuario_id'))
        batch_op.drop_index(batch_op.f('ix_auditoria_ocurrido_en'))
        batch_op.drop_index(batch_op.f('ix_auditoria_movimiento_id'))
        batch_op.drop_index(batch_op.f('ix_auditoria_accion'))

    op.drop_table('auditoria')
    with op.batch_alter_table('usuarios', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_usuarios_rol_id'))
        batch_op.drop_index(batch_op.f('ix_usuarios_creado_por_id'))

    op.drop_table('usuarios')
    with op.batch_alter_table('rol_permisos', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_rol_permisos_rol_id'))
        batch_op.drop_index(batch_op.f('ix_rol_permisos_permiso_id'))

    op.drop_table('rol_permisos')
    op.drop_table('roles')
    op.drop_table('permisos')
    op.drop_table('cat_stopper')
    op.drop_table('cat_status')
    op.drop_table('cat_referencia_adicional')
    op.drop_table('cat_owner')
    op.drop_table('cat_next_action')
    op.drop_table('cat_lob')
    op.drop_table('cat_dependency')

