"""P22: cada acción de B13 la registra algún servicio y alguna prueba verifica su fila."""

import re
from pathlib import Path

from app.services.auditoria_service import ETIQUETAS_ACCION

RAIZ = Path(__file__).resolve().parents[2]


def _textos(carpeta: str, excluir: set[str]) -> str:
    return "\n".join(
        ruta.read_text(encoding="utf-8")
        for ruta in (RAIZ / carpeta).rglob("*.py")
        if ruta.name not in excluir
    )


def test_cada_accion_se_registra_en_el_codigo() -> None:
    codigo = _textos("app", {"auditoria_service.py"})
    faltan = [a for a in ETIQUETAS_ACCION if not re.search(rf"[\"']{a}[\"']", codigo)]
    assert not faltan, f"Acciones sin registrar en app/: {faltan}"


def test_cada_accion_tiene_una_prueba_de_su_fila() -> None:
    pruebas = _textos("tests", {Path(__file__).name})
    faltan = [a for a in ETIQUETAS_ACCION if a not in pruebas]
    assert not faltan, f"Acciones sin prueba de auditoría: {faltan}"
