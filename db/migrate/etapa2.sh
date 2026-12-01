#!/usr/bin/env bash
# =============================================================================
# Migración de la Etapa 2 sobre la base del OLTP (servicio one-shot db-migrate).
#
# Corre en cada "docker compose up" y es idempotente. Cubre los dos casos:
#   - instalación limpia: 00-init.sh ya aplicó 06-etapa2-olap.sql, pero sin el rol de extracción (todavía no
#     existía), así que se omitieron sus permisos. Aquí se crea el rol y se vuelve a aplicar 06 para concederlos.
#   - base de la Etapa 1 con datos: 00-init.sh no vuelve a correr (el volumen ya existe); aquí se aplica todo.
# No toca 00-init.sh ni k8s/: en Kubernetes, 06 corre sin el rol y simplemente no concede permisos.
# =============================================================================
set -Eeuo pipefail

: "${POSTGRES_USER:?Falta POSTGRES_USER}"
: "${POSTGRES_PASSWORD:?Falta POSTGRES_PASSWORD}"
: "${DB_OWNER_PASSWORD:?Falta DB_OWNER_PASSWORD}"
: "${DB_OLAP_EXTRACT_PASSWORD:?Falta DB_OLAP_EXTRACT_PASSWORD}"
export PGHOST="${PGHOST:-db}"

# 1. Rol de extracción (solo el superusuario puede crear roles). Sin herencia de permisos y con pocas conexiones:
#    lo único que puede hacer es lo que 06 le concede explícitamente.
echo "db-migrate: rol mc_olap_extract"
PGPASSWORD="$POSTGRES_PASSWORD" psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
     -v olap_pw="$DB_OLAP_EXTRACT_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE mc_olap_extract LOGIN NOINHERIT CONNECTION LIMIT 5 PASSWORD %L', :'olap_pw')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mc_olap_extract') \gexec
-- Si ya existía, se deja igual que en una instalación nueva (contraseña incluida, por si cambió en .env).
SELECT format('ALTER ROLE mc_olap_extract WITH LOGIN NOINHERIT CONNECTION LIMIT 5 PASSWORD %L', :'olap_pw') \gexec
-- Una extracción no debería pasar de minutos. Si el proceso muere con la transacción del corte abierta, la sesión
-- se corta a los 10 s y libera el bloqueo SHARE: las reservas nunca quedan esperando a un extractor caído.
ALTER ROLE mc_olap_extract IN DATABASE medicitas SET statement_timeout = '15min';
ALTER ROLE mc_olap_extract IN DATABASE medicitas SET idle_in_transaction_session_timeout = '10s';
ALTER ROLE mc_olap_extract IN DATABASE medicitas SET search_path = olap;
SQL

# 2. Objetos de la Etapa 2 (idempotente) y permisos del rol. Como mc_owner, igual que los demás scripts de db/sql.
echo "db-migrate: aplicando 06-etapa2-olap.sql"
PGPASSWORD="$DB_OWNER_PASSWORD" psql -v ON_ERROR_STOP=1 --quiet --username mc_owner --dbname medicitas \
     -f /opt/medicitas/sql/06-etapa2-olap.sql

echo "db-migrate: listo"
