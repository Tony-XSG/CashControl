"""Genera registros sintéticos para probar la pantalla Registros. Solo en desarrollo.

Uso: python -m scripts.datos_demo [--cantidad 2000] [--semilla 2026] [--reemplazar]

Todos los datos son inventados (asegurados, referencias y cuentas). Los movimientos
llevan hash_clave «DEMO-...» para poder borrarlos con --reemplazar. No genera auditoría.
"""

import argparse
import random
import sys
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import reloj
from app.config import obtener_configuracion
from app.models.catalogos import (
    CatDependency,
    CatLob,
    CatNextAction,
    CatOwner,
    CatReferenciaAdicional,
    CatStatus,
    CatStopper,
)
from app.models.comentarios import Comentario
from app.models.movimientos import Asignacion, Movimiento
from app.models.usuarios import Usuario

PREFIJO = "DEMO-"
NOMBRES = ("Ana", "Luis", "Marta", "Jorge", "Sofía", "Pedro", "Lucía", "Raúl", "Elena", "Iván")
APELLIDOS = ("Prueba", "Ficticio", "Ejemplo", "Demo", "Simulado", "Inventado", "Muestra")
EMPRESAS = ("Comercial Alfa", "Servicios Beta", "Grupo Gamma", "Transportes Delta", "Omega SA")
TIPOS_CUENTA = ("Checking", "Savings", "Concentration")
COMENTARIOS = (
    "Se solicitó soporte al cliente.",
    "Pendiente de identificar la póliza.",
    "Se envió correo al área comercial.",
    "En espera de respuesta del broker.",
    "Se revisó con contabilidad.",
)


def _ids(sesion: Session, modelo: type) -> list[int]:  # type: ignore[type-arg]
    return list(sesion.scalars(select(modelo.id).where(modelo.activo.is_(True))))


def _asegurado(r: random.Random) -> str:
    if r.random() < 0.3:
        return f"{r.choice(EMPRESAS)} {r.randint(1, 99)}"
    return f"{r.choice(NOMBRES)} {r.choice(APELLIDOS)} {r.randint(1, 999)}"


def _post_date(r: random.Random, hoy: date) -> date:
    """Más registros recientes que antiguos; cubre todas las bandas hasta 5 años."""
    limite = r.choice((45, 120, 400, 1200, 1800))
    return hoy - timedelta(days=r.randint(0, limite))


def borrar_demo(sesion: Session) -> int:
    """Borra los movimientos demo con sus asignaciones y comentarios."""
    movimientos = select(Movimiento.id).where(Movimiento.hash_clave.like(f"{PREFIJO}%"))
    asignaciones = select(Asignacion.id).where(Asignacion.movimiento_id.in_(movimientos))
    sesion.execute(delete(Comentario).where(Comentario.asignacion_id.in_(asignaciones)))
    sesion.execute(delete(Asignacion).where(Asignacion.movimiento_id.in_(movimientos)))
    resultado = sesion.execute(delete(Movimiento).where(Movimiento.hash_clave.like(f"{PREFIJO}%")))
    return resultado.rowcount or 0  # type: ignore[attr-defined]


