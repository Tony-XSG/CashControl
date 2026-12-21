"""Acciones del panel del registro: clasificar, separar, comentar, Por confirmar, confirmar el
monto, cambiar Additional Reference, editar datos del banco, eliminar y restaurar. El servidor
valida todo; la pantalla solo ayuda."""

from collections.abc import Callable
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from starlette.datastructures import FormData
from starlette.responses import Response

from app.models.movimientos import Asignacion
from app.routers.registros import mostrar_panel
from app.security.permisos import Contexto, Db, requiere_permiso
from app.services import (
    auditoria_service,
    auth_service,
    comentarios_service,
    confirmacion_service,
    prima_service,
    referencia_service,
    registro_service,
    separacion_service,
)
from app.services.comentarios_service import DatosComentario
from app.services.referencia_service import ErrorPermisoCampo
from app.services.registro_service import DatosBanco, DatosClasificacion
from app.services.separacion_service import ParteEntrada
from app.services.validacion import ErrorEdicion

router = APIRouter(prefix="/registros")


def _con(permiso: str) -> Any:
    return Annotated[Contexto, Depends(requiere_permiso(permiso))]


Clasificador = _con("asignaciones.editar")
Marcador = _con("registros.marcar_por_confirmar")
Comentador = _con("comentarios.crear")
Anulador = _con("comentarios.anular")
EditorBanco = _con("registros.editar_banco")
Eliminador = _con("registros.eliminar")
Confirmador = _con("confirmaciones.confirmar")
Reabridor = _con("confirmaciones.reabrir")
EditorReferencia = _con(referencia_service.PERMISO)

CAMPOS_PROTEGIDOS = ("referencia_adicional_id", "sin_comprobante")


def _identidad(request: Request, ctx: Contexto, db: Session, form: FormData) -> None:
    """B10.14 y R6: eliminar y restaurar exigen volver a escribir la contraseña propia."""
    referencia_service.reautenticar(
        db, ctx.usuario, _texto(form, "mi_password"), auth_service.cliente_de(request)
    )


def _campos_protegidos(ctx: Contexto, form: FormData, asignacion: Asignacion) -> None:
    """R1 y R2 en las rutas que no son Cambiar: estos campos nunca se escriben aquí.

    Sin el permiso, un valor distinto del actual es 403 y uno igual se ignora. El
    administrador recibe un aviso para usar Cambiar, que pide contraseña y motivo.
    """
    if not any(campo in form for campo in CAMPOS_PROTEGIDOS):
        return
    actual_ref = asignacion.referencia_adicional_id
    actual_sin = bool(asignacion.sin_comprobante)
    nuevo_ref = actual_ref
    if "referencia_adicional_id" in form:
        nuevo_ref = _id(form.get("referencia_adicional_id"))
    nuevo_sin = _si(form, "sin_comprobante") if "sin_comprobante" in form else actual_sin
    referencia_service.exigir_permiso_campo(
        ctx.puede(referencia_service.PERMISO), actual_ref, actual_sin, nuevo_ref, nuevo_sin
    )
    if (nuevo_ref, nuevo_sin) != (actual_ref, actual_sin):
        raise ErrorEdicion(referencia_service.MSG_USA_CAMBIAR)


def _id(valor: object) -> int | None:
    """Id de catálogo o de registro; vacío es None."""
    texto = str(valor or "").strip()
    if texto == "":
        return None
    if not texto.isdigit() or len(texto) > 10:
        raise ErrorEdicion("Valor de lista inválido.")
    return int(texto)


def _texto(form: FormData, campo: str) -> str:
    valor = form.get(campo)
    return valor if isinstance(valor, str) else ""


def _si(form: FormData, campo: str) -> bool:
    return _texto(form, campo) in ("1", "si", "on")


def _fecha(texto: str) -> date | None:
    texto = texto.strip()
    if texto == "":
        return None
    try:
        return date.fromisoformat(texto)
    except ValueError as error:
        raise ErrorEdicion("Fecha inválida (usa AAAA-MM-DD).") from error


def _asignacion(db: Session, asignacion_id: int) -> Asignacion:
    asignacion = db.get(Asignacion, asignacion_id)
    if asignacion is None:
        raise HTTPException(status_code=404)
    return asignacion


