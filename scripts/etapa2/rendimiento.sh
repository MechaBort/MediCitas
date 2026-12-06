#!/usr/bin/env bash
# =============================================================================
# Experimento reproducible de rendimiento y poda de particiones (Etapa 12, E2-12, CA8, R6).
#   1. Registra recursos de la máquina (nproc, free -h).
#   2. Reinicia el entorno perf (wh_perf, bi_perf, su crudo, su staging y sus filas en ctl; el principal no se toca),
#      genera 4 lotes sintéticos con semilla (1 inicial + 3 incrementales) y los inyecta en perf. Sin el reinicio, los
#      datos de una corrida anterior con otros parámetros (la rápida de probar.sh) se mezclaban con los nuevos.
#   3. Ejecuta transformar, validar-staging y publicar sobre --entorno perf (wh_perf / bi_perf).
#   4. Corre Variante A (sin poda) y Variante B (con poda por mes_atencion) en sesiones Spark separadas,
#      con CLEAR CACHE antes de cada corrida, 1 calentamiento + 5 repeticiones medidas, y verifica
#      equivalencia exacta por hash SHA-256.
#   5. Copia las evidencias crudas a docs/etapa2/evidencias/rendimiento/ (o a EVIDENCIAS).
#
# Uso: scripts/etapa2/rendimiento.sh [--rapido]
#   --rapido      datos chicos y 3 repeticiones, para comprobar que el experimento se reproduce (probar.sh). Sus
#                 evidencias van a docs/etapa2/evidencias/tmp/rendimiento-rapido/ y nunca pisan las del informe.
#   ORDEN=BA      corre la variante B antes que la A (control del orden: la primera calienta la caché del SO).
#   GENERAR=0     no regenera ni publica los datos: repite solo el experimento sobre lo que ya está en wh_perf.
#   EVIDENCIAS=…  carpeta donde se copian las evidencias.
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
source scripts/etapa2/lib.sh

if [[ "${1:-}" == "--rapido" ]]; then
    CLINICAS="${CLINICAS:-3}"
    PROFESIONALES="${PROFESIONALES:-4}"
    MESES="${MESES:-12}"
    CITAS_DIA="${CITAS_DIA:-4}"
    DIAS_MES="${DIAS_MES:-10}"
    REPETICIONES="${REPETICIONES:-3}"
    DESDE="${DESDE:-2023-04}"
    HASTA="${HASTA:-2023-06}"
    EVIDENCIAS="${EVIDENCIAS:-docs/etapa2/evidencias/tmp/rendimiento-rapido}"
fi

SEMILLA="${SEMILLA:-42}"
CLINICAS="${CLINICAS:-5}"
PROFESIONALES="${PROFESIONALES:-12}"
MESES="${MESES:-36}"
CITAS_DIA="${CITAS_DIA:-10}"
DIAS_MES="${DIAS_MES:-20}"
REPETICIONES="${REPETICIONES:-5}"
CALENTAMIENTO="${CALENTAMIENTO:-1}"
DESDE="${DESDE:-2024-01}"
HASTA="${HASTA:-2024-03}"
CLINICA="${CLINICA:-PERF-01}"

EVIDENCIAS="${EVIDENCIAS:-docs/etapa2/evidencias/rendimiento}"
ORDEN="${ORDEN:-AB}"
GENERAR="${GENERAR:-1}"
[[ "$ORDEN" == "AB" || "$ORDEN" == "BA" ]] || falla "ORDEN debe ser AB o BA (es $ORDEN)"
mkdir -p "$EVIDENCIAS"

paso "1. Registro de hardware y entorno"
docker compose exec -T airflow-scheduler bash -c '
    echo "fecha_utc: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "nproc: $(nproc)"
    echo "--- memoria ---"
    if command -v free >/dev/null 2>&1; then
        free -h
    else
        grep -E "^(MemTotal|MemFree|MemAvailable|SwapTotal):" /proc/meminfo
    fi
    echo "--- spark ---"
    python -c "import pyspark; print(\"pyspark:\", pyspark.__version__)"
