#!/usr/bin/env bash
# =============================================================================
# Inicialización del PostgreSQL auxiliar de la capa analítica (olap-db).
#
# Guarda METADATOS, nunca datos del warehouse (los hechos y dimensiones viven solo en Parquet):
#   - hive_metastore: catálogo de Hive (esquemas, ubicaciones y particiones de las tablas).
#   - airflow:        estado de Airflow (DAGs, corridas, tareas).
#   - medicitas_ctl:  estado de control del ETL (puntos de control, lotes, publicaciones, métricas).
#
# Cada base tiene su propio usuario dueño y ninguno puede conectarse a las bases de los otros:
# un servicio comprometido solo ve sus propios metadatos.
# =============================================================================
set -Eeo pipefail

: "${HIVE_METASTORE_DB_PASSWORD:?Falta HIVE_METASTORE_DB_PASSWORD}"
: "${AIRFLOW_DB_PASSWORD:?Falta AIRFLOW_DB_PASSWORD}"
: "${OLAP_CTL_DB_PASSWORD:?Falta OLAP_CTL_DB_PASSWORD}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
     -v hive_pw="$HIVE_METASTORE_DB_PASSWORD" \
     -v airflow_pw="$AIRFLOW_DB_PASSWORD" \
     -v ctl_pw="$OLAP_CTL_DB_PASSWORD" <<'SQL'

CREATE ROLE hive     LOGIN PASSWORD :'hive_pw';
CREATE ROLE airflow  LOGIN PASSWORD :'airflow_pw';
CREATE ROLE olap_ctl LOGIN PASSWORD :'ctl_pw';

CREATE DATABASE hive_metastore OWNER hive;
CREATE DATABASE airflow        OWNER airflow;
CREATE DATABASE medicitas_ctl  OWNER olap_ctl;

-- Por defecto PUBLIC puede conectarse a cualquier base: se quita para que cada usuario
-- entre solo a la suya (el dueño conserva CONNECT por ser dueño).
REVOKE CONNECT ON DATABASE hive_metastore FROM PUBLIC;
REVOKE CONNECT ON DATABASE airflow        FROM PUBLIC;
REVOKE CONNECT ON DATABASE medicitas_ctl  FROM PUBLIC;
REVOKE CONNECT ON DATABASE postgres       FROM PUBLIC;
SQL

# Marca de inicialización completa, igual que en la base del OLTP: el healthcheck la exige para
# que ningún servicio arranque contra una base a medio crear.
touch /var/lib/postgresql/.olap-init-ok
echo "olap-db: inicialización completa"