def _ejecutar(
    request: Request,
    ctx: Contexto,
    db: Session,
    asignacion_id: int,
    pestana: str,
    accion: Callable[[], int | None],
    valores: dict[str, Any] | None = None,
    mensaje: Callable[[], str] | None = None,
) -> Response:
    """Ejecuta la acción en una transacción y responde.

    Éxito: con HTMX, el panel con mensaje; sin HTMX, redirección (PRG).
    Error: se deshace todo y se muestra el panel con los mensajes (400 sin HTMX).
    La acción puede devolver otra asignación a mostrar (por ejemplo, tras separar).
    """
    try:
        destino = accion() or asignacion_id
        db.commit()
    except ErrorEdicion as error:
        db.rollback()
        es_htmx = bool(request.headers.get("HX-Request"))
        codigo = 200 if es_htmx else 400
        if isinstance(error, ErrorPermisoCampo):
            codigo = 403
            cliente = auth_service.cliente_de(request)
            auditoria_service.registrar(
                db,
                "ACCESO_DENEGADO",
                usuario=ctx.usuario,
                entidad="asignacion",
                entidad_id=asignacion_id,
                detalle=f"{request.method} {request.url.path}: {error.errores[0]}"[:500],
                ip=cliente.ip,
                user_agent=cliente.user_agent,
            )
            db.commit()
        return mostrar_panel(
            request,
            ctx,
            db,
            asignacion_id,
            pestana,
            errores=error.errores,
            valores=valores,
            status_code=codigo,
        )
    if request.headers.get("HX-Request"):
        texto = mensaje() if mensaje else "Cambios guardados."
        return mostrar_panel(request, ctx, db, destino, pestana, mensaje=texto)
    return RedirectResponse(f"/registros/{destino}?pestana={pestana}&guardado=1", status_code=303)


def _mensaje_prima(db: Session, movimiento_id: int) -> Callable[[], str]:
    """Mensaje de éxito: avisa si la acción dejó un cambio de Prima pendiente de aprobación."""
    desde = prima_service.ultimo_id(db)

    def mensaje() -> str:
        if prima_service.hay_nuevas(db, movimiento_id, desde):
            return f"Cambios guardados. {prima_service.MSG_ENVIADA}"
        return "Cambios guardados."

    return mensaje


# --- Clasificación y Por confirmar --------------------------------------------------------


@router.post("/{asignacion_id}/clasificacion")
async def clasificar(asignacion_id: int, request: Request, ctx: Clasificador, db: Db) -> Response:
    """Guarda LoB, Prima, póliza y asegurado. La referencia se cambia con Cambiar (R1)."""
    asignacion = _asignacion(db, asignacion_id)
    form = await request.form()

    def accion() -> None:
        _campos_protegidos(ctx, form, asignacion)
        datos = DatosClasificacion(
            lob_id=_id(form.get("lob_id")),
            es_prima=_texto(form, "es_prima") or None,
            policy_number=_texto(form, "policy_number"),
            insured=_texto(form, "insured"),
        )
        registro_service.editar_clasificacion(
            db,
            asignacion_id,
            datos,
            ctx.usuario,
            auth_service.cliente_de(request),
            puede_aprobar_prima=ctx.puede(prima_service.PERMISO),
        )

    return _ejecutar(
        request,
        ctx,
        db,
        asignacion_id,
        "detalle",
        accion,
        {"clasificacion": dict(form)},
        _mensaje_prima(db, asignacion.movimiento_id),
    )


@router.post("/{asignacion_id}/por-confirmar")
async def por_confirmar(asignacion_id: int, request: Request, ctx: Marcador, db: Db) -> Response:
    """Activa o quita la bandera Por Confirmar (K7)."""
    asignacion = _asignacion(db, asignacion_id)
    form = await request.form()

    def accion() -> None:
        _campos_protegidos(ctx, form, asignacion)
        registro_service.cambiar_por_confirmar(
            db,
            asignacion.movimiento_id,
            _si(form, "valor"),
            ctx.usuario,
            auth_service.cliente_de(request),
        )

    return _ejecutar(request, ctx, db, asignacion_id, "detalle", accion)


# --- Separación (B8.2) --------------------------------------------------------------------

CAMPOS_PARTE = (
    "parte_id",
    "lob_id",
    "es_prima",
    "referencia_adicional_id",
    "sin_comprobante",
    "policy_number",
    "insured",
    "monto",
)


def leer_partes(form: FormData) -> list[ParteEntrada]:
    """Partes del formulario: listas paralelas, una entrada por parte."""
    listas = {c: [str(v) for v in form.getlist(c)] for c in CAMPOS_PARTE}
    cantidad = len(listas["monto"])
    if any(len(v) != cantidad for v in listas.values()):
        raise ErrorEdicion("El formulario de separación está incompleto. Recarga la pestaña.")
    if cantidad > separacion_service.MAX_PARTES:
        raise ErrorEdicion(separacion_service.MSG_S1)
    return [
        ParteEntrada(
            id=_id(listas["parte_id"][i]),
            lob_id=_id(listas["lob_id"][i]),
            es_prima=listas["es_prima"][i] or None,
            referencia_adicional_id=_id(listas["referencia_adicional_id"][i]),
            sin_comprobante=listas["sin_comprobante"][i] == "1",
            policy_number=listas["policy_number"][i],
            insured=listas["insured"][i],
            monto=listas["monto"][i],
        )
        for i in range(cantidad)
    ]


