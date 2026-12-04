#!/usr/bin/env bash
# =============================================================================
# Ejecuta las pruebas pytest de la Etapa 2 (servicio olap-tests) y deja la evidencia en el repositorio:
#   - docs/etapa2/evidencias/junit-olap.xml   reporte JUnit de la corrida
#   - docs/etapa2/matriz-trazabilidad.md      matriz requisito–prueba–evidencia, regenerada
# Uso: scripts/etapa2/pruebas.sh [argumentos de pytest]   (sin argumentos: toda la suite)
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
source scripts/etapa2/lib.sh

# El contenedor corre como UID 50000: escribe en una carpeta temporal abierta y desde aquí se copia al repositorio.
salida=$(mktemp -d)
chmod 777 "$salida"
trap 'rm -rf "$salida"' EXIT

# Ruta de la carpeta temporal para Docker. En Git Bash (Windows) es la ruta de Windows: lib.sh desactiva la conversión
# automática de rutas de MSYS. En Linux y macOS es la misma ruta.
salida_docker="$(cd "$salida" && (pwd -W 2>/dev/null || pwd))"

paso "Pruebas de la Etapa 2 (pytest en olap-tests)"
set +e
docker compose --profile test run --build --rm -v "$salida_docker:/salida" -e MEDICITAS_RESULTADOS=/salida/resultados.json \
    olap-tests -ra --junitxml=/salida/junit.xml "$@"
resultado=$?
set -e

[[ -f "$salida/resultados.json" ]] || falla "pytest no produjo resultados (¿la pila está arriba?)"
paso "Evidencias"
mkdir -p docs/etapa2/evidencias
cp "$salida/junit.xml" docs/etapa2/evidencias/junit-olap.xml
if python3 -c 'import sys' >/dev/null 2>&1; then
    python3 olap/tests/herramientas/matriz.py "$salida/resultados.json" \
        --write docs/etapa2/matriz-trazabilidad.md --evidencia evidencias/junit-olap.xml
else
    # Sin python3 en la máquina (por ejemplo, Windows con Git Bash): la misma herramienta dentro de olap-tests.
    docs="$(cd docs/etapa2 && (pwd -W 2>/dev/null || pwd))"
    docker compose --profile test run --rm --no-deps -v "$salida_docker:/salida" -v "$docs:/docs" --entrypoint python \
        olap-tests tests/herramientas/matriz.py /salida/resultados.json \
        --write /docs/matriz-trazabilidad.md --evidencia evidencias/junit-olap.xml
fi
[[ $resultado -eq 0 ]] && ok "todas las pruebas pasaron" || falla "hay pruebas que fallaron (código $resultado)"
