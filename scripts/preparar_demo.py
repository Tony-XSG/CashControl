"""Llena una base vacía con la demostración: catálogos, usuarios y movimientos inventados.

Lo llama scripts.iniciar_demo al arrancar en la nube. Si la base ya tiene usuarios no hace
nada, así que lo que se cambie durante una demostración se conserva entre reinicios.

A diferencia de scripts.sembrar_catalogos, aquí no se usa ningún valor real: ni la guía de
Excel ni las líneas de negocio de seeds/cat_lob.txt.
"""

import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app import reloj
from app.models.catalogos import (
    CATALOGOS,
    CatLob,
    CatReferenciaAdicional,
)
from app.models.movimientos import Asignacion, Movimiento
from app.models.usuarios import Usuario
from app.services import cierres_service, prima_service, referencias
from app.services.usuarios_service import DatosUsuario, crear_usuario
from scripts.datos_demo import generar
from seeds.roles_permisos import ADMIN, ANALISTA, LECTURA, sembrar_roles_permisos

CANTIDAD = 1500
SEMILLA = 2026
SOLICITUDES_PRIMA = 5
MESES_CERRADOS = 2

# El analista va primero: datos_demo firma los comentarios con el usuario más antiguo.
USUARIOS: tuple[tuple[str, str, str], ...] = (
    ("demo.analista", "Analista de demostración", ANALISTA),
    ("demo.admin", "Administrador de demostración", ADMIN),
    ("demo.lectura", "Consulta de demostración", LECTURA),
)

# Líneas de negocio inventadas: (valor, código de cierre). Dos comparten código, como en la vida
# real.
LINEAS: tuple[tuple[str, str], ...] = (
    ("AUTOS NORTE", "AUTOS"),
    ("AUTOS SUR", "AUTOS"),
    ("HOGAR", "HOGAR"),
    ("VIAJE", "VIAJE"),
    ("MASCOTAS", "MASCOTAS"),
    ("COMERCIO", "COMERCIO"),
    ("EVENTOS", "EVENTOS"),
)
VALORES: dict[str, tuple[str, ...]] = {
    "cat_status": ("Abierto", "En proceso", "En espera", "Resuelto"),
    "cat_stopper": ("Falta soporte", "Póliza sin identificar", "Diferencia en el monto"),
    "cat_dependency": ("Cliente", "Área comercial", "Contabilidad"),
    "cat_owner": ("Equipo Uno", "Equipo Dos", "Equipo Tres"),
    "cat_next_action": ("Pedir soporte", "Validar el monto", "Identificar la póliza"),
}


@dataclass(frozen=True)
class Resumen:
    """Lo que se creó en la base."""

    registros: int
    cierres: int


def base_vacia(sesion: Session) -> bool:
    """Una base sin usuarios todavía no se ha preparado."""
    return not sesion.scalar(select(func.count()).select_from(Usuario))


def _crear_usuarios(sesion: Session, password: str) -> None:
    for username, nombre, rol in USUARIOS:
        crear_usuario(
            sesion,
            DatosUsuario(
                username=username,
                nombre_completo=nombre,
                email=f"{username}@ejemplo.com",
                password=password,
                rol_codigo=rol,
                debe_cambiar_password=False,
            ),
        )


def _crear_catalogos(sesion: Session) -> None:
    for orden, (valor, codigo) in enumerate(LINEAS, start=1):
        sesion.add(CatLob(valor=valor, orden=orden, codigo_cierre=codigo))
    for tabla, valores in VALORES.items():
        for orden, valor in enumerate(valores, start=1):
            sesion.add(CATALOGOS[tabla](valor=valor, orden=orden))
    sesion.flush()


def _mes(dia: date) -> str:
    return f"{dia.year:04d}-{dia.month:02d}"


def meses_recientes(hoy: date) -> list[str]:
    """El mes en curso y los anteriores que se cierran, del más antiguo al más reciente."""
    meses = [_mes(hoy)]
    primero = hoy.replace(day=1)
    for _ in range(MESES_CERRADOS):
        primero = (primero - timedelta(days=1)).replace(day=1)
        meses.insert(0, _mes(primero))
    return meses


def _semestre(dia: date) -> str:
    """Último mes del semestre: agrupa los cierres históricos para que no sean cientos."""
    return f"{dia.year:04d}-{'06' if dia.month <= 6 else '12'}"


