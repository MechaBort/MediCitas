#!/usr/bin/env bash
# =============================================================================
# E2-10 / CA7: verifica el aislamiento de red del contenedor superset.
# Superset solo pertenece a la red "bi":
#   - NO debe resolver db (OLTP), hive-metastore ni olap-db;
#   - SÍ debe resolver spark-thrift (su único origen analítico).
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
source scripts/etapa2/lib.sh

paso "Comprobando aislamiento de red desde el contenedor superset"
esperar_sano superset

for prohibido in db hive-metastore olap-db; do
    if docker compose exec -T superset getent hosts "$prohibido" >/dev/null 2>&1; then
        falla "superset resolvió '$prohibido' y no debería alcanzar esa red"
    else
        echo "    OK superset NO resuelve $prohibido"
    fi
done

if docker compose exec -T superset getent hosts spark-thrift >/dev/null 2>&1; then
    echo "    OK superset SÍ resuelve spark-thrift"
else
    falla "superset no pudo resolver spark-thrift"
fi

ok "Aislamiento de red de Superset verificado (E2-10)"