' > "$EVIDENCIAS/entorno.txt"
cat "$EVIDENCIAS/entorno.txt"

if [[ "$GENERAR" == "1" ]]; then
    paso "2. Reinicio del entorno perf, generación e inyección de lotes sintéticos (semilla=$SEMILLA)"
    docker compose exec -T airflow-scheduler python -m medicitas_olap reiniciar --entorno perf --confirmar
    docker compose exec -T airflow-scheduler bash -c "
        rm -rf /data/medicitas/bench/lotes_sinteticos
        PYTHONPATH=/opt/medicitas/olap python /opt/medicitas/olap/generador/generar.py \
            --semilla $SEMILLA \
            --clinicas $CLINICAS \
            --profesionales-por-clinica $PROFESIONALES \
            --meses $MESES \
            --citas-por-dia-profesional $CITAS_DIA \
            --dias-por-mes $DIAS_MES \
            --salida /data/medicitas/bench/lotes_sinteticos \
            --inyectar \
            --run-id perf-seed-${SEMILLA}
    "

    paso "3. Transformación, validación y publicación en wh_perf"
    docker compose exec -T airflow-scheduler python -m medicitas_olap transformar --entorno perf --run-id "perf-seed-${SEMILLA}"
    docker compose exec -T airflow-scheduler python -m medicitas_olap validar-staging --entorno perf --run-id "perf-seed-${SEMILLA}"
    docker compose exec -T airflow-scheduler python -m medicitas_olap publicar --entorno perf

    paso "4. Tamaño y volumen publicado en wh_perf"
    docker compose exec -T airflow-scheduler bash -c '
        echo "=== Espacio en disco de wh_perf.db ==="
        du -sh /data/medicitas/warehouse/wh_perf.db /data/medicitas/warehouse/wh_perf.db/fact_cita
        echo "=== Particiones en fact_cita ==="
        ls -1 /data/medicitas/warehouse/wh_perf.db/fact_cita | wc -l
    ' | tee "$EVIDENCIAS/volumen.txt"
else
    paso "2–4. GENERAR=0: se usa lo que ya está publicado en wh_perf"
    cat "$EVIDENCIAS/volumen.txt" 2>/dev/null || true
fi

# Cada variante corre en su propia JVM (un proceso por variante). La segunda compara los hashes y escribe resumen.json.
docker compose exec -T airflow-scheduler rm -rf /data/medicitas/bench/resultados
primera=${ORDEN:0:1}
for variante in ${ORDEN:0:1} ${ORDEN:1:1}; do
    if [[ "$variante" == "A" ]]; then nombre="sin poda"; else nombre="con poda por mes_atencion"; fi
    if [[ "$variante" == "$primera" ]]; then num=5; comparar=""; else num=6; comparar="--comparar"; fi
    paso "$num. Experimento Variante $variante ($nombre, sesión Spark propia; orden $ORDEN)"
    docker compose exec -T airflow-scheduler bash -c "
        PYTHONPATH=/opt/medicitas/olap python /opt/medicitas/olap/bench/experimento.py \\
            --variante $variante \\
            --clinica $CLINICA \\
            --desde $DESDE \\
            --hasta $HASTA \\
            --repeticiones $REPETICIONES \\
            --calentamiento $CALENTAMIENTO \\
            --salida /data/medicitas/bench/resultados \\
            $comparar
    "
done

paso "7. Copiando evidencias a $EVIDENCIAS"
for f in mediciones.csv plan_A.txt plan_B.txt resultado_A.json resultado_B.json resumen.json; do
    docker compose exec -T airflow-scheduler cat "/data/medicitas/bench/resultados/$f" > "$EVIDENCIAS/$f"
done

ok "Experimento completado; evidencias en $EVIDENCIAS"