def _repartir(
    sesion: Session, r: random.Random, hoy: date, usuario: Usuario
) -> dict[tuple[str, str], list[int]]:
    """Da a cada registro aplicado un cierre de su propia línea.

    Los antiguos van a cierres históricos. Los de meses recientes quedan sin referencia y se
    devuelven por (mes, código), para asignarlos con el servicio de cierres.
    """
    codigos = dict(sesion.execute(select(CatLob.id, CatLob.codigo_cierre)).all())
    recientes = meses_recientes(hoy)
    historicos: dict[tuple[str, str], list[Asignacion]] = defaultdict(list)
    por_cerrar: dict[tuple[str, str], list[int]] = defaultdict(list)
    consulta = (
        select(Asignacion, Movimiento.post_date)
        .join(Movimiento, Movimiento.id == Asignacion.movimiento_id)
        .where(Asignacion.lob_id.is_not(None))
        .order_by(Asignacion.id)
    )
    for asignacion, post_date in sesion.execute(consulta):
        # La línea se identificó el mismo día del depósito (nunca en el futuro).
        asignacion.lob_asignado_en = min(
            datetime.combine(post_date, time(18), tzinfo=UTC), reloj.ahora()
        )
        asignacion.lob_asignado_por_id = usuario.id
        if not asignacion.sin_comprobante or r.random() < 0.1:
            continue
        asignacion.sin_comprobante = False
        codigo, mes = codigos[asignacion.lob_id], _mes(post_date)
        if mes in recientes:
            por_cerrar[(mes, codigo)].append(asignacion.id)
        else:
            periodo = min(_semestre(post_date), _mes_anterior(recientes[0]))
            historicos[(periodo, codigo)].append(asignacion)
    _crear_historicos(sesion, historicos)
    return por_cerrar


def _mes_anterior(mes: str) -> str:
    return _mes(date(int(mes[:4]), int(mes[5:]), 1) - timedelta(days=1))


def _crear_historicos(sesion: Session, grupos: dict[tuple[str, str], list[Asignacion]]) -> None:
    """Un cierre histórico (cerrado) por semestre y línea, con número B consecutivo."""
    numeros: dict[str, int] = defaultdict(int)
    for (periodo, codigo), asignaciones in sorted(grupos.items(), key=lambda g: g[0]):
        numeros[codigo] += 1
        valor = referencias.formar(codigo, numeros[codigo], periodo)
        cierre = CatReferenciaAdicional(**referencias.campos_historico(valor))
        sesion.add(cierre)
        sesion.flush()
        for asignacion in asignaciones:
            asignacion.referencia_adicional_id = cierre.id
    sesion.flush()


def _pedir_prima(sesion: Session, analista: Usuario) -> None:
    """Deja solicitudes de cambio de Prima para que el administrador las apruebe."""
    consulta = (
        select(Asignacion)
        .where(Asignacion.es_prima == "Prima", Asignacion.referencia_adicional_id.is_(None))
        .order_by(Asignacion.id.desc())
        .limit(SOLICITUDES_PRIMA)
    )
    for asignacion in sesion.scalars(consulta).all():
        prima_service.solicitar(sesion, asignacion, "No Prima", analista)


def _cerrar_meses(
    sesion: Session, admin: Usuario, password: str, grupos: dict[tuple[str, str], list[int]]
) -> int:
    """Crea los cierres recientes con el servicio real: quedan auditados como en el uso diario.

    Los meses anteriores quedan cerrados y el mes en curso, abierto.
    """
    actual = cierres_service.periodo_actual()
    for (mes, codigo), ids in sorted(grupos.items()):
        resultado = cierres_service.crear_y_asignar(
            sesion,
            admin,
            cierres_service.DatosCierre(periodo=mes, codigo=codigo),
            cierres_service.FiltroCandidatos(codigo=codigo, periodo=mes),
            cierres_service.Seleccion(modo="ids", ids=ids),
            None,
            password,
        )
        if mes != actual:
            cierres_service.cerrar(sesion, admin, resultado.cierre.id, password)
    return len(grupos)


def preparar(
    fabrica: sessionmaker[Session], password: str, cantidad: int = CANTIDAD
) -> Resumen | None:
    """Prepara la demostración. Devuelve None si la base ya tenía usuarios."""
    hoy = reloj.hoy()
    with fabrica.begin() as sesion:
        if not base_vacia(sesion):
            return None
        sembrar_roles_permisos(sesion)
        _crear_usuarios(sesion, password)
        _crear_catalogos(sesion)
        registros = generar(sesion, cantidad, SEMILLA, hoy)
        analista = sesion.scalars(select(Usuario).order_by(Usuario.id)).first()
        assert analista is not None
        por_cerrar = _repartir(sesion, random.Random(SEMILLA), hoy, analista)
        _pedir_prima(sesion, analista)
    with fabrica() as sesion:
        admin = sesion.scalars(select(Usuario).where(Usuario.username == "demo.admin")).one()
        cierres = _cerrar_meses(sesion, admin, password, por_cerrar)
    return Resumen(registros, cierres)
