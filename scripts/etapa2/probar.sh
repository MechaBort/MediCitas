#!/usr/bin/env bash
# =============================================================================
# Comando único del evaluador (Etapa 13, CA1–CA8):
#   1. Verifica/levanta la pila completa (con --limpio hace down -v && up --build -d).
#   2. Carga el conjunto de control con el DAG real (control.sh).
#   3. Ejecuta la suite completa de pytest (pruebas.sh): JUnit y resultados por prueba.
#   4. Verifica aislamiento de red de Superset (test_red_superset.sh).
#   5. Verifica persistencia tras reinicio de metastore, Thrift y Superset (reinicio-ca1.sh).
#   6. Ejecuta la regresión aislada de la Etapa 1 (regresion-etapa1.sh).
#   7. Reproduce el experimento de rendimiento en modo rápido (rendimiento.sh --rapido); sus números van a
#      evidencias/tmp y no pisan los del informe.
#   8. Registra recursos medidos (recursos.sh) y exporta ctl.ejecucion y ctl.metrica_tarea.
#   9. Regenera la matriz de trazabilidad con pytest + las verificaciones en shell.
#
# Cada verificación en shell deja su registro en docs/etapa2/evidencias/scripts/<nombre>.txt y su resultado en
# docs/etapa2/evidencias/resultados-scripts.json. Una verificación que falla no detiene las siguientes: el resumen
# final lo dice y el comando termina con error.
#
# Uso: scripts/etapa2/probar.sh [--limpio]
#   MEDICITAS_PERMITIR_FALLAS vale 1 por defecto (solo para esta corrida), para que también corra la prueba de la
#   falla simulada del DAG. Con MEDICITAS_PERMITIR_FALLAS=0 esa prueba se salta y la matriz lo muestra.
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
source scripts/etapa2/lib.sh

export MEDICITAS_PERMITIR_FALLAS="${MEDICITAS_PERMITIR_FALLAS:-1}"
EVIDENCIAS=docs/etapa2/evidencias
mkdir -p "$EVIDENCIAS/scripts" "$EVIDENCIAS/tmp"
resultados=()
fallaron=()

# correr <nombre> <requisitos separados por comas> <qué verifica> <comando...>
# El registro queda sin colores en evidencias/scripts/<nombre>.txt. Si no hay requisitos, es un paso de preparación:
# su registro va a evidencias/tmp/ y no entra a la matriz.
correr() {
    local nombre=$1 codigos=$2 descripcion=$3 estado=passed registro
    shift 3
    if [[ -n "$codigos" ]]; then registro="$EVIDENCIAS/scripts/$nombre.txt"; else registro="$EVIDENCIAS/tmp/$nombre.txt"; fi
    paso "$descripcion"
    if ! "$@" 2>&1 | sed -u 's/\x1b\[[0-9;]*m//g' | tee "$registro"; then
        estado=failed
        fallaron+=("$nombre")
        printf '\033[1;31m    FALLA\033[0m %s (registro en %s)\n' "$nombre" "$registro" >&2
    fi
    if [[ -n "$codigos" ]]; then
        local lista
        lista=$(printf '"%s", ' ${codigos//,/ })
        resultados+=("  {\"prueba\": \"$1\", \"codigos\": [${lista%, }], \"resultado\": \"$estado\", \"descripcion\": \"$descripcion\", \"evidencia\": \"evidencias/scripts/$nombre.txt\"}")
    fi
}

if [[ "${1:-}" == "--limpio" ]]; then
    paso "1. Instalación limpia (down -v && up --build -d)"
    docker compose down -v --remove-orphans
    docker compose up --build -d
else
    paso "1. Verificando que la pila esté levantada y sana"
    docker compose up --build -d
fi
esperar_sano db olap-db hive-metastore spark-thrift airflow-apiserver airflow-scheduler superset gateway keycloak

correr control "" "2. Carga del conjunto de control con el DAG real" \
    scripts/etapa2/control.sh
correr pytest "" "3. Suite completa pytest (unitarias + integración + Superset + CA2 + privacidad)" \
    scripts/etapa2/pruebas.sh
correr red-superset "E2-10,CA7" "Superset solo resuelve spark-thrift: no alcanza db, hive-metastore ni olap-db" \
    scripts/etapa2/test_red_superset.sh
correr reinicio-ca1 "CA1,CA4,E2-8" "Tras reiniciar metastore, Thrift y Superset: bi sigue bloqueada, recuperar completa y Superset conserva tablero y RLS" \
    scripts/etapa2/reinicio-ca1.sh
correr regresion-etapa1 "CA8" "Suite completa de la Etapa 1 (reservas, concurrencia, autenticación y aislamiento) en un proyecto aislado" \
    scripts/etapa2/regresion-etapa1.sh
correr rendimiento-rapido "E2-12,CA8" "El experimento A/B se reproduce: mismo resultado (hash) con y sin poda" \
    scripts/etapa2/rendimiento.sh --rapido
correr recursos "" "8. Registro de recursos (E2-11)" \
    scripts/etapa2/recursos.sh

paso "8. Exportando ctl.ejecucion y ctl.metrica_tarea"
ctl_sql() { docker compose exec -T olap-db psql -U olap_ctl -d medicitas_ctl -P pager=off -c "$1"; }
ctl_sql "SELECT run_id, modo, estado, inicio, fin FROM ctl.ejecucion ORDER BY inicio" > "$EVIDENCIAS/ctl-ejecuciones.txt"
ctl_sql "SELECT run_id, tarea, intento, leidos, aplicados, sin_cambio, duplicados, obsoletos, conflictos, cuarentena,
                inferidos, estado, round(extract(epoch FROM fin - inicio)::numeric, 1) AS segundos
           FROM ctl.metrica_tarea ORDER BY inicio, intento" > "$EVIDENCIAS/ctl-metricas.txt"
ok "evidencias en $EVIDENCIAS/ctl-ejecuciones.txt y ctl-metricas.txt"

paso "9. Matriz de trazabilidad (pytest + verificaciones en shell)"
{
    echo "["
    for i in "${!resultados[@]}"; do
        if (( i < ${#resultados[@]} - 1 )); then echo "${resultados[$i]},"; else echo "${resultados[$i]}"; fi
    done
    echo "]"
} > "$EVIDENCIAS/resultados-scripts.json"
if [[ -f "$EVIDENCIAS/resultados-pytest.json" ]]; then
    matriz_trazabilidad resultados-pytest.json resultados-scripts.json
else
    fallaron+=("matriz")
    printf '\033[1;31m    FALLA\033[0m %s\n' "pytest no dejó resultados: la matriz no se regeneró" >&2
fi

if (( ${#fallaron[@]} )); then
    falla "Falló: ${fallaron[*]} (registros en $EVIDENCIAS/scripts/ y $EVIDENCIAS/tmp/)"
fi
ok "Suite de aceptación CA1–CA8 completada en verde"
