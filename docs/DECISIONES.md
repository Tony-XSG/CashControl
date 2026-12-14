# Decisiones

Cada decisión que no viene escrita en la especificación se registra aquí (B1.2).

| Fecha | Decisión | Motivo |
|---|---|---|
| 2026-12-14 | El proyecto vive en `cash-bancos/CashControl`, el repositorio ya clonado de GitHub. No se ejecuta `git init`. | El repositorio ya existía con su rama `main`. Volver a inicializarlo no aporta nada. |
| 2026-12-14 | Las fases siguen la numeración que indica la persona (Fase 0, 1, ...). | La sección C no se recibió completa; se trabaja con lo que la persona envía en cada fase. |
| 2026-12-14 | SECRET_KEY es obligatoria en todos los entornos, con al menos 32 caracteres. En producción además se rechaza el valor de ejemplo de `.env.example`. | B10.10 la declara obligatoria; exigirla también en desarrollo es la opción más segura. |
| 2026-12-14 | `ENTORNO` acepta solo `desarrollo` o `produccion`. | La especificación solo menciona producción; un valor restringido evita errores de escritura. |
| 2026-12-14 | `APP_TIMEZONE` tiene `UTC` por defecto y se valida contra la base IANA. | La especificación no fija la zona. Debe ajustarse en `.env` a la zona de tesorería. |
| 2026-12-14 | Se agrega `tzdata` a las dependencias. | Windows no trae la base de zonas horarias y `zoneinfo` la necesita para `APP_TIMEZONE`. |
| 2026-12-14 | Se agrega `httpx2` junto a `httpx`. | Starlette 1.10 (usado por FastAPI 0.168) usa `httpx2` en su cliente de pruebas y marca `httpx` como obsoleto. Ambos se instalan para cumplir la lista pedida sin avisos. |
| 2026-12-14 | La convención de nombres de índices y restricciones acorta los nombres a 30 caracteres con un sufijo hash estable. | B4.9 limita los identificadores a 30 caracteres; los nombres automáticos podían superarlo. |
| 2026-12-14 | Sin `/docs` ni `/openapi.json` de FastAPI. | La documentación interactiva carga recursos de un CDN, lo que choca con B3 y la CSP de B10.6. |
| 2026-12-14 | Configuración de ruff en `ruff.toml` (archivo no listado en B5). | ruff necesita un archivo de configuración y B5 no incluye `pyproject.toml`. |
| 2026-12-14 | HTMX y Pico se descargaron del registro oficial de npm (paquetes `htmx.org` y `@picocss/pico`). | Son los paquetes publicados por sus autores; npm publica la suma de integridad para verificarlos. |
| 2026-12-14 | `requirements.lock` se genera en Windows, en el equipo de la persona. | Es donde corre la aplicación hoy. En la fase de Docker se revisará el lock para Linux (por ejemplo `uvloop`). |
| 2026-12-14 | La prueba de llaves foráneas usa `PRAGMA foreign_keys` como consulta de diagnóstico. | Solo existe en pruebas y solo en SQLite; la aplicación no ejecuta SQL crudo salvo el PRAGMA exigido por B4.12. |
| 2026-12-14 | En Windows se usa Python 3.13 y el comando python en lugar del lanzador py. La prueba que lanza un subproceso fija UTF-8 (PYTHONIOENCODING y encoding). | El equipo no tiene el lanzador py ni Python 3.12; 3.13 cumple "3.12 o superior". Windows usa cp1252 por defecto en las tuberías y alteraba los acentos del mensaje. |
