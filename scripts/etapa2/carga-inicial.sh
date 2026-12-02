#!/usr/bin/env bash
# =============================================================================
# Carga histórica inicial (E2-4): extrae TODAS las citas hasta un corte consistente y valida el lote.
# Con el checkpoint en 0 la ventana es (0, corte]; después, cada extracción incremental parte de ese corte.
# Uso: scripts/etapa2/carga-inicial.sh            (falla si ya hubo una carga inicial: use extracción incremental)
#      scripts/etapa2/carga-inicial.sh incremental (un lote incremental, para probar a mano)
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
source scripts/etapa2/lib.sh

modo="${1:-inicial}"
esperar_sano airflow-scheduler >/dev/null
paso "Extracción ($modo)"
olap extraer --modo "$modo"
paso "Validación del lote contra su manifiesto y avance del punto de control"
olap validar-crudo
