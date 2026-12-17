"""Cargas de Excel (B11): vista previa, confirmación, cancelación y caducidad.

La carga diaria (B11.2) y la histórica (B11.3) comparten el flujo: subir, vista previa
(sin guardar movimientos) y confirmar o cancelar.
"""

import csv
import hashlib
import io
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import reloj
from app.config import obtener_configuracion
from app.exporters import excel_cc
from app.importers import dedupe, diaria, excel_lector, historica
from app.importers.historica import CATALOGOS_CARGA, PlanHistorico, PlanMovimiento
from app.importers.limpieza import clave_catalogo
from app.models.cargas import Carga, CargaRechazo
from app.models.comentarios import Comentario
from app.models.movimientos import Asignacion, Movimiento
from app.models.usuarios import Bloqueo, Usuario
from app.services import auditoria_service, auth_service, referencias
from app.services.auth_service import Cliente
from app.services.normalizacion import texto_decimal
from app.services.usuarios_service import ErrorValidacion
from seeds.catalogos_desde_excel import deducir_periodo

CADUCIDAD_PREVIA = timedelta(minutes=30)
DURACION_BLOQUEO = timedelta(minutes=10)
NOMBRE_BLOQUEO = "cargas"
TAMANO_LOTE = 1000
PALABRA_REEMPLAZAR = "REEMPLAZAR"
MODOS = ("agregar", "reemplazar")
DIARIA, HISTORICA = "diaria", "historica"
ACCION_CONFIRMADA = {DIARIA: "CARGA_DIARIA_CONFIRMADA", HISTORICA: "CARGA_HISTORICA_CONFIRMADA"}
MAX_RECHAZOS_GUARDADOS = 5000


class ErrorCarga(Exception):
    """Error de negocio de una carga, con mensaje para la persona."""


@dataclass
class Resultado:
    """Carga con su plan, para la pantalla."""

    carga: Carga
    plan: PlanHistorico | None


# --- Bloqueo (tabla bloqueos) ----------------------------------------------------------


def tomar_bloqueo(db: Session, usuario_id: int) -> None:
    """Toma el bloqueo de cargas en una transacción propia. Si otro lo tiene, ErrorCarga."""
    ahora = reloj.ahora()
    with Session(bind=db.get_bind()) as propia:
        propia.add(
            Bloqueo(
                nombre=NOMBRE_BLOQUEO, usuario_id=usuario_id, expira_en=ahora + DURACION_BLOQUEO
            )
        )
        try:
            propia.commit()
            return
        except IntegrityError:
            propia.rollback()
        # Existe: solo se reemplaza si ya caducó.
        tomado = propia.execute(
            update(Bloqueo)
            .where(Bloqueo.nombre == NOMBRE_BLOQUEO, Bloqueo.expira_en < ahora)
            .values(usuario_id=usuario_id, expira_en=ahora + DURACION_BLOQUEO)
        )
        propia.commit()
        if tomado.rowcount != 1:  # type: ignore[attr-defined]
            raise ErrorCarga("Hay otra carga en curso. Espera a que termine e inténtalo de nuevo.")


def liberar_bloqueo(db: Session, usuario_id: int) -> None:
    """Libera el bloqueo de cargas si es de este usuario."""
    with Session(bind=db.get_bind()) as propia:
        propia.execute(
            delete(Bloqueo).where(
                Bloqueo.nombre == NOMBRE_BLOQUEO, Bloqueo.usuario_id == usuario_id
            )
        )
        propia.commit()


# --- Vista previa ----------------------------------------------------------------------


def _guardar_incidencias(db: Session, carga: Carga, plan: PlanHistorico) -> None:
    for incidencia in plan.limpieza.incidencias[:MAX_RECHAZOS_GUARDADOS]:
        db.add(
            CargaRechazo(
                carga_id=carga.id,
                fila_archivo=incidencia.fila,
                campo=incidencia.campo[:60] if incidencia.campo else None,
                motivo=incidencia.motivo[:300],
                gravedad=incidencia.gravedad,
            )
        )


