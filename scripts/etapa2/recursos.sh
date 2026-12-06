#!/usr/bin/env bash
# =============================================================================
# E2-11: registra uso real de recursos (CPU y memoria por contenedor) y estado de la pila.
# Uso: scripts/etapa2/recursos.sh [archivo-salida]
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
source scripts/etapa2/lib.sh

SALIDA="${1:-docs/etapa2/evidencias/recursos.txt}"
mkdir -p "$(dirname "$SALIDA")"

paso "Midiendo recursos de la pila en $SALIDA"
{
    echo "fecha_utc: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo
    echo "=== docker compose ps ==="
    docker compose ps
    echo
    echo "=== docker stats --no-stream ==="
    docker stats --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}"
} | tee "$SALIDA"

ok "Recursos registrados en $SALIDA"