def _valores_separacion(form: FormData) -> dict[str, Any]:
    """Lo capturado, para volver a mostrarlo si hay errores."""
    listas = {c: [str(v) for v in form.getlist(c)] for c in CAMPOS_PARTE}
    cantidad = min((len(v) for v in listas.values()), default=0)
    filas = [{c: listas[c][i] for c in CAMPOS_PARTE} for i in range(min(cantidad, 50))]
    return {
        "partes": filas,
        "mover_a": _texto(form, "mover_comentarios_a_asignacion_id"),
        "motivo": _texto(form, "motivo"),
    }


@router.post("/{asignacion_id}/separacion")
async def separar(asignacion_id: int, request: Request, ctx: Clasificador, db: Db) -> Response:
    """Guarda la separación completa del movimiento (operación atómica)."""
    asignacion = _asignacion(db, asignacion_id)
    movimiento_id = asignacion.movimiento_id
    form = await request.form()
    identicas: list[bool] = []

    def accion() -> int:
        partes = separacion_service.guardar_separacion(
            db,
            movimiento_id,
            leer_partes(form),
            ctx.usuario,
            mover_comentarios_a_asignacion_id=_id(form.get("mover_comentarios_a_asignacion_id")),
            cliente=auth_service.cliente_de(request),
            puede_referencia=ctx.puede(referencia_service.PERMISO),
            password=_texto(form, "mi_password"),
            texto_motivo=_texto(form, "motivo"),
            puede_aprobar_prima=ctx.puede(prima_service.PERMISO),
        )
        identicas.append(separacion_service.hay_identicas(partes))
        conservada = next((p for p in partes if p.id == asignacion_id), partes[0])
        return conservada.id

    mensaje_prima = _mensaje_prima(db, movimiento_id)

    def mensaje() -> str:
        texto = mensaje_prima()
        return f"{texto} {separacion_service.MSG_S7}" if any(identicas) else texto

    return _ejecutar(
        request,
        ctx,
        db,
        asignacion_id,
        "separacion",
        accion,
        _valores_separacion(form),
        mensaje,
    )


# --- Comentarios (B8.3) -------------------------------------------------------------------


@router.post("/{asignacion_id}/comentarios")
async def comentar(asignacion_id: int, request: Request, ctx: Comentador, db: Db) -> Response:
    """Crea un comentario. Responsable y fecha los asigna el servidor (C7)."""
    asignacion = _asignacion(db, asignacion_id)
    form = await request.form()

    def accion() -> None:
        _campos_protegidos(ctx, form, asignacion)
        datos = DatosComentario(
            status_id=_id(form.get("status_id")),
            stopper_id=_id(form.get("stopper_id")),
            dependency_id=_id(form.get("dependency_id")),
            owner_id=_id(form.get("owner_id")),
            next_action_id=_id(form.get("next_action_id")),
            fecha_objetivo=_fecha(_texto(form, "fecha_objetivo")),
            comentario=_texto(form, "comentario"),
            soporte=_texto(form, "soporte"),
        )
        comentarios_service.crear(
            db, asignacion_id, datos, ctx.usuario, auth_service.cliente_de(request)
        )

    return _ejecutar(
        request, ctx, db, asignacion_id, "comentarios", accion, {"comentario": dict(form)}
    )


@router.post("/{asignacion_id}/comentarios/{comentario_id}/anular")
async def anular_comentario(
    asignacion_id: int, comentario_id: int, request: Request, ctx: Anulador, db: Db
) -> Response:
    """Anula un comentario con motivo (C11). No existe ruta para editarlo ni borrarlo."""
    asignacion = _asignacion(db, asignacion_id)
    form = await request.form()

    def accion() -> None:
        _campos_protegidos(ctx, form, asignacion)
        comentarios_service.anular(
            db,
            comentario_id,
            asignacion_id,
            _texto(form, "motivo"),
            ctx.usuario,
            auth_service.cliente_de(request),
        )

    return _ejecutar(request, ctx, db, asignacion_id, "comentarios", accion)


# --- Datos del banco, eliminar y restaurar (solo administrador) ---------------------------


