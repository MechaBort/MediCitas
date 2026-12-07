#!/usr/bin/env bash
# Funciones comunes de los scripts de la Etapa 2. Se cargan con: source scripts/etapa2/lib.sh

# En Git Bash (Windows), MSYS convierte los argumentos que empiezan con "/" en rutas de Windows, y
# "docker compose exec spark-thrift /opt/spark/bin/beeline" terminaría buscando C:/Program Files/Git/opt/....
# Los scripts solo pasan rutas de dentro de los contenedores, así que se desactiva. En Linux y macOS no cambia nada.
export MSYS_NO_PATHCONV=1

paso() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m    OK\033[0m %s\n' "$*"; }
falla() { printf '\033[1;31m    FALLA\033[0m %s\n' "$*" >&2; exit 1; }

# verificar <descripción> <esperado> <obtenido>
verificar() {
    if [[ "$2" == "$3" ]]; then ok "$1 (esperado=$2, obtenido=$3)"; else falla "$1 (esperado=$2, obtenido=$3)"; fi
}

# esperar_sano <servicio>...: espera a que cada servicio quede "healthy" (máximo ESPERA_MAX segundos).
esperar_sano() {
    local servicio id estado limite
    for servicio in "$@"; do
        limite=$((SECONDS + ${ESPERA_MAX:-300}))
        while :; do
            id=$(docker compose ps -q "$servicio" 2>/dev/null || true)
            estado=$([[ -n "$id" ]] && docker inspect -f '{{.State.Health.Status}}' "$id" 2>/dev/null || echo "ausente")
            [[ "$estado" == "healthy" ]] && { ok "$servicio está sano"; break; }
            (( SECONDS >= limite )) && falla "$servicio no quedó sano a tiempo (estado: $estado)"
            sleep 3
        done
    done
}

# Ejecuta el CLI de la capa analítica dentro del contenedor de los jobs.
olap() { docker compose exec -T airflow-scheduler python -m medicitas_olap "$@"; }

# Ejecuta una consulta en una sesión NUEVA del Thrift Server (beeline) y devuelve el resultado sin encabezado.
consulta_thrift() {
    docker compose exec -T spark-thrift /opt/spark/bin/beeline -u jdbc:hive2://localhost:10000 -n scripts \
        --silent=true --showHeader=false --outputformat=csv2 -e "$1" </dev/null 2>/dev/null \
        | tr -d '\r' | sed -E 's/^[0-9]+: jdbc:hive2:[^>]*> ?//' | sed '/^$/d'
    # stdin cerrado: con -e, beeline seguiría esperando comandos de la entrada estándar.
    # Sin TTY, beeline imprime su prompt ("0: jdbc:hive2://...> ") en la misma línea del resultado: se quita.
}

# matriz_trazabilidad <resultados-pytest.json> [resultados-scripts.json]: regenera docs/etapa2/matriz-trazabilidad.md.
# Los JSON se dan como nombres dentro de docs/etapa2/evidencias/. Sin python3 en la máquina (Windows con Git Bash),
# corre la misma herramienta dentro de olap-tests.
matriz_trazabilidad() {
    local pytest_json=$1 scripts_json=${2:-}
    if python3 -c 'import sys' >/dev/null 2>&1; then
        python3 olap/tests/herramientas/matriz.py "docs/etapa2/evidencias/$pytest_json" \
            ${scripts_json:+--scripts "docs/etapa2/evidencias/$scripts_json"} \
            --write docs/etapa2/matriz-trazabilidad.md --evidencia evidencias/junit-olap.xml
    else
        local docs
        docs="$(cd docs/etapa2 && (pwd -W 2>/dev/null || pwd))"
        docker compose --profile test run --rm --no-deps -v "$docs:/docs" --entrypoint python olap-tests \
            tests/herramientas/matriz.py "/docs/evidencias/$pytest_json" \
            ${scripts_json:+--scripts "/docs/evidencias/$scripts_json"} \
            --write /docs/matriz-trazabilidad.md --evidencia evidencias/junit-olap.xml
    fi
}
