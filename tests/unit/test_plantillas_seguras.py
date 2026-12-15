"""B10.7 y B10.12: autoescape activo, filtro safe solo en el correo y sin CORS."""

import re
from pathlib import Path

from app.main import crear_aplicacion
from app.plantillas import plantillas

RAIZ = Path(__file__).resolve().parents[2]
SOLO_CORREO = {"registros/_confirmacion.html"}


def test_autoescape_activo() -> None:
    assert plantillas.env.from_string("{{ x }}").render(x="<b>") == "&lt;b&gt;"


def test_filtro_safe_solo_en_la_plantilla_del_correo() -> None:
    carpeta = RAIZ / "app" / "templates"
    usan_safe = {
        ruta.relative_to(carpeta).as_posix()
        for ruta in carpeta.rglob("*.html")
        if re.search(r"\|\s*safe\b|Markup\(", ruta.read_text(encoding="utf-8"))
    }
    assert usan_safe <= SOLO_CORREO, usan_safe - SOLO_CORREO


def test_sin_cors() -> None:
    nombres = {m.cls.__name__ for m in crear_aplicacion().user_middleware}
    assert "CORSMiddleware" not in nombres
    assert "TrustedHostMiddleware" in nombres