@router.post("/{asignacion_id}/banco")
async def editar_banco(asignacion_id: int, request: Request, ctx: EditorBanco, db: Db) -> Response:
    """Edita los campos del banco con motivo (B8.5)."""
    asignacion = _asignacion(db, asignacion_id)
    form = await request.form()
    campos = {c: _texto(form, c) for c in DatosBanco.__dataclass_fields__}
    visibles = {c: v for c, v in campos.items() if c != "mi_password"}

    def accion() -> None:
        _campos_protegidos(ctx, form, asignacion)
        registro_service.editar_banco(
            db,
            asignacion.movimiento_id,
            DatosBanco(**campos),
            ctx.usuario,
            auth_service.cliente_de(request),
        )

    return _ejecutar(request, ctx, db, asignacion_id, "detalle", accion, {"banco": visibles})


@router.post("/{asignacion_id}/eliminar")
async def eliminar(asignacion_id: int, request: Request, ctx: Eliminador, db: Db) -> Response:
    """Eliminación lógica con motivo (B8.6)."""
    asignacion = _asignacion(db, asignacion_id)
    form = await request.form()

    def accion() -> None:
        _campos_protegidos(ctx, form, asignacion)
        _identidad(request, ctx, db, form)
        registro_service.eliminar(
            db,
            asignacion.movimiento_id,
            _texto(form, "motivo"),
            ctx.usuario,
            auth_service.cliente_de(request),
        )

    return _ejecutar(request, ctx, db, asignacion_id, "detalle", accion)


@router.post("/{asignacion_id}/restaurar")
async def restaurar(asignacion_id: int, request: Request, ctx: Eliminador, db: Db) -> Response:
    """Restaura un movimiento eliminado (B8.6)."""
    asignacion = _asignacion(db, asignacion_id)
    form = await request.form()

    def accion() -> None:
        _campos_protegidos(ctx, form, asignacion)
        _identidad(request, ctx, db, form)
        registro_service.restaurar(
            db, asignacion.movimiento_id, ctx.usuario, auth_service.cliente_de(request)
        )

    return _ejecutar(request, ctx, db, asignacion_id, "detalle", accion)


# --- Confirmación de monto (B8.4) ---------------------------------------------------------


@router.post("/{asignacion_id}/confirmar")
async def confirmar(asignacion_id: int, request: Request, ctx: Confirmador, db: Db) -> Response:
    """Marca el monto como confirmado con el asunto del correo enviado (K3 y K4)."""
    asignacion = _asignacion(db, asignacion_id)
    form = await request.form()

    def accion() -> None:
        _campos_protegidos(ctx, form, asignacion)
        confirmacion_service.confirmar(
            db,
            asignacion.movimiento_id,
            _texto(form, "asunto"),
            ctx.usuario,
            auth_service.cliente_de(request),
        )

    valores = {"asunto": _texto(form, "asunto")}
    return _ejecutar(request, ctx, db, asignacion_id, "confirmacion", accion, valores)


@router.post("/{asignacion_id}/reabrir")
async def reabrir(asignacion_id: int, request: Request, ctx: Reabridor, db: Db) -> Response:
    """Reabre la confirmación con motivo (K5)."""
    asignacion = _asignacion(db, asignacion_id)
    form = await request.form()

    def accion() -> None:
        _campos_protegidos(ctx, form, asignacion)
        confirmacion_service.reabrir(
            db,
            asignacion.movimiento_id,
            _texto(form, "motivo"),
            ctx.usuario,
            auth_service.cliente_de(request),
        )

    return _ejecutar(request, ctx, db, asignacion_id, "confirmacion", accion)


# --- Additional Reference y sin comprobante (Cambio 1, sección 7.5) -----------------------


@router.post("/{asignacion_id}/referencia")
async def cambiar_referencia(
    asignacion_id: int, request: Request, ctx: EditorReferencia, db: Db
) -> Response:
    """Asigna, cambia o quita la referencia, o marca o desmarca sin comprobante (R1 a R7)."""
    _asignacion(db, asignacion_id)
    form = await request.form()

    def accion() -> None:
        referencia_service.cambiar_referencia(
            db,
            asignacion_id,
            _id(form.get("referencia_adicional_id")),
            _si(form, "sin_comprobante"),
            _texto(form, "mi_password"),
            _texto(form, "motivo"),
            ctx.usuario,
            auth_service.cliente_de(request),
        )

    valores = {
        "referencia": {
            "referencia_adicional_id": _texto(form, "referencia_adicional_id"),
            "sin_comprobante": _si(form, "sin_comprobante"),
            "motivo": _texto(form, "motivo"),
        }
    }
    return _ejecutar(request, ctx, db, asignacion_id, "detalle", accion, valores)
