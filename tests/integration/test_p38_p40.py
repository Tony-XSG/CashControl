"""Cambio 1, CR-5: P38 (portabilidad) y P40 (regresión).

P38: todo el flujo del cierre corre en SQLite y en PostgreSQL (esta prueba también se ejecuta
con --db=postgres) y ningún UPDATE lleva una subconsulta sobre la misma tabla (MySQL no lo
permite). Se revisa el SQL real que llega a la base.

P40: ninguna prueba de aceptación P01 a P39 se quedó sin prueba automática.
Todos los datos son inventados.
"""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import event, func, select

from app.models.catalogos import CatReferenciaAdicional
from app.models.movimientos import Asignacion
from app.services import cierres_service, conciliacion_service, referencia_service
from app.services.cierres_service import DatosCierre, FiltroCandidatos, Seleccion
from tests.conftest import PASSWORD_PRUEBA
from tests.integration.edicion_comun import usuario
from tests.integration.test_cierres_servicio import PERIODO, preparar_lineas

MOTIVO = "Se asignaron por error al cierre equivocado."
_TABLA_UPDATE = re.compile(r"^\s*UPDATE\s+\"?(\w+)\"?", re.IGNORECASE)


@contextmanager
def _capturar_updates(web) -> Iterator[list[str]]:  # type: ignore[no-untyped-def]
    motor = web.fabrica.kw["bind"]
    sentencias: list[str] = []

    def guardar(_conexion, _cursor, sql, *_args) -> None:  # type: ignore[no-untyped-def]
        if _TABLA_UPDATE.match(sql):
            sentencias.append(sql)

    event.listen(motor, "before_cursor_execute", guardar)
    try:
        yield sentencias
    finally:
        event.remove(motor, "before_cursor_execute", guardar)


def test_p38_flujo_del_cierre_sin_update_con_subconsulta(web) -> None:
    cat = preparar_lineas(web, cpe=30, otra=5)
    with _capturar_updates(web) as updates, web.fabrica() as s:
        admin = usuario(s, "admin_bancos")
        filtro = FiltroCandidatos(codigo="CPE", periodo=PERIODO)
        cierre = cierres_service.crear_y_asignar(
            s,
            admin,
            DatosCierre(periodo=PERIODO, codigo="CPE"),
            filtro,
            Seleccion("todo", cat["cpe"][:10]),
            None,
            PASSWORD_PRUEBA,
        ).cierre.id
        cierres_service.agregar(
            s, admin, cierre, filtro, Seleccion("ids", cat["cpe"][:5]), None, PASSWORD_PRUEBA
        )
        cierres_service.quitar(s, admin, cierre, cat["cpe"][:2], MOTIVO, PASSWORD_PRUEBA)
        referencia_service.cambiar_referencia(
            s, cat["cpe"][0], cierre, False, PASSWORD_PRUEBA, None, admin
        )
        s.commit()
        cierres_service.cerrar(s, admin, cierre, PASSWORD_PRUEBA)
        cierres_service.reabrir(s, admin, cierre, MOTIVO, PASSWORD_PRUEBA)
        # Conciliación por lista sobre otro cierre nuevo, pasando un monto de PAR a CPE.
        a_par = s.get_one(Asignacion, cat["par"][0])
        lista = f"{a_par.movimiento.post_date:%d/%m/%Y}\t{a_par.monto_centavos / 100:.2f}"
        filas = conciliacion_service.buscar(s, conciliacion_service.leer_lista(lista), "CPE")
        decision = next(v for v, _ in filas[0].decisiones if v.startswith("p:"))
        conciliacion_service.conciliar(
            s,
            admin,
            DatosCierre(periodo=PERIODO, codigo="CPE"),
            None,
            lista,
            {1: decision},
            None,
            PASSWORD_PRUEBA,
        )

    assert updates, "El flujo debió ejecutar UPDATE"
    for sql in updates:
        tabla = _TABLA_UPDATE.match(sql).group(1)  # type: ignore[union-attr]
        assert "SELECT" not in sql.upper(), f"UPDATE con subconsulta sobre {tabla}: {sql}"
    with web.fabrica() as s:
        asignadas = s.scalar(
            select(func.count()).where(Asignacion.referencia_adicional_id.is_not(None))
        )
        cierres = s.scalar(select(func.count()).where(CatReferenciaAdicional.origen == "cierre"))
    assert cierres == 2 and asignadas > 0


def test_p40_cada_prueba_de_aceptacion_tiene_su_prueba() -> None:
    raiz = Path(__file__).resolve().parents[1]
    propio = Path(__file__).resolve()
    texto = "\n".join(
        p.read_text(encoding="utf-8") for p in raiz.rglob("test_*.py") if p.resolve() != propio
    )
    faltan = [
        f"P{n:02d}"
        for n in range(1, 40)
        if n != 38 and not re.search(rf"(?<![A-Za-z0-9])[Pp]{n:02d}(?![0-9])", texto)
    ]
    assert faltan == []
