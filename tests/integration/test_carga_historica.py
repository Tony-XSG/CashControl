"""Carga histórica (B11.3) con archivos inventados: P03 a P06 y P14 en pequeño."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import reloj
from app.models.auditoria import Auditoria
from app.models.cargas import Carga, CargaRechazo
from app.models.catalogos import CatLob
from app.models.comentarios import Comentario
from app.models.movimientos import Asignacion, Movimiento
from app.models.usuarios import Bloqueo, Usuario
from app.services import cargas_service
from app.services.auth_service import Cliente
from app.services.cargas_service import Confirmacion, ErrorCarga
from app.services.usuarios_service import ErrorValidacion
from tests.conftest import PASSWORD_PRUEBA
from tests.sinteticos import sembrar_catalogos_prueba
from tests.sinteticos_cc import escribir_cc, fila_cc, libro_basico

CLIENTE = Cliente(ip="127.0.0.1", user_agent="pruebas")


@pytest.fixture
def base(web) -> dict:  # type: ignore[no-untyped-def]
    """Base con roles, usuarios de prueba y catálogos inventados."""
    reloj.fijar(datetime(2026, 6, 15, 15, tzinfo=UTC))
    with web.fabrica.begin() as s:
        sembrar_catalogos_prueba(s)
    return {"web": web}


def _admin(s: Session) -> Usuario:
    return s.scalar(select(Usuario).where(Usuario.username == "u.admin_bancos"))  # type: ignore[return-value]


def _previa(s: Session, ruta: Path, modo: str = "agregar") -> Carga:
    resultado = cargas_service.previa_historica(
        s, _admin(s), ruta.name, ruta.read_bytes(), modo, CLIENTE
    )
    return resultado.carga


def _confirmar(s: Session, carga: Carga, **datos) -> Carga:  # type: ignore[no-untyped-def]
    return cargas_service.confirmar(s, carga, _admin(s), Confirmacion(**datos), CLIENTE)


def _contar(s: Session, modelo) -> int:  # type: ignore[no-untyped-def]
    return s.scalar(select(func.count()).select_from(modelo)) or 0


def _acciones(s: Session, accion: str) -> int:
    return (
        s.scalar(select(func.count()).select_from(Auditoria).where(Auditoria.accion == accion)) or 0
    )


def test_previa_no_guarda_movimientos(base, tmp_path: Path) -> None:
    ruta = libro_basico(tmp_path / "guia.xlsx")
    with base["web"].fabrica() as s:
        carga = _previa(s, ruta)
        assert carga.estado == "previa"
        assert carga.filas_leidas == 10 and carga.filas_rechazadas == 0
        assert carga.movs_nuevos == 7 and carga.asignaciones_creadas == 10
        assert _contar(s, Movimiento) == 0
        assert Path(carga.ruta_temporal).exists()
        assert _acciones(s, "CARGA_PREVIA") == 1


def test_confirmar_reconstruye_movimientos(base, tmp_path: Path) -> None:
    ruta = libro_basico(tmp_path / "guia.xlsx")
    with base["web"].fabrica() as s:
        carga = _confirmar(s, _previa(s, ruta))
        assert carga.estado == "confirmada" and carga.ruta_temporal is None
        assert _contar(s, Movimiento) == 7 and _contar(s, Asignacion) == 10
        grupos = s.scalars(select(Movimiento).where(Movimiento.reference.like("REF-G%"))).all()
        por_ref = {m.reference: m for m in grupos}
        g1, g2 = por_ref["REF-G1"], por_ref["REF-G2"]
        assert g1.monto_original_centavos == 30_000 and len(g1.asignaciones) == 3
        assert g1.requiere_revision is False
        assert g2.requiere_revision is True
        assert g2.nota_revision == "Descuadre al importar: original 1,000.00, partes 990.00"
        suelto = s.scalar(select(Movimiento).where(Movimiento.legacy_id == 2))
        assert suelto.reference == "12345"
        assert suelto.monto_confirmado and suelto.correo_confirmacion_asunto == "RE: pago 2"
        assert suelto.asignaciones[0].sin_comprobante is True
        tres = s.scalar(select(Movimiento).where(Movimiento.legacy_id == 3))
        assert tres.por_confirmar and tres.monto_original_centavos == -5_000
        assert tres.asignaciones[0].es_prima == "No Prima"
        assert tres.account == 1234
        # LoB desconocida: se importa vacía; el comentario usa el status del catálogo.
        nueve = s.scalar(select(Movimiento).where(Movimiento.legacy_id == 9))
        assert nueve.asignaciones[0].lob_id is None
        comentarios = s.scalars(select(Comentario)).all()
        assert len(comentarios) == 1
        assert comentarios[0].comentario == "Se pidió soporte"
        assert comentarios[0].responsable_id == _admin(s).id
        assert comentarios[0].fecha_objetivo.isoformat() == "2026-02-01"
        assert _acciones(s, "CARGA_HISTORICA_CONFIRMADA") == 1
        motivos = [r.motivo for r in s.scalars(select(CargaRechazo))]
        assert any("desconocido" in m for m in motivos)
        assert any("Comentario sin Status" in m for m in motivos)
        assert any("Descuadre" in m for m in motivos)


def test_crear_valores_nuevos(base, tmp_path: Path) -> None:
    ruta = libro_basico(tmp_path / "guia.xlsx")
    with base["web"].fabrica() as s:
        _confirmar(s, _previa(s, ruta), crear_valores=True)
        nueva = s.scalar(select(CatLob).where(CatLob.valor == "LOB QUE NO EXISTE"))
        assert nueva is not None
        nueve = s.scalar(select(Movimiento).where(Movimiento.legacy_id == 9))
        assert nueve.asignaciones[0].lob_id == nueva.id
        assert _acciones(s, "CATALOGO_CREAR") == 1


def test_p05_reimportar_en_modo_agregar_no_crea_nada(base, tmp_path: Path) -> None:
    ruta = libro_basico(tmp_path / "guia.xlsx")
    with base["web"].fabrica() as s:
        _confirmar(s, _previa(s, ruta))
        segunda = _previa(s, ruta)
        assert segunda.movs_nuevos == 0
        assert segunda.movs_omitidos_exactos == 7
        _confirmar(s, segunda)
        assert _contar(s, Movimiento) == 7


def test_cancelar_borra_el_temporal(base, tmp_path: Path) -> None:
    ruta = libro_basico(tmp_path / "guia.xlsx")
    with base["web"].fabrica() as s:
        carga = _previa(s, ruta)
        temporal = Path(carga.ruta_temporal)
        cargas_service.cancelar(s, carga, _admin(s), CLIENTE)
        assert carga.estado == "cancelada" and not temporal.exists()
        assert _acciones(s, "CARGA_CANCELADA") == 1
        with pytest.raises(ErrorCarga):
            _confirmar(s, carga)


def test_previa_caduca_a_los_30_minutos(base, tmp_path: Path) -> None:
    ruta = libro_basico(tmp_path / "guia.xlsx")
    with base["web"].fabrica() as s:
        carga = _previa(s, ruta)
        temporal = Path(carga.ruta_temporal)
        reloj.fijar(datetime(2026, 6, 15, 15, 31, tzinfo=UTC))
        with pytest.raises(ErrorCarga, match="caducó"):
            _confirmar(s, carga)
        assert carga.estado == "expirada" and not temporal.exists()
        assert _contar(s, Movimiento) == 0


def test_expirar_previas_al_abrir_cargas(base, tmp_path: Path) -> None:
    ruta = libro_basico(tmp_path / "guia.xlsx")
    with base["web"].fabrica() as s:
        carga = _previa(s, ruta)
        reloj.fijar(datetime(2026, 6, 15, 15, 29, tzinfo=UTC))
        assert cargas_service.expirar_previas(s) == 0
        reloj.fijar(datetime(2026, 6, 15, 16, 0, tzinfo=UTC))
        assert cargas_service.expirar_previas(s) == 1
        s.refresh(carga)
        assert carga.estado == "expirada"


def test_p06_reemplazar_exige_palabra_y_contrasena(base, tmp_path: Path) -> None:
    ruta = libro_basico(tmp_path / "guia.xlsx")
    with base["web"].fabrica() as s:
        _confirmar(s, _previa(s, ruta))
        carga = _previa(s, ruta, "reemplazar")
        assert carga.movs_nuevos == 7
        with pytest.raises(ErrorValidacion):
            _confirmar(s, carga, password=PASSWORD_PRUEBA, palabra="reemplazar")
        with pytest.raises(ErrorValidacion):
            _confirmar(s, carga, password="otra-contrasena-1", palabra="REEMPLAZAR")
        assert carga.estado == "previa"
        assert _contar(s, Movimiento) == 7


def test_p06_reemplazar_respalda_rehace_y_conserva_auditoria(
    base, tmp_path: Path, directorio_datos: Path
) -> None:
    ruta = libro_basico(tmp_path / "guia.xlsx")
    otra = escribir_cc(tmp_path / "otra.xlsx", [fila_cc(ID=50, Amount=1, Reference="SOLO")])
    with base["web"].fabrica() as s:
        _confirmar(s, _previa(s, ruta))
        auditoria_antes = _contar(s, Auditoria)
        carga = _previa(s, otra, "reemplazar")
        _confirmar(s, carga, password=PASSWORD_PRUEBA, palabra="REEMPLAZAR")
        assert _contar(s, Movimiento) == 1 and _contar(s, Asignacion) == 1
        assert _contar(s, Comentario) == 0
        assert _contar(s, Auditoria) > auditoria_antes
        respaldos = list((directorio_datos / "respaldos").glob("*.xlsx"))
        assert len(respaldos) == 1
        assert len(respaldos[0].stem) == 15  # AAAAMMDD_HHMMSS
        fila = s.scalar(
            select(Auditoria)
            .where(Auditoria.accion == "CARGA_HISTORICA_CONFIRMADA")
            .order_by(Auditoria.id.desc())
        )
        assert respaldos[0].name in (fila.despues or "")


def test_reemplazar_aborta_si_falla_el_respaldo(base, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from app.exporters import excel_cc

    ruta = libro_basico(tmp_path / "guia.xlsx")
    with base["web"].fabrica() as s:
        _confirmar(s, _previa(s, ruta))
        carga = _previa(s, ruta, "reemplazar")

        def falla(*_a, **_k):  # type: ignore[no-untyped-def]
            raise OSError("disco lleno")

        monkeypatch.setattr(excel_cc, "respaldar", falla)
        with pytest.raises(ErrorCarga, match="respaldo"):
            _confirmar(s, carga, password=PASSWORD_PRUEBA, palabra="REEMPLAZAR")
        assert _contar(s, Movimiento) == 7
        s.refresh(carga)
        assert carga.estado == "fallida"


def test_p14_falla_en_el_segundo_lote_no_deja_nada(base, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    filas = [fila_cc(ID=i, Amount=i, Reference=f"R-{i}") for i in range(1, 1501)]
    ruta = escribir_cc(tmp_path / "grande.xlsx", filas)
    original = cargas_service.insertar_lote
    llamadas = {"n": 0}

    def con_falla(*args, **kwargs):  # type: ignore[no-untyped-def]
        llamadas["n"] += 1
        if llamadas["n"] == 2:
            raise RuntimeError("falla simulada en el segundo lote")
        return original(*args, **kwargs)

    monkeypatch.setattr(cargas_service, "insertar_lote", con_falla)
    with base["web"].fabrica() as s:
        carga = _previa(s, ruta)
        assert carga.movs_nuevos == 1500
        with pytest.raises(RuntimeError):
            _confirmar(s, carga)
        assert llamadas["n"] == 2
        assert _contar(s, Movimiento) == 0 and _contar(s, Asignacion) == 0
        assert _acciones(s, "CARGA_HISTORICA_CONFIRMADA") == 0
        s.refresh(carga)
        assert carga.estado == "fallida"
        assert _contar(s, Bloqueo) == 0


def test_bloqueo_impide_confirmar_dos_a_la_vez(base, tmp_path: Path) -> None:
    ruta = libro_basico(tmp_path / "guia.xlsx")
    with base["web"].fabrica() as s:
        carga = _previa(s, ruta)
        otro = s.scalar(select(Usuario).where(Usuario.username == "u.analista"))
        cargas_service.tomar_bloqueo(s, otro.id)
        with pytest.raises(ErrorCarga, match="otra carga"):
            _confirmar(s, carga)
        assert _contar(s, Movimiento) == 0
        # El bloqueo caduca a los 10 minutos.
        reloj.fijar(datetime(2026, 6, 15, 15, 11, tzinfo=UTC))
        cargas_service.tomar_bloqueo(s, otro.id)
        cargas_service.liberar_bloqueo(s, otro.id)
        assert _contar(s, Bloqueo) == 0


def test_filas_rechazadas_y_csv(base, tmp_path: Path) -> None:
    filas = [
        fila_cc(ID=1, Amount="abc"),
        fila_cc(ID=2, **{"Post Date": "31-12-2025"}),
        fila_cc(ID=3, **{"Post Date": "2026-12-31"}),
        fila_cc(ID=4, Amount="=1+1", Reference="=HYPERLINK(1)"),
        fila_cc(ID=5, **{"Post Date": "15/01/2026"}, Reference="ok"),
    ]
    ruta = escribir_cc(tmp_path / "malo.xlsx", filas)
    with base["web"].fabrica() as s:
        carga = _previa(s, ruta)
        assert carga.filas_leidas == 5 and carga.filas_rechazadas == 4
        assert carga.movs_nuevos == 1
        csv = cargas_service.rechazos_csv(s, carga)
        assert csv.splitlines()[0] == "fila_archivo,campo,gravedad,motivo"
        assert "Importe no numérico" in csv
        assert "posterior a hoy" in csv
        assert "\n=" not in csv and ",=" not in csv


def test_fecha_hoy_menos_un_dia_es_valida(base, tmp_path: Path) -> None:
    ayer = (reloj.hoy() - timedelta(days=1)).isoformat()
    ruta = escribir_cc(tmp_path / "ayer.xlsx", [fila_cc(**{"Post Date": ayer})])
    with base["web"].fabrica() as s:
        assert _previa(s, ruta).movs_nuevos == 1


def test_p21_export_y_reimportacion_sintetica(base, tmp_path: Path) -> None:
    from app.exporters import excel_cc

    ruta = libro_basico(tmp_path / "guia.xlsx")
    exportado = tmp_path / "export.xlsx"
    with base["web"].fabrica() as s:
        _confirmar(s, _previa(s, ruta))
        antes = (_contar(s, Movimiento), _contar(s, Asignacion), _contar(s, Comentario))
        suma = s.scalar(select(func.sum(Asignacion.monto_centavos)))
        assert excel_cc.exportar(s, exportado) == 10
        carga = _previa(s, exportado, "reemplazar")
        _confirmar(s, carga, password=PASSWORD_PRUEBA, palabra="REEMPLAZAR")
        assert (_contar(s, Movimiento), _contar(s, Asignacion), _contar(s, Comentario)) == antes
        assert s.scalar(select(func.sum(Asignacion.monto_centavos))) == suma
        revision = s.scalars(select(Movimiento).where(Movimiento.requiere_revision.is_(True))).all()
        assert len(revision) == 1


def test_historial_no_mezcla_auditoria_de_un_id_reutilizado(base, tmp_path: Path) -> None:
    from app.services.movimientos_service import historial

    ruta = libro_basico(tmp_path / "guia.xlsx")
    with base["web"].fabrica() as s:
        _confirmar(s, _previa(s, ruta))
        movimiento = s.scalar(select(Movimiento).order_by(Movimiento.id))
        s.add(Auditoria(accion="MOV_EDITAR", movimiento_id=movimiento.id, username="u.x"))
        s.commit()
        assert len(historial(s, movimiento)) == 1
        reloj.fijar(datetime(2026, 6, 15, 15, 5, tzinfo=UTC))
        carga = _previa(s, ruta, "reemplazar")
        _confirmar(s, carga, password=PASSWORD_PRUEBA, palabra="REEMPLAZAR")
        nuevo = s.get(Movimiento, movimiento.id) or s.scalar(
            select(Movimiento).order_by(Movimiento.id)
        )
        assert historial(s, nuevo) == []
