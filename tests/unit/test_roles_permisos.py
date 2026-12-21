"""Semilla de roles y permisos: matriz exacta de B9 e idempotencia."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.usuarios import Permiso, Rol
from seeds.roles_permisos import sembrar_roles_permisos

MATRIZ_B9 = {
    "admin_bancos": {
        "registros.ver",
        "registros.exportar",
        "registros.editar_banco",
        "registros.eliminar",
        "asignaciones.editar",
        "registros.marcar_por_confirmar",
        "comentarios.crear",
        "comentarios.anular",
        "confirmaciones.confirmar",
        "confirmaciones.reabrir",
        "cargas.diaria",
        "cargas.historica",
        "catalogos.editar",
        "usuarios.administrar",
        "auditoria.ver_global",
        "cuenta.propia",
        "referencia_adicional.editar",
        "cierres.ver",
        "cierres.administrar",
        "prima.aprobar",
    },
    "analista": {
        "registros.ver",
        "registros.exportar",
        "asignaciones.editar",
        "registros.marcar_por_confirmar",
        "comentarios.crear",
        "confirmaciones.confirmar",
        "confirmaciones.reabrir",
        "cuenta.propia",
        "cierres.ver",
    },
    "lectura": {"registros.ver", "cuenta.propia", "cierres.ver"},
}


def _matriz(sesion: Session) -> dict[str, set[str]]:
    return {r.codigo: {p.codigo for p in r.permisos} for r in sesion.scalars(select(Rol))}


def test_tres_roles_veinte_permisos_y_matriz_exacta(sesion: Session) -> None:
    """La semilla deja 3 roles, 20 permisos y la matriz de B9 con el Cambio 1 y prima.aprobar."""
    sembrar_roles_permisos(sesion)
    sesion.commit()
    assert sesion.scalar(select(func.count()).select_from(Rol)) == 3
    assert sesion.scalar(select(func.count()).select_from(Permiso)) == 20
    assert _matriz(sesion) == MATRIZ_B9


def test_ejecutar_dos_veces_no_duplica(sesion: Session) -> None:
    """La segunda ejecución no crea nada."""
    sembrar_roles_permisos(sesion)
    sesion.commit()
    segunda = sembrar_roles_permisos(sesion)
    sesion.commit()
    assert (segunda.roles_creados, segunda.permisos_creados) == (0, 0)
    assert segunda.asignaciones_cambiadas == 0
    assert sesion.scalar(select(func.count()).select_from(Permiso)) == 20


def test_repara_una_matriz_alterada(sesion: Session) -> None:
    """Si alguien quitó o agregó permisos, la semilla vuelve a la matriz de B9."""
    sembrar_roles_permisos(sesion)
    lectura = sesion.scalar(select(Rol).where(Rol.codigo == "lectura"))
    extra = sesion.scalar(select(Permiso).where(Permiso.codigo == "cargas.diaria"))
    lectura.permisos.append(extra)
    sesion.commit()
    sembrar_roles_permisos(sesion)
    sesion.commit()
    assert _matriz(sesion) == MATRIZ_B9
