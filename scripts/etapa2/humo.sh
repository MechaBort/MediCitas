#!/usr/bin/env bash
# =============================================================================
# Prueba de humo de la pila analítica (Etapa 1 del plan; se reutiliza en CA1).
# Comprueba que las versiones elegidas funcionan juntas, con el mismo mecanismo de la publicación real:
#   job Spark escribe Parquet → metastore registra la partición → sesión NUEVA de Thrift la consulta →
#   SET LOCATION a otra versión → reinicio de Thrift y metastore → los datos siguen consultables.
# Uso: scripts/etapa2/humo.sh [--conservar]   (con --conservar no borra la tabla wh.humo al final)
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
source scripts/etapa2/lib.sh

paso "Servicios sanos"
esperar_sano olap-db hive-metastore spark-thrift airflow-apiserver airflow-scheduler superset

paso "Estado inicial limpio"
olap humo limpiar

paso "Versión v000001: job Spark escribe 3 filas y la partición se registra en el metastore"
olap humo escribir --version v000001 --filas 3
olap humo registrar --version v000001
verificar "conteo desde sesión nueva de Thrift" 3 "$(consulta_thrift 'SELECT count(*) FROM wh.humo')"

paso "Versión v000002: 5 filas y cambio de ubicación de la partición (SET LOCATION)"
olap humo escribir --version v000002 --filas 5
olap humo registrar --version v000002
verificar "la consulta ve la nueva versión" 5 "$(consulta_thrift 'SELECT count(*) FROM wh.humo')"

paso "Reinicio de Spark Thrift Server y Hive Metastore"
docker compose restart hive-metastore spark-thrift
esperar_sano hive-metastore spark-thrift
verificar "tabla registrada y consultable tras reiniciar" 5 "$(consulta_thrift 'SELECT count(*) FROM wh.humo')"
verificar "bases del catálogo" "bi,default,wh,wh_perf" "$(consulta_thrift 'SHOW DATABASES' | sort | paste -sd,)"

paso "Superset y Airflow responden"
verificar "Superset /health" "OK" "$(docker compose exec -T superset curl -fsS http://localhost:8088/health)"
docker compose exec -T airflow-apiserver python -c \
    "import json,urllib.request;print(json.load(urllib.request.urlopen('http://localhost:8080/api/v2/version'))['version'])" \
    | { read -r v; ok "Airflow api-server versión $v"; }

if [[ "${1:-}" != "--conservar" ]]; then
    paso "Limpieza"
    olap humo limpiar
fi

paso "Prueba de humo completa"