def _copiar_contadores(carga: Carga, plan: PlanHistorico) -> None:
    carga.filas_leidas = plan.limpieza.leidas
    carga.filas_rechazadas = plan.limpieza.rechazadas
    carga.avisos = plan.limpieza.avisos
    carga.movs_nuevos = len(plan.nuevos)
    carga.movs_omitidos_exactos = plan.contar(dedupe.EXACTA)
    carga.movs_omitidos_flexibles = plan.contar(dedupe.FLEXIBLE)
    carga.movs_omitidos_eliminados = plan.contar(dedupe.ELIMINADA)
    carga.asignaciones_creadas = plan.asignaciones_nuevas


def _leer_y_planear(db: Session, ruta: Path, tipo: str, modo: str | None) -> PlanHistorico:
    if tipo == DIARIA:
        return diaria.planear(db, diaria.leer_archivo(ruta, reloj.hoy()))
    plan = historica.leer_archivo(ruta, reloj.hoy())
    return historica.planear(db, plan, modo or "agregar")


def previa_historica(
    db: Session,
    usuario: Usuario,
    nombre_archivo: str,
    contenido: bytes,
    modo: str,
    cliente: Cliente,
) -> Resultado:
    """Vista previa de la carga histórica en modo agregar o reemplazar."""
    if modo not in MODOS:
        raise ErrorCarga("Modo de carga inválido.")
    return _previa(db, usuario, HISTORICA, nombre_archivo, contenido, modo, cliente)


def previa_diaria(
    db: Session, usuario: Usuario, nombre_archivo: str, contenido: bytes, cliente: Cliente
) -> Resultado:
    """Vista previa de la carga diaria (solo movimientos nuevos sin clasificar)."""
    return _previa(db, usuario, DIARIA, nombre_archivo, contenido, None, cliente)


def _previa(
    db: Session,
    usuario: Usuario,
    tipo: str,
    nombre_archivo: str,
    contenido: bytes,
    modo: str | None,
    cliente: Cliente,
) -> Resultado:
    """Valida, guarda el temporal y arma la vista previa. No crea movimientos. Hace commit."""
    excel_lector.validar_archivo(nombre_archivo, contenido)
    ruta = excel_lector.guardar_temporal(contenido)
    try:
        plan = _leer_y_planear(db, ruta, tipo, modo)
    except Exception:
        excel_lector.borrar_temporal(ruta)
        raise
    carga = Carga(
        tipo=tipo,
        modo=modo,
        estado="previa",
        nombre_archivo=Path(nombre_archivo).name[:255],
        sha256=hashlib.sha256(contenido).hexdigest(),
        usuario_id=usuario.id,
        ruta_temporal=str(ruta),
    )
    _copiar_contadores(carga, plan)
    db.add(carga)
    db.flush()
    _guardar_incidencias(db, carga, plan)
    auditoria_service.registrar(
        db,
        "CARGA_PREVIA",
        usuario=usuario,
        entidad="carga",
        entidad_id=carga.id,
        despues={"tipo": tipo, "modo": modo, "nuevos": carga.movs_nuevos},
        detalle=carga.nombre_archivo,
        ip=cliente.ip,
        user_agent=cliente.user_agent,
    )
    db.commit()
    return Resultado(carga, plan)


def caducada(carga: Carga) -> bool:
    """La vista previa caduca a los 30 minutos."""
    return carga.estado == "previa" and reloj.ahora() - carga.creado_en > CADUCIDAD_PREVIA


def expirar_previas(db: Session) -> int:
    """Marca como expiradas las vistas previas de más de 30 minutos y borra sus temporales."""
    limite = reloj.ahora() - CADUCIDAD_PREVIA
    cargas = list(
        db.scalars(select(Carga).where(Carga.estado == "previa", Carga.creado_en < limite))
    )
    for carga in cargas:
        _cerrar(carga, "expirada")
    if cargas:
        db.commit()
    return len(cargas)


def _cerrar(carga: Carga, estado: str) -> None:
    excel_lector.borrar_temporal(carga.ruta_temporal)
    carga.ruta_temporal = None
    carga.estado = estado


def obtener(db: Session, carga_id: int) -> Carga | None:
    """Carga por id."""
    return db.get(Carga, carga_id)


def plan_de(db: Session, carga: Carga) -> PlanHistorico | None:
    """Vuelve a leer el temporal de una vista previa vigente para mostrarla."""
    if carga.estado != "previa" or not carga.ruta_temporal or caducada(carga):
        return None
    ruta = Path(carga.ruta_temporal)
    if not ruta.exists():
        return None
    return _leer_y_planear(db, ruta, carga.tipo, carga.modo)


