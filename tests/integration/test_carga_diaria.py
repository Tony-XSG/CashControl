"""Carga diaria (B11.2): P07 a P13 con archivos inventados de Tesorería."""

import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import reloj
from app.models.auditoria import Auditoria
from app.models.cargas import Carga
from app.models.movimientos import Asignacion, Movimiento
from app.models.usuarios import Bloqueo, Usuario
from app.services import cargas_service
from app.services.auth_service import Cliente
from app.services.cargas_service import Confirmacion, ErrorCarga
from tests.sinteticos_cc import escribir_cc

CLIENTE = Cliente(ip="127.0.0.1", user_agent="pruebas")
BANCO = (
    "Account",
    "TRC Number",
    "Account Number",
    "Account Type",
    "Account Name",
    "Post Date",
    "Reference",
    "Amount",
    "Description",
    "Type",
    "Text",
)
SIN_TEXTOS = (
    "Account",
    "TRC Number",
    "Account Number",
    "Account Type",
    "Account Name",
    "Post Date",
    "Amount",
)
INICIO = date(2026, 5, 1)


def fila_banco(n: int, **valores) -> dict:  # type: ignore[no-untyped-def]
    """Fila de banco inventada y distinta para cada n."""
    base = {
        "Account": 1234,
        "TRC Number": f"TRC{n:05d}",
        "Account Number": "9876541234",
        "Account Type": "Checking",
        "Account Name": "Cuenta inventada",
        "Post Date": INICIO + timedelta(days=n % 30),
        "Reference": f"REF-{n:05d}",
        "Amount": 1000 + n,
        "Description": f"DEPOSITO {n}",
        "Type": "ACH",
        "Text": None,
    }
    base.update(valores)
    return base


def archivo(ruta: Path, filas: list[dict], columnas: tuple[str, ...] = BANCO) -> Path:  # type: ignore[type-arg]
    return escribir_cc(ruta, filas, columnas=columnas, total=False, hoja="Tesoreria")


@pytest.fixture
def s(web):  # type: ignore[no-untyped-def]
    reloj.fijar(datetime(2026, 6, 15, 15, tzinfo=UTC))
    with web.fabrica() as sesion:
        yield sesion


def _admin(s: Session) -> Usuario:
    return s.scalar(select(Usuario).where(Usuario.username == "u.admin_bancos"))  # type: ignore[return-value]


def _previa(s: Session, ruta: Path) -> Carga:
    return cargas_service.previa_diaria(s, _admin(s), ruta.name, ruta.read_bytes(), CLIENTE).carga


def _confirmar(s: Session, carga: Carga) -> Carga:
    return cargas_service.confirmar(s, carga, _admin(s), Confirmacion(), CLIENTE)


def _cargar(s: Session, ruta: Path) -> Carga:
    carga = _previa(s, ruta)
    return _confirmar(s, carga)


def _movimientos(s: Session) -> int:
    return s.scalar(select(func.count()).select_from(Movimiento)) or 0


def test_p07_vista_previa_y_confirmacion(s: Session, tmp_path: Path) -> None:
    existentes = [fila_banco(n) for n in range(1, 21)]
    _cargar(s, archivo(tmp_path / "dia1.xlsx", existentes))
    assert _movimientos(s) == 20
    nuevas = [fila_banco(n) for n in range(21, 25)]
    tardia = fila_banco(99, **{"Post Date": INICIO - timedelta(days=10)})  # Anterior a todas.
    invalida = fila_banco(100, **{"Post Date": "2026-13-45"})
    ruta = archivo(
        tmp_path / "dia2.xlsx", [*existentes[:10], tardia, *existentes[10:], *nuevas, invalida]
    )
    carga = _previa(s, ruta)
    assert carga.filas_leidas == 26 and carga.filas_rechazadas == 1
    assert carga.movs_omitidos_exactos == 20 and carga.movs_omitidos_flexibles == 0
    assert carga.movs_nuevos == 5 and carga.asignaciones_creadas == 5
    assert _movimientos(s) == 20  # La vista previa no guarda.
    _confirmar(s, carga)
    assert carga.estado == "confirmada"
    assert _movimientos(s) == 25
    nuevos = s.scalars(select(Movimiento).where(Movimiento.carga_id == carga.id)).all()
    assert len(nuevos) == 5
    for m in nuevos:
        assert len(m.asignaciones) == 1
        a = m.asignaciones[0]
        assert a.monto_centavos == m.monto_original_centavos
        assert a.lob_id is None and a.referencia_adicional_id is None and not a.sin_comprobante
    assert min(m.post_date for m in nuevos) == INICIO - timedelta(days=10)
    acciones = s.scalar(select(func.count()).where(Auditoria.accion == "CARGA_DIARIA_CONFIRMADA"))
    assert acciones == 2


