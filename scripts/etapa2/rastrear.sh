#!/usr/bin/env bash
# =============================================================================
# Recorrido de una cita por todas las capas (Etapa 10, herramienta de la defensa, riesgo R8):
#   scripts/etapa2/rastrear.sh CTRL-A 900101
# OLTP (versión y change_seq) → lotes crudos → cuarentena → fact_cita (partición y carpeta de versión) → versión SCD2
# del profesional → bi.v_citas. Detalle en docs/etapa2/indicadores.md, sección 5.
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
[[ $# -eq 2 ]] || { echo "uso: $0 <codigo_clinica> <cita_id>" >&2; exit 2; }
exec docker compose exec -T airflow-scheduler python -m medicitas_olap rastrear --clinica "$1" --cita "$2"