def cancelar(db: Session, carga: Carga, usuario: Usuario, cliente: Cliente) -> None:
    """Cancela una vista previa y borra el temporal. Hace commit."""
    if carga.estado != "previa":
        raise ErrorCarga("Esta carga ya no está en vista previa.")
    _cerrar(carga, "cancelada")
    auditoria_service.registrar(
        db,
        "CARGA_CANCELADA",
        usuario=usuario,
        entidad="carga",
        entidad_id=carga.id,
        detalle=carga.nombre_archivo,
        ip=cliente.ip,
        user_agent=cliente.user_agent,
    )
    db.commit()


# --- Confirmación ---------------------------------------------------------------------


@dataclass
class Confirmacion:
    """Datos que la persona envía al confirmar."""

    crear_valores: bool = False
    password: str = ""
    palabra: str = ""


def _validar_reemplazo(
    db: Session, usuario: Usuario, datos: Confirmacion, cliente: Cliente
) -> None:
    errores = []
    if datos.palabra.strip() != PALABRA_REEMPLAZAR:
        errores.append(f"Escribe la palabra {PALABRA_REEMPLAZAR} para reemplazar el histórico.")
    try:
        auth_service.exigir_reautenticacion(db, usuario, datos.password, cliente)
    except ErrorValidacion as error:
        errores.extend(error.errores)
    if errores:
        raise ErrorValidacion(errores)


def confirmar(
    db: Session, carga: Carga, usuario: Usuario, datos: Confirmacion, cliente: Cliente
) -> Carga:
    """Confirma la carga en una sola transacción (B11.2 y B11.3). Hace commit o rollback."""
    if carga.estado != "previa":
        raise ErrorCarga("Esta carga ya no está en vista previa.")
    if caducada(carga):
        _cerrar(carga, "expirada")
        db.commit()
        raise ErrorCarga("La vista previa caducó (30 minutos). Sube el archivo otra vez.")
    if carga.modo == "reemplazar":
        _validar_reemplazo(db, usuario, datos, cliente)
    ruta = Path(carga.ruta_temporal or "")
    if not ruta.exists():
        _cerrar(carga, "fallida")
        db.commit()
        raise ErrorCarga("No se encontró el archivo de la vista previa. Súbelo otra vez.")

    carga_id, usuario_id = carga.id, usuario.id
    db.commit()  # Nada pendiente antes de tomar el bloqueo.
    tomar_bloqueo(db, usuario_id)
    respaldo: Path | None = None
    try:
        if carga.modo == "reemplazar":
            try:
                respaldo = excel_cc.respaldar(db, excel_lector.directorio_respaldos())
            except Exception as error:
                raise ErrorCarga("No se pudo crear el respaldo. No se reemplazó nada.") from error
            _borrar_operativo(db)
        plan = _leer_y_planear(db, ruta, carga.tipo, carga.modo)
        if (len(plan.nuevos), plan.asignaciones_nuevas) != (
            carga.movs_nuevos,
            carga.asignaciones_creadas,
        ):
            raise ErrorCarga(
                "Los movimientos nuevos ya no coinciden con la vista previa (otra carga o un "
                "cambio en la base). No se guardó nada: sube el archivo otra vez."
            )
        crear = datos.crear_valores and carga.tipo == HISTORICA
        ids = _crear_valores_catalogo(db, plan, usuario, crear)
        creados = _insertar(db, plan, carga_id, usuario, ids)
        esperado = (len(plan.nuevos), plan.asignaciones_nuevas, plan.suma_nuevos)
        if creados != esperado:
            raise ErrorCarga("La verificación de la carga no cuadró. No se guardó nada.")
        carga = db.get(Carga, carga_id)  # type: ignore[assignment]
        _copiar_contadores(carga, plan)
        carga.estado = "confirmada"
        carga.confirmada_en = reloj.ahora()
        auditoria_service.registrar(
            db,
            ACCION_CONFIRMADA[carga.tipo],
            usuario=usuario,
            entidad="carga",
            entidad_id=carga_id,
            despues={
                "modo": carga.modo,
                "movimientos": creados[0],
                "asignaciones": creados[1],
                "suma": texto_decimal(creados[2]),
                "respaldo": respaldo.name if respaldo else None,
            },
            detalle=carga.nombre_archivo,
            ip=cliente.ip,
            user_agent=cliente.user_agent,
        )
        excel_lector.borrar_temporal(ruta)
        carga.ruta_temporal = None
        db.commit()
        return carga
    except Exception:
        db.rollback()
        _marcar_fallida(db, carga_id, ruta)
        raise
    finally:
        liberar_bloqueo(db, usuario_id)


