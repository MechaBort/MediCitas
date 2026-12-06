#!/usr/bin/env bash
# =============================================================================
# Comando único del evaluador (Etapa 13, CA1–CA8):
#   1. Verifica/levanta la pila completa (con --limpio hace down -v && up --build -d).
#   2. Carga el conjunto de control con el DAG real (control.sh).
#   3. Ejecuta la suite completa de pytest (pruebas.sh) y regenera matriz-trazabilidad.md y junit-olap.xml.
#   4. Verifica aislamiento de red de Superset (test_red_superset.sh).
#   5. Verifica persistencia tras reinicio de metastore, Thrift y Superset (reinicio-ca1.sh).
#   6. Ejecuta la regresión aislada de la Etapa 1 (regresion-etapa1.sh).
#   7. Ejecuta el experimento de rendimiento en modo rápido (rendimiento.sh --rapido).
#   8. Registra recursos medidos (recursos.sh).
#
# Uso: scripts/etapa2/probar.sh [--limpio]
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
source scripts/etapa2/lib.sh

if [[ "${1:-}" == "--limpio" ]]; then
    paso "1. Instalación limpia (down -v && up --build -d)"
    docker compose down -v --remove-orphans
    docker compose up --build -d
else
    paso "1. Verificando que la pila esté levantada y sana"
    docker compose up --build -d
fi

esperar_sano db olap-db hive-metastore spark-thrift airflow-apiserver airflow-scheduler superset gateway keycloak

paso "2. Carga del conjunto de control con el DAG real"
scripts/etapa2/control.sh

paso "3. Suite completa pytest (unitarias + integración + Superset + CA2 + privacidad) y matriz"
scripts/etapa2/pruebas.sh

paso "4. Aislamiento de red de Superset (E2-10)"
scripts/etapa2/test_red_superset.sh

paso "5. Persistencia y bloqueo tras reinicio (CA1 / CA4)"
scripts/etapa2/reinicio-ca1.sh

paso "6. Regresión aislada de la Etapa 1 (CA8)"
scripts/etapa2/regresion-etapa1.sh

paso "7. Verificación del experimento de rendimiento (E2-12, modo rápido)"
scripts/etapa2/rendimiento.sh --rapido

paso "8. Registro de recursos (E2-11)"
scripts/etapa2/recursos.sh

ok "Suite de aceptación CA1–CA8 completada en verde"