def test_p08_idempotencia(s: Session, tmp_path: Path) -> None:
    ruta = archivo(tmp_path / "dia.xlsx", [fila_banco(n) for n in range(1, 8)])
    _cargar(s, ruta)
    segunda = _previa(s, ruta)
    assert segunda.movs_nuevos == 0 and segunda.movs_omitidos_exactos == 7
    _confirmar(s, segunda)
    assert _movimientos(s) == 7


def test_p09_movimientos_identicos(s: Session, tmp_path: Path) -> None:
    igual = fila_banco(1)
    dos = archivo(tmp_path / "dos.xlsx", [igual, igual])
    _cargar(s, dos)
    claves = sorted(s.scalars(select(Movimiento.hash_clave)))
    assert len(claves) == 2
    assert {c.rsplit("-", 1)[1] for c in claves} == {"1", "2"}
    assert claves[0].rsplit("-", 1)[0] == claves[1].rsplit("-", 1)[0]
    assert _previa(s, archivo(tmp_path / "dos_otra_vez.xlsx", [igual, igual])).movs_nuevos == 0
    tres = _previa(s, archivo(tmp_path / "tres.xlsx", [igual, igual, igual]))
    assert tres.movs_nuevos == 1 and tres.movs_omitidos_exactos == 2


def test_p10_dato_del_banco_corregido(s: Session, tmp_path: Path) -> None:
    ruta = archivo(tmp_path / "dia.xlsx", [fila_banco(n) for n in range(1, 4)])
    _cargar(s, ruta)
    movimiento = s.scalar(select(Movimiento).order_by(Movimiento.id))
    movimiento.reference = "REFERENCIA CORREGIDA"  # Como lo haría el administrador (B8.5).
    s.commit()
    assert _previa(s, ruta).movs_nuevos == 0


def test_p10_otra_referencia_en_el_archivo_es_flexible(s: Session, tmp_path: Path) -> None:
    _cargar(s, archivo(tmp_path / "dia.xlsx", [fila_banco(n) for n in range(1, 4)]))
    cambiada = [fila_banco(1, Reference="OTRA REF"), fila_banco(2), fila_banco(3)]
    carga = _previa(s, archivo(tmp_path / "cambiada.xlsx", cambiada))
    assert carga.movs_nuevos == 0
    assert carga.movs_omitidos_flexibles == 1 and carga.movs_omitidos_exactos == 2


def test_p11_archivo_con_menos_columnas(s: Session, tmp_path: Path) -> None:
    filas = [fila_banco(n) for n in range(1, 11)]
    _cargar(s, archivo(tmp_path / "completo.xlsx", filas))
    carga = _previa(s, archivo(tmp_path / "reducido.xlsx", filas, SIN_TEXTOS))
    assert carga.movs_nuevos == 0
    assert carga.movs_omitidos_exactos + carga.movs_omitidos_flexibles == 10
    _confirmar(s, carga)
    assert _movimientos(s) == 10
    avisos = cargas_service.rechazos_csv(s, carga)
    assert "no trae la columna Reference" in avisos


