"""Configuración común de pytest.

Fija variables de entorno seguras antes de importar la aplicación, para que las
pruebas nunca usen el archivo .env ni la base data/app.db de la persona.
"""

import os
import secrets
import tempfile
from pathlib import Path

_DIRECTORIO_PRUEBAS = Path(tempfile.mkdtemp(prefix="cash_pruebas_"))

os.environ["ENTORNO"] = "desarrollo"
os.environ["SECRET_KEY"] = secrets.token_urlsafe(32)
os.environ["DATABASE_URL"] = f"sqlite:///{(_DIRECTORIO_PRUEBAS / 'pruebas.db').as_posix()}"

# TODO fase 2: opción --db=postgres con docker-compose.pruebas.yml (B4.15).
