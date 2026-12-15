# Imagen de la aplicación en dos etapas (B5). Se construye desde la raíz del proyecto:
#   docker compose -f docker/docker-compose.yml build
# La etapa final no tiene caché de pip y corre con un usuario sin privilegios.

# --- Etapa 1: dependencias en un entorno virtual --------------------------------------------
FROM python:3.13-slim AS construccion

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

COPY requirements.lock /tmp/requirements.lock
RUN python -m venv /opt/venv \
    && /opt/venv/bin/python -m pip install --upgrade pip \
    && /opt/venv/bin/python -m pip install -r /tmp/requirements.lock

# --- Etapa 2: imagen final ------------------------------------------------------------------
FROM python:3.13-slim AS final

ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ENTORNO=produccion

# Usuario sin privilegios, sin shell de inicio de sesión.
RUN groupadd --system --gid 10001 cash \
    && useradd --system --uid 10001 --gid cash --home-dir /app --shell /usr/sbin/nologin cash

COPY --from=construccion /opt/venv /opt/venv
WORKDIR /app
COPY app ./app
COPY migrations ./migrations
COPY seeds ./seeds
COPY scripts ./scripts
COPY alembic.ini ./

# Solo data/ es escribible (temporales de cargas y respaldos). El código pertenece a root.
RUN mkdir -p /app/data/tmp /app/data/respaldos && chown -R cash:cash /app/data

USER cash
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/salud', timeout=4)"]

# Caddy es el único que llega a este puerto (red interna de docker), por eso se confía en sus
# encabezados X-Forwarded-* para conocer la IP real del cliente.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--no-server-header"]