def test_p11_cuenta_vacia_tambien_empareja(s: Session, tmp_path: Path) -> None:
    _cargar(s, archivo(tmp_path / "a.xlsx", [fila_banco(1)]))
    sin_cuenta = fila_banco(1, **{"Account Number": None, "Reference": "X"})
    assert _previa(s, archivo(tmp_path / "b.xlsx", [sin_cuenta])).movs_omitidos_flexibles == 1


def test_p12_eliminado_no_vuelve(s: Session, tmp_path: Path) -> None:
    ruta = archivo(tmp_path / "dia.xlsx", [fila_banco(n) for n in range(1, 4)])
    _cargar(s, ruta)
    movimiento = s.scalar(select(Movimiento).order_by(Movimiento.id))
    movimiento.eliminado = True
    s.commit()
    carga = _previa(s, ruta)
    assert carga.movs_nuevos == 0
    assert carga.movs_omitidos_eliminados == 1 and carga.movs_omitidos_exactos == 2


def test_p13_concurrencia(s: Session, tmp_path: Path) -> None:
    ruta = archivo(tmp_path / "dia.xlsx", [fila_banco(n) for n in range(1, 6)])
    primera = _previa(s, ruta)
    segunda = _previa(s, ruta)
    otro = s.scalar(select(Usuario).where(Usuario.username == "u.analista"))
    cargas_service.tomar_bloqueo(s, otro.id)  # Otra confirmación en curso.
    with pytest.raises(ErrorCarga, match="Hay otra carga en curso"):
        _confirmar(s, primera)
    assert _movimientos(s) == 0
    cargas_service.liberar_bloqueo(s, otro.id)
    _confirmar(s, primera)
    assert _movimientos(s) == 5
    # La segunda vista previa ya no coincide: no guarda ni duplica.
    with pytest.raises(ErrorCarga, match="no coinciden con la vista previa"):
        _confirmar(s, segunda)
    assert _movimientos(s) == 5
    assert s.scalar(select(func.count()).select_from(Bloqueo)) == 0


def test_columnas_de_trabajo_se_ignoran(s: Session, tmp_path: Path) -> None:
    columnas = (*BANCO, "LoB", "Insured", "Separación de cuentas", "Dias")
    filas = [fila_banco(1, LoB="Autos", Insured="Alguien", **{"Separación de cuentas": 5})]
    carga = _cargar(s, archivo(tmp_path / "trabajo.xlsx", filas, columnas))
    asignacion = s.scalar(select(Asignacion))
    assert asignacion.lob_id is None and asignacion.insured is None
    csv = cargas_service.rechazos_csv(s, carga)
    assert "Columna de trabajo ignorada" in csv and "lob" in csv.lower()
    assert "dias" not in csv.lower()


def test_flujo_web_diaria(web, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    reloj.fijar(datetime(2026, 6, 15, 15, tzinfo=UTC))
    admin = web.con_sesion("admin_bancos")
    assert "Carga diaria" in admin.get("/cargas").text
    ruta = archivo(tmp_path / "dia.xlsx", [fila_banco(n) for n in range(1, 4)])

    def subir():  # type: ignore[no-untyped-def]
        return admin.post(
            "/cargas/diaria",
            data={"csrf_token": web.token_sesion(admin)},
            files={"archivo": (ruta.name, ruta.read_bytes(), "application/octet-stream")},
        )

    previa = subir()
    assert previa.status_code == 200 and "Carga diaria" in previa.text
    assert "Crear valores nuevos" not in previa.text and "REEMPLAZAR" not in previa.text
    carga_id = re.search(r'action="/cargas/diaria/(\d+)/confirmar"', previa.text).group(1)
    respuesta = admin.post(
        f"/cargas/diaria/{carga_id}/confirmar", data={"csrf_token": web.csrf_de(previa.text)}
    )
    assert respuesta.status_code == 303
    assert respuesta.headers["location"] == f"/cargas/diaria/{carga_id}"
    otra = subir()
    assert re.search(r"<dt>Movimientos nuevos</dt><dd>0</dd>", otra.text)
    assert admin.get(f"/cargas/historica/{carga_id}").status_code == 404
    assert web.con_sesion("analista").post("/cargas/diaria").status_code == 403
