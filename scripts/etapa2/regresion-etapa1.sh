#!/usr/bin/env bash
# =============================================================================
# Regresión de la Etapa 1 (CA8): la suite completa de node:test (reservas concurrentes, autenticación, aislamiento
# entre clínicas, ...) contra el OLTP con los cambios de la Etapa 2 ya aplicados.
#
# Corre en un PROYECTO COMPOSE AISLADO (mc-ca8), con puertos y volúmenes propios, y se borra al terminar:
#   - la suite crea citas en días aleatorios hasta ~100 años adelante y clínicas con códigos al azar; en el proyecto
#     principal esos datos terminarían en el warehouse como particiones absurdas;
#   - la base aislada se inicializa con 00-init.sh, que ya incluye 06-etapa2-olap.sql (version, change_seq, triggers).
# Uso: scripts/etapa2/regresion-etapa1.sh [archivo-de-salida]
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
source scripts/etapa2/lib.sh

PROYECTO=mc-ca8
SALIDA="${1:-docs/etapa2/evidencias/regresion-etapa1.txt}"
# Puertos distintos a los del proyecto principal, que puede seguir arriba.
export DB_PORT=55432 KEYCLOAK_PORT=58080 APP_PORT=53000

aislado() { docker compose -p "$PROYECTO" "$@"; }
limpiar() { paso "Borrando el proyecto aislado $PROYECTO"; aislado --profile test down -v --remove-orphans >/dev/null 2>&1 || true; }
trap limpiar EXIT

paso "Suite de la Etapa 1 en el proyecto aislado $PROYECTO (levanta solo el OLTP)"
mkdir -p "$(dirname "$SALIDA")"
set +e
aislado --profile test run --build --rm tests 2>&1 | sed 's/\x1b\[[0-9;]*m//g' > "$SALIDA"
resultado=${PIPESTATUS[0]}
set -e

grep -E "^ℹ (tests|pass|fail|cancelled|skipped)" "$SALIDA" | sed 's/^/    /'
[[ $resultado -eq 0 ]] && ok "Regresión de la Etapa 1 en verde (salida en $SALIDA)" \
                       || falla "La regresión de la Etapa 1 falló (ver $SALIDA)"