def _marcar_fallida(db: Session, carga_id: int, ruta: Path) -> None:
    carga = db.get(Carga, carga_id)
    if carga is not None and carga.estado == "previa":
        carga.estado = "fallida"
        carga.ruta_temporal = None
        excel_lector.borrar_temporal(ruta)
        db.commit()


def _borrar_operativo(db: Session) -> None:
    """Modo reemplazar: borra comentarios, asignaciones y movimientos. La auditoría queda."""
    db.execute(delete(Comentario))
    db.execute(delete(Asignacion))
    db.execute(delete(Movimiento))


def _crear_valores_catalogo(
    db: Session, plan: PlanHistorico, usuario: Usuario, crear: bool
) -> dict[str, dict[str, int]]:
    """Mapa de ids por catálogo. Con la casilla marcada crea los valores desconocidos."""
    mapas = historica.mapa_catalogos(db)
    ids = {c: {k: v[0] for k, v in m.items()} for c, m in mapas.items()}
    if not crear:
        return ids
    for (catalogo, valor), _ in plan.desconocidos.items():
        clave = clave_catalogo(valor)
        if clave in ids[catalogo]:
            continue
        modelo = CATALOGOS_CARGA[catalogo][0]
        fila = modelo(valor=valor[:150])
        if catalogo == "referencia_adicional":
            # R8 del Cambio 1: nace como cierre histórico cerrado, interpretado si se puede.
            sufijo = obtener_configuracion().SUFIJO_EXTRAORDINARIO
            campos = referencias.campos_historico(valor[:150], sufijo)
            campos["periodo"] = campos["periodo"] or deducir_periodo(valor)
            for campo, dato in campos.items():
                setattr(fila, campo, dato)
        db.add(fila)
        db.flush()
        ids[catalogo][clave] = fila.id
        auditoria_service.registrar(
            db,
            "CATALOGO_CREAR",
            usuario=usuario,
            entidad=modelo.__tablename__,
            entidad_id=fila.id,
            despues={"valor": fila.valor},
            detalle="Creado en la carga histórica",
        )
    return ids


def _id(ids: dict[str, dict[str, int]], catalogo: str, valor: object) -> int | None:
    return ids[catalogo].get(clave_catalogo(str(valor))) if valor else None


def _insertar(
    db: Session,
    plan: PlanHistorico,
    carga_id: int,
    usuario: Usuario,
    ids: dict[str, dict[str, int]],
) -> tuple[int, int, int]:
    """Inserta los movimientos nuevos por lotes de 1000 y verifica lo creado."""
    nuevos = plan.nuevos
    usados: set[str] = set()
    for inicio in range(0, len(nuevos), TAMANO_LOTE):
        insertar_lote(db, nuevos[inicio : inicio + TAMANO_LOTE], carga_id, usuario, ids, usados)
    movimientos = db.scalar(
        select(func.count()).select_from(Movimiento).where(Movimiento.carga_id == carga_id)
    )
    asignaciones = db.scalar(
        select(func.count())
        .select_from(Asignacion)
        .join(Movimiento)
        .where(Movimiento.carga_id == carga_id)
    )
    suma = db.scalar(
        select(func.coalesce(func.sum(Movimiento.monto_original_centavos), 0)).where(
            Movimiento.carga_id == carga_id
        )
    )
    return int(movimientos or 0), int(asignaciones or 0), int(suma or 0)


