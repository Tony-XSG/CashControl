"""Pruebas de la configuración."""

import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest

from app.config import SECRET_KEY_EJEMPLO, Configuracion, obtener_configuracion

RAIZ_PROYECTO = Path(__file__).resolve().parents[2]


def _configuracion(**valores: object) -> Configuracion:
    """Crea una configuración sin leer el archivo .env."""
    return Configuracion(_env_file=None, **valores)


def test_valores_por_defecto() -> None:
    """Los valores por defecto son los de la especificación."""
    config = _configuracion(SECRET_KEY=secrets.token_urlsafe(32))
    assert config.DIAS_COMENTARIO_OBLIGATORIO == 30
    assert config.DIAS_SEGUIMIENTO_MAX == 30
    assert config.SESION_INACTIVIDAD_MIN == 30
    assert config.MAX_UPLOAD_MB == 25


def test_allowed_hosts_separados_por_comas(monkeypatch: pytest.MonkeyPatch) -> None:
    """ALLOWED_HOSTS acepta una lista separada por comas."""
    monkeypatch.setenv("ALLOWED_HOSTS", "cash.ejemplo.com, localhost")
    config = _configuracion(SECRET_KEY=secrets.token_urlsafe(32))
    assert config.ALLOWED_HOSTS == ["cash.ejemplo.com", "localhost"]


def test_zona_horaria_invalida_se_rechaza() -> None:
    """Una zona horaria inexistente se rechaza."""
    with pytest.raises(ValueError, match="zona horaria desconocida"):
        _configuracion(SECRET_KEY=secrets.token_urlsafe(32), APP_TIMEZONE="Marte/Olimpo")


def test_secret_key_corta_se_rechaza() -> None:
    """SECRET_KEY con menos de 32 caracteres se rechaza."""
    with pytest.raises(ValueError, match="al menos 32"):
        _configuracion(SECRET_KEY="corta")


@pytest.mark.parametrize("llave", ["", "   ", SECRET_KEY_EJEMPLO])
def test_produccion_rechaza_secret_key_vacia_o_de_ejemplo(
    llave: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """En producción no se arranca con SECRET_KEY vacía o de ejemplo."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ENTORNO", "produccion")
    monkeypatch.setenv("SECRET_KEY", llave)
    obtener_configuracion.cache_clear()
    try:
        with pytest.raises(SystemExit) as salida:
            obtener_configuracion()
        assert "SECRET_KEY" in str(salida.value)
    finally:
        obtener_configuracion.cache_clear()


def test_produccion_con_llave_valida_arranca() -> None:
    """En producción, una llave aleatoria válida se acepta."""
    config = _configuracion(ENTORNO="produccion", SECRET_KEY=secrets.token_urlsafe(32))
    assert config.es_produccion


def test_aplicacion_se_niega_a_arrancar_en_produccion_sin_secret_key(tmp_path: Path) -> None:
    """Importar app.main en producción sin SECRET_KEY termina con un mensaje claro."""
    entorno = {**os.environ, "ENTORNO": "produccion", "SECRET_KEY": ""}
    entorno["PYTHONPATH"] = str(RAIZ_PROYECTO)
    entorno["PYTHONIOENCODING"] = "utf-8"
    resultado = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=tmp_path,
        env=entorno,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert resultado.returncode != 0
    assert "La aplicación no puede arrancar" in resultado.stderr
    assert "SECRET_KEY: es obligatoria" in resultado.stderr


def test_pruebas_no_dependen_del_env_local() -> None:
    """conftest fija todas las variables: un .env local no cambia las pruebas."""
    campos = set(Configuracion.model_fields)
    assert campos <= set(os.environ), campos - set(os.environ)
