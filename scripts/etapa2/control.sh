#!/usr/bin/env bash
# =============================================================================
# Carga el conjunto de control de punta a punta con el DAG real (Etapa 10). Después se corren las pruebas:
#   docker compose --profile test run --rm olap-tests tests/integracion/test_conciliacion.py tests/integracion/test_calidad.py
#
# 0. Reinicia la capa analítica principal (wh, bi, crudo, staging y ctl; el OLTP no) y borra del OLTP las clínicas
#    CTRL-* de una corrida anterior.
# 1. fase1.sql y el DAG en modo inicial.
# 2. fase2.sql y el DAG en modo incremental.
# 3. Inyección del lote de anomalías y del lote con la dimensión tardía, y el DAG en modo incremental.
# 4. Inyección del lote que resuelve la dimensión, y el DAG en modo incremental.
# Detalle y esperados: docs/etapa2/datos-control.md. Necesita la pila completa con Airflow.
# Una corrida programada (cada 2 horas) que caiga entre el reinicio y la fase 1 haría la carga antes; la fase 1
# fallaría con "ya hubo una carga inicial". Basta con volver a correr el script. Si cae justo al inyectar un lote, la
# inyección espera a que termine (ver inyectar).
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
source scripts/etapa2/lib.sh

DATOS=olap/datos/control
DESTINO=/tmp/medicitas-control   # dentro del scheduler: desde ahí se inyectan los lotes
oltp() { docker compose exec -T db psql -q -U mc_owner -d medicitas -v ON_ERROR_STOP=1 -f - < "$1"; }
dag() { scripts/etapa2/ejecutar-dag.sh "$1" >/dev/null && ok "DAG $1" || falla "el DAG $1 terminó en failed"; }
# El candado del ETL no espera, a propósito (bloqueo.py): si una corrida programada del DAG lo tiene, inyectar falla con
# EjecucionSolapada. Aquí quien llama sí puede esperar: deja que termine esa corrida y lo vuelve a intentar. Cualquier
# otro error sale de inmediato.
inyectar() {
    local intento salida
    for intento in 1 2 3; do
        scripts/etapa2/ejecutar-dag.sh --activar >/dev/null   # espera las corridas en curso
        if salida=$(olap inyectar "$1" 2>&1); then printf '%s\n' "$salida"; return 0; fi
        grep -q EjecucionSolapada <<<"$salida" || { printf '%s\n' "$salida" >&2; return 1; }
        printf '    el ETL estaba ocupado por otra corrida (intento %s); se espera y se reintenta\n' "$intento"
        sleep 30
    done
    printf '%s\n' "$salida" >&2
    return 1
}

esperar_sano db airflow-apiserver airflow-scheduler airflow-dag-processor spark-thrift >/dev/null
# El DAG activo y sin corridas ANTES de reiniciar: si no, la corrida programada que Airflow crea al despausarlo
# haría la carga completa como incremental y la carga inicial de la fase 1 se rechazaría.
scripts/etapa2/ejecutar-dag.sh --activar >/dev/null

paso "0. Reinicio de la capa analítica y limpieza de CTRL-* en el OLTP"
olap reiniciar --confirmar
oltp "$DATOS/limpiar.sql"
docker compose exec -T -u 0 airflow-scheduler rm -rf "$DESTINO"   # docker cp deja el dueño del host
docker compose cp "$DATOS" "airflow-scheduler:$DESTINO" >/dev/null

paso "1. Fase 1 y carga inicial"
oltp "$DATOS/fase1.sql"
dag '{"modo": "inicial"}'

paso "2. Fase 2 (cambio de especialidad, desenlaces y cancelaciones) y carga incremental"
oltp "$DATOS/fase2.sql"
dag '{"modo": "incremental"}'

paso "3. Lote de anomalías y lote con una dimensión tardía"
inyectar "$DESTINO/lote-anomalias"
inyectar "$DESTINO/lote-dimension-tardia"
dag '{"modo": "incremental"}'

paso "4. Lote que resuelve la dimensión tardía"
inyectar "$DESTINO/lote-dimension-resuelta"
dag '{"modo": "incremental"}'

paso "Citas de control en bi.v_citas"
consulta_thrift "SELECT clinica_codigo, mes_atencion, count(*) FROM bi.v_citas WHERE clinica_codigo LIKE 'CTRL-%'
                 GROUP BY 1, 2 ORDER BY 1, 2" | sed 's/^/    /'
total="$(consulta_thrift "SELECT count(*) FROM bi.v_citas WHERE clinica_codigo LIKE 'CTRL-%'")"
verificar "citas de control (25 del OLTP + 1 de la dimensión tardía)" 26 "$total"
