"""Semilla de roles, permisos y la matriz de B9. Se puede ejecutar varias veces.

Uso: python -m seeds.roles_permisos
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.usuarios import Permiso, Rol

ADMIN, ANALISTA, LECTURA = "admin_bancos", "analista", "lectura"

ROLES: dict[str, tuple[str, str]] = {
    ADMIN: ("Administrador de bancos", "Acceso total. Incluye todo lo del analista."),
    ANALISTA: ("Analista", "Clasifica, separa, comenta y confirma montos."),
    LECTURA: ("Lectura", "Solo consulta registros, comentarios e historial."),
}

# Permiso: (descripción, roles que lo tienen). Matriz exacta de B9.
PERMISOS: dict[str, tuple[str, frozenset[str]]] = {
    "registros.ver": (
        "Ver registros, comentarios e historial",
        frozenset({ADMIN, ANALISTA, LECTURA}),
    ),
    "registros.exportar": ("Exportar a Excel", frozenset({ADMIN, ANALISTA})),
    "registros.editar_banco": ("Editar campos del banco", frozenset({ADMIN})),
    "registros.eliminar": ("Eliminar y restaurar movimientos", frozenset({ADMIN})),
    "asignaciones.editar": (
        "Clasificar (LoB, Prima, póliza, asegurado) y separar",
        frozenset({ADMIN, ANALISTA}),
    ),
    "registros.marcar_por_confirmar": (
        "Activar o quitar la bandera Por Confirmar",
        frozenset({ADMIN, ANALISTA}),
    ),
    "comentarios.crear": ("Comentar", frozenset({ADMIN, ANALISTA})),
    "comentarios.anular": ("Anular comentarios", frozenset({ADMIN})),
    "confirmaciones.confirmar": ("Confirmar monto", frozenset({ADMIN, ANALISTA})),
    "confirmaciones.reabrir": ("Reabrir confirmación", frozenset({ADMIN, ANALISTA})),
    "cargas.diaria": ("Carga diaria", frozenset({ADMIN})),
    "cargas.historica": ("Carga histórica", frozenset({ADMIN})),
    "catalogos.editar": ("Editar catálogos", frozenset({ADMIN})),
    "usuarios.administrar": ("Gestionar usuarios", frozenset({ADMIN})),
    "auditoria.ver_global": ("Ver la bitácora global", frozenset({ADMIN})),
    # Cambio 1: Additional Reference y sin comprobante solo los cambia el administrador.
    "referencia_adicional.editar": (
        "Asignar, cambiar o quitar Additional Reference y sin comprobante",
        frozenset({ADMIN}),
    ),
    "cierres.ver": (
        "Ver Cierre de bancos",
        frozenset({ADMIN, ANALISTA, LECTURA}),
    ),
    "cierres.administrar": (
        "Crear, asignar, quitar, cerrar y reabrir cierres de bancos",
        frozenset({ADMIN}),
    ),
    # Ajuste 2026-12-20: el analista solo solicita el cambio de Prima; el administrador aprueba.
    "prima.aprobar": (
        "Cambiar Prima directamente y aprobar o rechazar solicitudes de cambio de Prima",
        frozenset({ADMIN}),
    ),
    "cuenta.propia": (
        "Cambiar su contraseña y ver sus sesiones",
        frozenset({ADMIN, ANALISTA, LECTURA}),
    ),
}


@dataclass
class ResultadoRoles:
    """Conteo de lo creado en una ejecución."""

    roles_creados: int = 0
    permisos_creados: int = 0
    asignaciones_cambiadas: int = 0


def _obtener_o_crear_rol(sesion: Session, codigo: str, resultado: ResultadoRoles) -> Rol:
    """Busca el rol por código o lo crea."""
    rol = sesion.scalar(select(Rol).where(Rol.codigo == codigo))
    if rol is None:
        nombre, descripcion = ROLES[codigo]
        rol = Rol(codigo=codigo, nombre=nombre, descripcion=descripcion)
        sesion.add(rol)
        resultado.roles_creados += 1
    return rol


def _obtener_o_crear_permiso(sesion: Session, codigo: str, resultado: ResultadoRoles) -> Permiso:
    """Busca el permiso por código o lo crea."""
    permiso = sesion.scalar(select(Permiso).where(Permiso.codigo == codigo))
    if permiso is None:
        permiso = Permiso(codigo=codigo, descripcion=PERMISOS[codigo][0])
        sesion.add(permiso)
        resultado.permisos_creados += 1
    return permiso


def sembrar_roles_permisos(sesion: Session) -> ResultadoRoles:
    """Deja en la base exactamente los 3 roles, los 19 permisos y la matriz de B9.

    No hace commit: quien llama decide la transacción.
    """
    resultado = ResultadoRoles()
    roles = {codigo: _obtener_o_crear_rol(sesion, codigo, resultado) for codigo in ROLES}
    permisos = {c: _obtener_o_crear_permiso(sesion, c, resultado) for c in PERMISOS}
    for codigo_rol, rol in roles.items():
        esperados = {permisos[c] for c, (_, r) in PERMISOS.items() if codigo_rol in r}
        actuales = set(rol.permisos)
        if actuales != esperados:
            resultado.asignaciones_cambiadas += len(actuales ^ esperados)
            rol.permisos = sorted(esperados, key=lambda p: p.codigo)
    sesion.flush()
    return resultado


def main() -> None:
    """Ejecuta la semilla contra la base de DATABASE_URL."""
    from app.db import FabricaSesion

    with FabricaSesion.begin() as sesion:
        resultado = sembrar_roles_permisos(sesion)
    print(
        f"Roles creados: {resultado.roles_creados}. "
        f"Permisos creados: {resultado.permisos_creados}. "
        f"Cambios en la matriz: {resultado.asignaciones_cambiadas}."
    )


if __name__ == "__main__":
    main()
