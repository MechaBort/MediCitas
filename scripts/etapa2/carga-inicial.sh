#!/usr/bin/env bash
# =============================================================================
# Carga histórica inicial (E2-4): extrae TODAS las citas hasta un corte consistente, valida el lote, lo transforma
# en Spark y lo publica en el warehouse.
# Con el checkpoint en 0 la ventana es (0, corte]; después, cada extracción incremental parte de ese corte.
# Publica con el protocolo de la Etapa 8: recuperación previa, validación del staging y compuerta en las vistas bi.
# Uso: scripts/etapa2/carga-inicial.sh            (falla si ya hubo una carga inicial: use extracción incremental)
#      scripts/etapa2/carga-inicial.sh incremental (un lote incremental, para probar a mano)
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
source scripts/etapa2/lib.sh

modo="${1:-inicial}"
esperar_sano airflow-scheduler >/dev/null
paso "Recuperación de una publicación interrumpida, si la hay"
olap recuperar
paso "Extracción ($modo)"
olap extraer --modo "$modo"
paso "Validación del lote contra su manifiesto y avance del punto de control"
olap validar-crudo
paso "Transformación de los lotes pendientes hacia staging (Spark)"
olap transformar
paso "Validación del staging (Spark)"
olap validar-staging
paso "Publicación con compuerta: vistas bi bloqueadas, particiones movidas, verificación y apertura"
olap publicar

paso "Comprobación en una sesión nueva del Thrift Server"
hechos="$(consulta_thrift "SELECT count(*) FROM wh.fact_cita")"
echo "    citas en wh.fact_cita: $hechos"
consulta_thrift "SELECT mes_atencion, count(*) FROM wh.fact_cita GROUP BY mes_atencion ORDER BY mes_atencion" \
    | sed 's/^/    /'
if [[ "$modo" == "inicial" ]]; then
    citas="$(docker compose exec -T olap-db psql -U olap_ctl -d medicitas_ctl -Atc \
        "SELECT filas->>'citas' FROM ctl.lote WHERE modo = 'inicial' AND estado = 'LISTO'" | tr -d '\r')"
    [[ "$hechos" == "$citas" ]] && ok "una fila por cita del lote inicial ($citas)" \
        || falla "el hecho tiene $hechos filas y el lote inicial $citas citas"
fi
