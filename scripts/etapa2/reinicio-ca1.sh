#!/usr/bin/env bash
# CA1 y CA4: el bloqueo de las vistas bi sobrevive a un reinicio del metastore y del Thrift Server (Etapa 8).
#
# Corre test_bloqueo_persiste_tras_reinicio en dos fases, con un reinicio en el medio:
#   1. "cerrar": publica, y una segunda publicación se cae tras su primera partición (falla inyectada). bi queda
#      bloqueada.
#   2. Reinicia hive-metastore y spark-thrift y espera a que estén sanos.
#   3. "verificar": bi sigue bloqueada (el bloqueo vive en el metastore, no en memoria) y recuperar() completa la
#      publicación sin perder citas.
# Usa bases propias (wh_preinicio, bi_preinicio) y el esquema de control ctl_reinicio: no toca wh ni bi.
#
# Uso: scripts/etapa2/reinicio-ca1.sh             (pila principal)
#      COMPOSE_PROJECT_NAME=otro scripts/etapa2/reinicio-ca1.sh   (un proyecto aislado)
set -euo pipefail
cd "$(dirname "$0")/../.."
source scripts/etapa2/lib.sh

prueba=tests/integracion/test_publicacion.py::test_bloqueo_persiste_tras_reinicio
fase() {
    docker compose --profile test run --rm -e MEDICITAS_REINICIO_FASE="$1" olap-tests -ra -p no:cacheprovider "$prueba"
}

esperar_sano hive-metastore spark-thrift
paso "Fase 1: una publicación se cae a mitad y deja bi bloqueada"
fase cerrar
paso "Reinicio de hive-metastore, spark-thrift y superset"
docker compose restart hive-metastore spark-thrift superset
esperar_sano hive-metastore spark-thrift superset
paso "Fase 2: bi sigue bloqueada después del reinicio; recuperar completa la publicación"
fase verificar
paso "Fase 3: Superset conserva su configuración y el tablero tras reiniciar (CA1)"
docker compose --profile test run --rm olap-tests -ra -p no:cacheprovider \
    tests/integracion/test_superset_aislamiento.py::test_clinica_ve_solo_sus_filas
ok "el bloqueo, el catálogo y Superset sobrevivieron al reinicio"
