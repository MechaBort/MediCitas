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
# fallaría con "ya hubo una carga inicial". Basta con volver a correr el script.
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
source scripts/etapa2/lib.sh

DATOS=olap/datos/control
DESTINO=/tmp/medicitas-control   # dentro del scheduler: desde ahí se inyectan los lotes
oltp() { docker compose exec -T db psql -q -U mc_owner -d medicitas -v ON_ERROR_STOP=1 -f - < "$1"; }
dag() { scripts/etapa2/ejecutar-dag.sh "$1" >/dev/null && ok "DAG $1" || falla "el DAG $1 terminó en failed"; }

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
olap inyectar "$DESTINO/lote-anomalias"
olap inyectar "$DESTINO/lote-dimension-tardia"
dag '{"modo": "incremental"}'

paso "4. Lote que resuelve la dimensión tardía"
olap inyectar "$DESTINO/lote-dimension-resuelta"
dag '{"modo": "incremental"}'

paso "Citas de control en bi.v_citas"
consulta_thrift "SELECT clinica_codigo, mes_atencion, count(*) FROM bi.v_citas WHERE clinica_codigo LIKE 'CTRL-%'
                 GROUP BY 1, 2 ORDER BY 1, 2" | sed 's/^/    /'
total="$(consulta_thrift "SELECT count(*) FROM bi.v_citas WHERE clinica_codigo LIKE 'CTRL-%'")"
verificar "citas de control (25 del OLTP + 1 de la dimensión tardía)" 26 "$total"
