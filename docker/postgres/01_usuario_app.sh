#!/bin/sh
# Se ejecuta una sola vez, al crear la base. Crea el usuario de la aplicación sin permisos de
# DDL (B10.17): puede leer y escribir datos, pero no crear, cambiar ni borrar tablas.
set -eu
psql -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v usuario_app="$APP_DB_USER" -v clave_app="$APP_DB_PASSWORD" <<'SQL'
CREATE ROLE :"usuario_app" LOGIN PASSWORD :'clave_app';
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO :"usuario_app";
-- Permisos sobre las tablas y secuencias que las migraciones creen después.
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"usuario_app";
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO :"usuario_app";
SQL
