"""Gestión de usuarios (B12 Usuarios). Solo con el permiso usuarios.administrar."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.models.usuarios import Usuario
from app.plantillas import render
from app.security.entradas import TextoLimpio, validar_formulario
from app.security.permisos import Contexto, Db, requiere_permiso
from app.services import auth_service, usuarios_service
from app.services.usuarios_service import DatosUsuario, ErrorValidacion

router = APIRouter(prefix="/usuarios")
PERMISO = "usuarios.administrar"
Admin = Annotated[Contexto, Depends(requiere_permiso(PERMISO))]


class FormNuevo(BaseModel):
    """Alta de usuario. La contraseña temporal la genera el sistema."""

    username: Annotated[TextoLimpio, Field(min_length=3, max_length=50)]
    nombre_completo: Annotated[TextoLimpio, Field(min_length=1, max_length=120)]
    email: Annotated[TextoLimpio, Field(min_length=3, max_length=254)]
    rol: Annotated[TextoLimpio, Field(min_length=1, max_length=30)]
    mi_password: Annotated[str, Field(min_length=1, max_length=256)]


class FormEditar(BaseModel):
    """Edición de nombre, correo y rol."""

    nombre_completo: Annotated[TextoLimpio, Field(min_length=1, max_length=120)]
    email: Annotated[TextoLimpio, Field(min_length=3, max_length=254)]
    rol: Annotated[TextoLimpio, Field(min_length=1, max_length=30)]


class FormConfirmar(BaseModel):
    """Acciones de alto riesgo: el administrador vuelve a escribir su contraseña."""

    mi_password: Annotated[str, Field(min_length=1, max_length=256)]


def _usuario(db: Session, usuario_id: int) -> Usuario:
    usuario = db.get(Usuario, usuario_id)
    if usuario is None:
        raise HTTPException(status_code=404)
    return usuario


def _pantalla_editar(
    request: Request,
    db: Session,
    usuario: Usuario,
    errores: dict[str, str] | None = None,
    generales: list[str] | None = None,
    status_code: int = 200,
) -> Response:
    datos = {
        "usuario": usuario,
        "roles": usuarios_service.listar_roles(db),
        "errores": errores or {},
        "generales": generales or [],
    }
    return render(request, "usuarios/editar.html", datos, status_code=status_code)


def _pantalla_temporal(request: Request, usuario: Usuario, temporal: str, accion: str) -> Response:
    """Muestra la contraseña temporal una sola vez."""
    datos = {"usuario": usuario, "temporal": temporal, "accion": accion}
    return render(request, "usuarios/temporal.html", datos)


@router.get("")
def listar(request: Request, ctx: Admin, db: Db) -> Response:
    """Lista de usuarios."""
    return render(
        request, "usuarios/lista.html", {"usuarios": usuarios_service.listar_usuarios(db)}
    )


@router.get("/nuevo")
def ver_nuevo(request: Request, ctx: Admin, db: Db) -> Response:
    """Formulario de alta."""
    datos = {"roles": usuarios_service.listar_roles(db), "errores": {}, "generales": [], "v": {}}
    return render(request, "usuarios/nuevo.html", datos)


@router.post("/nuevo")
async def crear(request: Request, ctx: Admin, db: Db) -> Response:
    """Crea el usuario con contraseña temporal y cambio forzoso."""
    formulario = dict(await request.form())
    datos, errores = validar_formulario(FormNuevo, formulario)
    generales: list[str] = []
    if datos is not None:
        cliente = auth_service.cliente_de(request)
        try:
            auth_service.exigir_reautenticacion(db, ctx.usuario, datos.mi_password, cliente)
            temporal = usuarios_service.generar_password_temporal()
            nuevo = usuarios_service.crear_usuario(
                db,
                DatosUsuario(
                    username=datos.username,
                    nombre_completo=datos.nombre_completo,
                    email=datos.email,
                    password=temporal,
                    rol_codigo=datos.rol,
                    debe_cambiar_password=True,
                ),
                creado_por=ctx.usuario,
                ip=cliente.ip,
                user_agent=cliente.user_agent,
            )
            db.commit()
            return _pantalla_temporal(request, nuevo, temporal, "creado")
        except ErrorValidacion as error:
            db.rollback()
            generales = error.errores
    valores = {k: v for k, v in formulario.items() if k != "mi_password"}
    contenido = {
        "roles": usuarios_service.listar_roles(db),
        "errores": errores,
        "generales": generales,
        "v": valores,
    }
    return render(request, "usuarios/nuevo.html", contenido, status_code=400)


@router.get("/{usuario_id}")
def ver_editar(usuario_id: int, request: Request, ctx: Admin, db: Db) -> Response:
    """Formulario de edición y acciones del usuario."""
    return _pantalla_editar(request, db, _usuario(db, usuario_id))


@router.post("/{usuario_id}")
async def editar(usuario_id: int, request: Request, ctx: Admin, db: Db) -> Response:
    """Guarda nombre, correo y rol."""
    usuario = _usuario(db, usuario_id)
    datos, errores = validar_formulario(FormEditar, dict(await request.form()))
    if datos is None:
        return _pantalla_editar(request, db, usuario, errores, status_code=400)
    cliente = auth_service.cliente_de(request)
    try:
        usuarios_service.editar_usuario(
            db,
            usuario,
            datos.nombre_completo,
            datos.email,
            datos.rol,
            ctx.usuario,
            cliente.ip,
            cliente.user_agent,
        )
        db.commit()
    except ErrorValidacion as error:
        db.rollback()
        return _pantalla_editar(request, db, usuario, generales=error.errores, status_code=400)
    return RedirectResponse(f"/usuarios/{usuario_id}?guardado=1", status_code=303)


async def _confirmado(request: Request, ctx: Contexto, db: Session) -> list[str]:
    """Valida que el administrador escribió su contraseña. Devuelve errores."""
    datos, errores = validar_formulario(FormConfirmar, dict(await request.form()))
    if datos is None:
        return ["Escribe tu contraseña para confirmar."]
    try:
        auth_service.exigir_reautenticacion(
            db, ctx.usuario, datos.mi_password, auth_service.cliente_de(request)
        )
    except ErrorValidacion as error:
        return error.errores
    return []


@router.post("/{usuario_id}/estado")
async def cambiar_estado(usuario_id: int, request: Request, ctx: Admin, db: Db) -> Response:
    """Activa o desactiva (pide la contraseña del administrador)."""
    usuario = _usuario(db, usuario_id)
    errores = await _confirmado(request, ctx, db)
    if not errores:
        cliente = auth_service.cliente_de(request)
        try:
            usuarios_service.cambiar_estado(
                db, usuario, not usuario.activo, ctx.usuario, cliente.ip, cliente.user_agent
            )
            db.commit()
            return RedirectResponse(f"/usuarios/{usuario_id}?guardado=1", status_code=303)
        except ErrorValidacion as error:
            db.rollback()
            errores = error.errores
    return _pantalla_editar(request, db, usuario, generales=errores, status_code=400)


@router.post("/{usuario_id}/password")
async def restablecer(usuario_id: int, request: Request, ctx: Admin, db: Db) -> Response:
    """Restablece la contraseña (temporal y cambio forzoso)."""
    usuario = _usuario(db, usuario_id)
    errores = await _confirmado(request, ctx, db)
    if errores:
        return _pantalla_editar(request, db, usuario, generales=errores, status_code=400)
    cliente = auth_service.cliente_de(request)
    temporal = usuarios_service.restablecer_password(
        db, usuario, ctx.usuario, cliente.ip, cliente.user_agent
    )
    db.commit()
    return _pantalla_temporal(request, usuario, temporal, "restablecida")


@router.post("/{usuario_id}/sesiones")
def cerrar_sesiones(usuario_id: int, request: Request, ctx: Admin, db: Db) -> Response:
    """Cierra todas las sesiones del usuario."""
    usuario = _usuario(db, usuario_id)
    cliente = auth_service.cliente_de(request)
    usuarios_service.cerrar_sesiones(db, usuario, ctx.usuario, cliente.ip, cliente.user_agent)
    db.commit()
    return RedirectResponse(f"/usuarios/{usuario_id}?sesiones=1", status_code=303)
