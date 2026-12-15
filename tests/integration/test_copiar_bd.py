"""scripts/copiar_bd.py y scripts/respaldar.py: copia en orden de dependencias con conteos."""

import os
import stat
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import reloj
from app.db import crear_motor, metadata
from app.models.comentarios import Comentario
from app.models.movimientos import Asignacion, Movimiento
from scripts import copiar_bd, respaldar
from tests.conftest import EN_POSTGRES, URL_POSTGRES
from tests.integration.edicion_comun import preparar
from tests.sinteticos import comentar, crear_movimiento


def _origen_con_datos(web) -> str:  # type: ignore[no-untyped-def]
    """La base del fixture web con catálogos, usuarios, movimientos y comentarios."""
    cat = preparar(web)
    with web.fabrica.begin() as s:
        mov = crear_movimiento(s, date(2026, 6, 2), [{"lob_id": cat["lob"][0]}, {}])
        comentar(s, mov.asignaciones[0], datetime(2026, 6, 3, tzinfo=UTC), cat["status"][0], 1)
    return web.fabrica.kw["bind"].url.render_as_string(hide_password=False)


@pytest.mark.solo_sqlite
def test_copia_sqlite_a_sqlite_con_conteos(web, tmp_path: Path) -> None:
    url_origen = _origen_con_datos(web)
    url_destino = f"sqlite:///{(tmp_path / 'destino.db').as_posix()}"
    destino = crear_motor(url_destino)
    metadata.create_all(destino)
    conteos = copiar_bd.copiar(crear_motor(url_origen), destino, avisar=lambda _: None)
    assert conteos["movimientos"] == 2 and conteos["asignaciones"] == 3
    assert conteos["comentarios"] == 1 and conteos["usuarios"] == 3
    with Session(destino) as s:
        m = s.scalars(select(Movimiento).order_by(Movimiento.id.desc())).first()
        assert len(m.asignaciones) == 2
        assert s.scalar(select(Comentario.fecha_comentario)).tzinfo is not None
    # Un destino con datos se rechaza.
    with pytest.raises(copiar_bd.ErrorCopia, match="no está vacío"):
        copiar_bd.copiar(crear_motor(url_origen), destino)


@pytest.mark.solo_sqlite
def test_destino_sin_tablas_se_rechaza(web, tmp_path: Path) -> None:
    url_origen = _origen_con_datos(web)
    destino = crear_motor(f"sqlite:///{(tmp_path / 'vacio.db').as_posix()}")
    with pytest.raises(copiar_bd.ErrorCopia, match="alembic upgrade head"):
        copiar_bd.copiar(crear_motor(url_origen), destino)


def test_main_misma_base_no_copia(capsys: pytest.CaptureFixture[str]) -> None:
    url = "sqlite:///misma.db"
    assert copiar_bd.main(["--origen", url, "--destino", url]) == 1
    assert "misma base" in capsys.readouterr().err


@pytest.mark.solo_sqlite
def test_respaldar_crea_archivo_privado_y_verificado(web, tmp_path: Path) -> None:
    url_origen = _origen_con_datos(web)
    reloj.fijar(datetime(2026, 6, 15, 15, tzinfo=UTC))
    archivos = respaldar.respaldar(url_origen, tmp_path / "respaldos", con_excel=True)
    db, excel = archivos
    assert db.name == "20260615_150000.db" and excel.suffix == ".xlsx"
    if os.name == "posix":
        assert stat.S_IMODE(db.stat().st_mode) == 0o600
    with Session(crear_motor(f"sqlite:///{db.as_posix()}")) as s:
        assert s.scalar(select(func.count()).select_from(Asignacion)) == 3


@pytest.mark.skipif(not EN_POSTGRES, reason="Solo con --db=postgres")
def test_copia_sqlite_a_postgresql_y_secuencias(tmp_path: Path) -> None:
    """Paso a producción: de SQLite a PostgreSQL; después se puede insertar sin choques."""
    url_origen = f"sqlite:///{(tmp_path / 'origen.db').as_posix()}"
    origen = crear_motor(url_origen)
    metadata.create_all(origen)
    with Session(origen) as s:
        for n in range(3):
            crear_movimiento(s, date(2026, 6, 1 + n), [{}])
        s.commit()
    destino = crear_motor(URL_POSTGRES)
    metadata.drop_all(destino)
    metadata.create_all(destino)
    try:
        conteos = copiar_bd.copiar(origen, destino, avisar=lambda _: None)
        assert conteos["movimientos"] == 3
        with Session(destino) as s:
            nuevo = crear_movimiento(s, date(2026, 6, 9), [{}])
            s.commit()
            assert nuevo.id == 4
    finally:
        metadata.drop_all(destino)


@pytest.mark.solo_sqlite
def test_respaldo_cifrado_y_descifrado(web, tmp_path: Path) -> None:
    """B10.17: con RESPALDO_CLAVE no queda ninguna copia sin cifrar."""
    url_origen = _origen_con_datos(web)
    reloj.fijar(datetime(2026, 6, 15, 15, tzinfo=UTC))
    clave = Fernet.generate_key().decode("ascii")
    carpeta = tmp_path / "respaldos"
    archivos = respaldar.respaldar(url_origen, carpeta, con_excel=True, clave=clave)
    assert [a.suffix for a in archivos] == [".cifrado", ".cifrado"]
    assert sorted(p.name for p in carpeta.iterdir()) == sorted(a.name for a in archivos)
    cifrado = archivos[0]
    assert not cifrado.read_bytes().startswith(b"SQLite format 3")
    if os.name == "posix":
        assert stat.S_IMODE(cifrado.stat().st_mode) == 0o600
    with pytest.raises(copiar_bd.ErrorCopia, match="no corresponde"):
        respaldar.descifrar_archivo(cifrado, Fernet.generate_key().decode("ascii"))
    db = respaldar.descifrar_archivo(cifrado, clave)
    assert db.name == "20260615_150000.db"
    with Session(crear_motor(f"sqlite:///{db.as_posix()}")) as s:
        assert s.scalar(select(func.count()).select_from(Asignacion)) == 3


def test_respaldo_clave_invalida_no_copia(tmp_path: Path) -> None:
    with pytest.raises(copiar_bd.ErrorCopia, match="no es válida"):
        respaldar.respaldar("sqlite:///x.db", tmp_path / "r", clave="corta")
    assert not (tmp_path / "r").exists()


def test_respaldo_en_produccion_exige_clave(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    falsa = SimpleNamespace(RESPALDO_CLAVE="", es_produccion=True, DATABASE_URL="sqlite:///x.db")
    monkeypatch.setattr(respaldar, "obtener_configuracion", lambda: falsa)
    assert respaldar.main(["--directorio", str(tmp_path / "r")]) == 1
    assert "RESPALDO_CLAVE" in capsys.readouterr().err
    assert not (tmp_path / "r").exists()
