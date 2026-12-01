#!/usr/bin/env bash
# Borra contenedores y VOLÚMENES de toda la pila (OLTP y analítica): deja el entorno como recién clonado.
# Uso: scripts/etapa2/limpiar.sh [-y]
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
if [[ "${1:-}" != "-y" ]]; then
    read -r -p "Se borrarán todos los datos de los volúmenes (OLTP, warehouse, metastore, Airflow, Superset). ¿Continuar? [s/N] " r
    [[ "$r" =~ ^[sS]$ ]] || { echo "Cancelado."; exit 0; }
fi
docker compose --profile test down -v --remove-orphans
