"""Logs de aplicación (B10.11): sin cuerpos de petición ni datos bancarios completos."""

import re
from pathlib import Path

from app.logs import enmascarar_cuenta

RAIZ_APP = Path(__file__).resolve().parents[2] / "app"
LLAMADA_LOG = re.compile(r"\blog(?:ger)?\.(?:debug|info|warning|error|exception|critical)\((.*)")
PROHIBIDO = re.compile(r"body|form\(|password|token|account_number|query", re.IGNORECASE)


def test_enmascarar_cuenta_deja_los_ultimos_4() -> None:
    assert enmascarar_cuenta("40128001287014") == "****7014"
    assert enmascarar_cuenta("") == ""
    assert enmascarar_cuenta(None) == ""


def test_ningun_log_registra_cuerpos_ni_secretos() -> None:
    hallazgos = []
    for ruta in RAIZ_APP.rglob("*.py"):
        for numero, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), 1):
            coincidencia = LLAMADA_LOG.search(linea)
            if coincidencia and PROHIBIDO.search(coincidencia.group(1)):
                hallazgos.append(f"{ruta.name}:{numero}")
    assert not hallazgos, hallazgos
