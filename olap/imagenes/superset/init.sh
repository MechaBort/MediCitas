#!/usr/bin/env bash
# =============================================================================
# Inicialización de Superset (servicio one-shot superset-init). Es idempotente: se ejecuta en cada
# "docker compose up" y deja la misma configuración, sin clics en la consola (E2-11).
#   1. Migra la base de metadatos.
#   2. Crea el administrador (reservado al evaluador) si no existe.
#   3. Sincroniza roles y permisos base.
#   4. Empaqueta e importa los assets YAML (conexión Spark SQL, datasets bi, gráficos y tableros).
#   5. Aplica el modelo de seguridad: Clinica_Lector, roles por clínica, RLS, RBAC y svc_etl.
# =============================================================================
set -Eeuo pipefail

: "${SUPERSET_ADMIN_USER:?Falta SUPERSET_ADMIN_USER}"
: "${SUPERSET_ADMIN_PASSWORD:?Falta SUPERSET_ADMIN_PASSWORD}"
: "${SUPERSET_CLINICA_PASSWORD:?Falta SUPERSET_CLINICA_PASSWORD}"
: "${SUPERSET_SVC_ETL_PASSWORD:?Falta SUPERSET_SVC_ETL_PASSWORD}"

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

echo "superset-init: sincronizando roles y permisos base"
superset init

ASSETS_DIR="/app/medicitas/superset/assets"
ASSETS_ZIP="/tmp/medicitas_assets.zip"
if [[ -d "$ASSETS_DIR" ]]; then
    echo "superset-init: empaquetando e importando assets desde ${ASSETS_DIR}"
    python - "$ASSETS_DIR" "$ASSETS_ZIP" <<'PY'
import pathlib, sys, zipfile
origen = pathlib.Path(sys.argv[1])
destino = pathlib.Path(sys.argv[2])
with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as zf:
    for archivo in sorted(origen.rglob("*")):
        if archivo.is_file():
            zf.write(archivo, arcname=f"medicitas_assets/{archivo.relative_to(origen).as_posix()}")
PY
    superset import-dashboards -p "$ASSETS_ZIP" -u "$SUPERSET_ADMIN_USER"
    rm -f "$ASSETS_ZIP"
fi

echo "superset-init: aplicando roles, RLS, RBAC y cuentas de servicio"
python /app/medicitas/superset/bootstrap_seguridad.py

echo "superset-init: listo"