def generar(sesion: Session, cantidad: int, semilla: int, hoy: date) -> int:
    """Crea movimientos hasta llegar a `cantidad` asignaciones. Devuelve las asignaciones."""
    r = random.Random(semilla)
    lobs = _ids(sesion, CatLob)
    referencias = _ids(sesion, CatReferenciaAdicional)
    statuses = _ids(sesion, CatStatus)
    stoppers, dependencies = _ids(sesion, CatStopper), _ids(sesion, CatDependency)
    owners, siguientes = _ids(sesion, CatOwner), _ids(sesion, CatNextAction)
    autor = sesion.scalar(select(Usuario.id).where(Usuario.activo.is_(True)).order_by(Usuario.id))
    if not lobs:
        raise ValueError("No hay LoB activas. Ejecuta antes scripts.sembrar_catalogos.")
    ahora = datetime.combine(hoy, time(12), tzinfo=UTC)
    creadas, numero = 0, 0
    pendientes: list[tuple[Asignacion, dict]] = []  # type: ignore[type-arg]
    while creadas < cantidad:
        numero += 1
        partes = 1 if r.random() < 0.9 else r.randint(2, 3)
        partes = min(partes, cantidad - creadas)
        montos = [r.randint(1_000, 5_000_000) for _ in range(partes)]
        post = _post_date(r, hoy)
        cuenta = r.randint(1000, 9999)
        movimiento = Movimiento(
            hash_clave=f"{PREFIJO}{semilla}-{numero:06d}",
            account=r.randint(1, 25),
            trc_number=f"TRC{r.randint(100000, 999999)}",
            account_number=f"000{cuenta}",
            account_type=r.choice(TIPOS_CUENTA),
            account_name=f"Cuenta demo {cuenta % 50}",
            post_date=post,
            reference=f"REF-DEMO-{numero:06d}",
            descripcion_banco=f"Depósito demo {r.choice(EMPRESAS)}",
            tipo_banco=r.choice(("ACH", "WIRE", "CHECK")),
            texto_banco=f"Texto de prueba {numero}",
            monto_original_centavos=sum(montos),
            por_confirmar=r.random() < 0.1,
            monto_confirmado=r.random() < 0.2,
            requiere_revision=r.random() < 0.05,
        )
        sesion.add(movimiento)
        for orden, monto in enumerate(montos, start=1):
            tipo = r.random()
            asignacion = Asignacion(
                movimiento=movimiento,
                orden=orden,
                monto_centavos=monto,
                insured=_asegurado(r),
                policy_number=f"POL-{r.randint(10000, 99999)}" if r.random() < 0.6 else None,
                es_prima=r.choice(("Prima", "No Prima", None)),
            )
            if tipo < 0.4:  # Applied
                asignacion.lob_id = r.choice(lobs)
                if referencias and r.random() < 0.8:
                    asignacion.referencia_adicional_id = r.choice(referencias)
                else:
                    asignacion.sin_comprobante = True
            elif tipo < 0.8:  # Unapplied
                asignacion.lob_id = r.choice(lobs)
            sesion.add(asignacion)
            es_applied = asignacion.referencia_adicional_id or asignacion.sin_comprobante
            if autor and statuses and not es_applied and r.random() < 0.5:
                dias = max(0, (hoy - post).days)
                fecha = ahora - timedelta(days=r.randint(0, dias), hours=r.randint(0, 11))
                pendientes.append(
                    (
                        asignacion,
                        dict(
                            status_id=r.choice(statuses),
                            stopper_id=r.choice(stoppers) if stoppers else None,
                            dependency_id=r.choice(dependencies) if dependencies else None,
                            owner_id=r.choice(owners) if owners else None,
                            next_action_id=r.choice(siguientes) if siguientes else None,
                            responsable_id=autor,
                            fecha_comentario=fecha,
                            fecha_objetivo=hoy + timedelta(days=r.randint(1, 30)),
                            comentario=r.choice(COMENTARIOS),
                        ),
                    )
                )
        creadas += partes
        if numero % 500 == 0:
            _comentarios(sesion, pendientes)
    _comentarios(sesion, pendientes)
    return creadas


def _comentarios(sesion: Session, pendientes: list[tuple[Asignacion, dict]]) -> None:  # type: ignore[type-arg]
    """Guarda las asignaciones y luego sus comentarios (necesitan el id)."""
    sesion.flush()
    sesion.add_all(Comentario(asignacion_id=a.id, **datos) for a, datos in pendientes)
    sesion.flush()
    pendientes.clear()


def main(argumentos: list[str] | None = None) -> int:
    """Punto de entrada. Devuelve el código de salida."""
    lector = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    lector.add_argument("--cantidad", type=int, default=2000, help="asignaciones a crear")
    lector.add_argument("--semilla", type=int, default=2026, help="semilla aleatoria")
    lector.add_argument("--reemplazar", action="store_true", help="borra antes los datos demo")
    opciones = lector.parse_args(argumentos)
    if obtener_configuracion().ENTORNO != "desarrollo":
        print("datos_demo solo corre con ENTORNO=desarrollo. No se hizo nada.", file=sys.stderr)
        return 2
    if not 1 <= opciones.cantidad <= 200_000:
        print("--cantidad debe estar entre 1 y 200000.", file=sys.stderr)
        return 1
    from app.db import FabricaSesion

    try:
        with FabricaSesion.begin() as sesion:
            existentes = sesion.scalar(
                select(Movimiento.id).where(Movimiento.hash_clave.like(f"{PREFIJO}%")).limit(1)
            )
            if existentes and not opciones.reemplazar:
                print("Ya hay datos demo. Usa --reemplazar para generarlos de nuevo.")
                return 1
            borrados = borrar_demo(sesion) if opciones.reemplazar else 0
            creadas = generar(sesion, opciones.cantidad, opciones.semilla, reloj.hoy())
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    if borrados:
        print(f"Movimientos demo borrados: {borrados}.")
    print(f"Asignaciones demo creadas: {creadas}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