def insertar_lote(
    db: Session,
    lote: list[PlanMovimiento],
    carga_id: int,
    usuario: Usuario,
    ids: dict[str, dict[str, int]],
    usados: set[str],
) -> None:
    """Inserta un lote de movimientos con sus asignaciones y comentarios."""
    ahora = reloj.ahora()
    pendientes: list[tuple[Asignacion, dict[str, object]]] = []
    for plan_mov in lote:
        primera = plan_mov.primera
        filas = plan_mov.filas
        movimiento = Movimiento(
            carga_id=carga_id,
            legacy_id=next((f.legacy_id for f in filas if f.legacy_id is not None), None),
            hash_clave=dedupe.hash_libre(db, plan_mov.candidato, usados),
            account=primera.account,
            trc_number=primera.trc_number,
            account_number=primera.account_number,
            account_type=primera.account_type,
            account_name=primera.account_name,
            post_date=primera.post_date,
            reference=primera.reference,
            descripcion_banco=primera.descripcion,
            tipo_banco=primera.tipo,
            texto_banco=primera.texto,
            monto_original_centavos=plan_mov.monto_original_centavos,
            por_confirmar=any(f.por_confirmar for f in filas),
            monto_confirmado=any(f.monto_confirmado for f in filas),
            correo_confirmacion_asunto=next(
                (f.correo_asunto for f in filas if f.correo_asunto), None
            ),
            requiere_revision=plan_mov.requiere_revision,
            nota_revision=plan_mov.nota_revision,
        )
        db.add(movimiento)
        for orden, fila in enumerate(filas, start=1):
            asignacion = Asignacion(
                movimiento=movimiento,
                orden=orden,
                lob_id=_id(ids, "lob", fila.lob),
                es_prima=fila.es_prima,
                referencia_adicional_id=_id(ids, "referencia_adicional", fila.referencia_adicional),
                sin_comprobante=fila.sin_comprobante,
                policy_number=fila.policy_number,
                insured=fila.insured,
                monto_centavos=fila.monto_centavos,
            )
            db.add(asignacion)
            status_id = _id(ids, "status", fila.comentario.get("status"))
            if fila.comentario and status_id is not None:
                pendientes.append(
                    (
                        asignacion,
                        {
                            "status_id": status_id,
                            "stopper_id": _id(ids, "stopper", fila.comentario.get("stopper")),
                            "dependency_id": _id(
                                ids, "dependency", fila.comentario.get("dependency")
                            ),
                            "owner_id": _id(ids, "owner", fila.comentario.get("owner")),
                            "next_action_id": _id(
                                ids, "next_action", fila.comentario.get("next_action")
                            ),
                            "fecha_objetivo": fila.comentario.get("fecha_objetivo"),
                            "comentario": str(
                                fila.comentario.get("comentario") or "Importado de la guía"
                            )[:4000],
                            "soporte": (
                                str(fila.comentario["soporte"])[:1000]
                                if fila.comentario.get("soporte")
                                else None
                            ),
                        },
                    )
                )
    db.flush()
    for asignacion, datos in pendientes:
        db.add(
            Comentario(
                asignacion_id=asignacion.id,
                responsable_id=usuario.id,
                fecha_comentario=ahora,
                **datos,  # type: ignore[arg-type]
            )
        )
    db.flush()


# --- Reportes ---------------------------------------------------------------------------


def rechazos_csv(db: Session, carga: Carga) -> str:
    """Rechazos y avisos de la carga en CSV (con protección contra fórmulas)."""
    salida = io.StringIO()
    escritor = csv.writer(salida)
    escritor.writerow(["fila_archivo", "campo", "gravedad", "motivo"])
    consulta = (
        select(CargaRechazo)
        .where(CargaRechazo.carga_id == carga.id)
        .order_by(CargaRechazo.fila_archivo, CargaRechazo.id)
    )
    for r in db.scalars(consulta):
        escritor.writerow(
            [
                r.fila_archivo if r.fila_archivo is not None else "",
                excel_cc.texto_seguro(r.campo or ""),
                r.gravedad,
                excel_cc.texto_seguro(r.motivo),
            ]
        )
    return salida.getvalue()


def historial(db: Session, limite: int = 100) -> list[Carga]:
    """Últimas cargas."""
    return list(db.scalars(select(Carga).order_by(Carga.id.desc()).limit(limite)))


def resumen_incidencias(db: Session, carga: Carga, limite: int = 20) -> list[CargaRechazo]:
    """Primeras incidencias para mostrar en pantalla."""
    consulta = (
        select(CargaRechazo)
        .where(CargaRechazo.carga_id == carga.id)
        .order_by(CargaRechazo.gravedad, CargaRechazo.fila_archivo, CargaRechazo.id)
        .limit(limite)
    )
    return list(db.scalars(consulta))
