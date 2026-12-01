#!/usr/bin/env bash
# =============================================================================
# Inicialización de Superset (servicio one-shot superset-init). Es idempotente: se ejecuta en cada
# "docker compose up" y deja la misma configuración, sin clics en la consola.
#   1. Migra la base de metadatos.
#   2. Crea el administrador (reservado al evaluador) si no existe.
#   3. Sincroniza roles y permisos base.
# La importación del tablero y los roles por clínica con RLS se agregan en la Etapa 11.
# =============================================================================
set -Eeuo pipefail

: "${SUPERSET_ADMIN_USER:?Falta SUPERSET_ADMIN_USER}"
: "${SUPERSET_ADMIN_PASSWORD:?Falta SUPERSET_ADMIN_PASSWORD}"

echo "superset-init: migrando la base de metadatos"
superset db upgrade

if superset fab list-users 2>/dev/null | grep -q "username:${SUPERSET_ADMIN_USER} "; then
    echo "superset-init: el administrador ${SUPERSET_ADMIN_USER} ya existe"
else
    echo "superset-init: creando el administrador ${SUPERSET_ADMIN_USER}"
    superset fab create-admin \
        --username "$SUPERSET_ADMIN_USER" \
        --firstname Evaluador --lastname MediCitas \
        --email "${SUPERSET_ADMIN_USER}@medicitas.local" \
        --password "$SUPERSET_ADMIN_PASSWORD"
fi

echo "superset-init: sincronizando roles y permisos"
superset init

echo "superset-init: listo"
