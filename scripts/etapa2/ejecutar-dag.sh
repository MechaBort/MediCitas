#!/usr/bin/env bash
# =============================================================================
# Dispara el DAG medicitas_etl por la API REST v2 de Airflow, espera a que termine y muestra cada tarea (Etapa 9).
# Uso: scripts/etapa2/ejecutar-dag.sh                                     (corrida incremental)
#      scripts/etapa2/ejecutar-dag.sh '{"modo": "inicial"}'                (carga histórica)
#      scripts/etapa2/ejecutar-dag.sh '{"modo": "reprocesar", "meses": ["2025-01"]}'
#      scripts/etapa2/ejecutar-dag.sh '{"falla_simulada": "publicacion.tras_primera_particion"}'
#        (la falla solo ocurre si la pila se levantó con MEDICITAS_PERMITIR_FALLAS=1)
# Sale con 0 si la corrida terminó en success y con 1 si terminó en failed.
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
source scripts/etapa2/lib.sh

conf="${1:-{\}}"
leer_env() { grep -E "^$1=" .env | tail -1 | cut -d= -f2-; }
esperar_sano airflow-apiserver airflow-scheduler airflow-dag-processor >/dev/null

paso "Disparo de medicitas_etl con conf $conf"
# El cliente corre en el scheduler (tiene requests y llega al api-server por la red interna de Compose).
docker compose exec -T \
    -e AIRFLOW_USUARIO="$(leer_env AIRFLOW_ADMIN_USER)" -e AIRFLOW_PASSWORD="$(leer_env AIRFLOW_ADMIN_PASSWORD)" \
    -e CONF="$conf" airflow-scheduler python - <<'PY'
import json, os, sys, time
import requests

URL, DAG = "http://airflow-apiserver:8080", "medicitas_etl"
token = requests.post(f"{URL}/auth/token", timeout=30,
                      json={"username": os.environ["AIRFLOW_USUARIO"], "password": os.environ["AIRFLOW_PASSWORD"]})
token.raise_for_status()
api = requests.Session()
api.headers["Authorization"] = f"Bearer {token.json()['access_token']}"
limite = time.monotonic() + 300
while api.get(f"{URL}/api/v2/dags/{DAG}", timeout=30).status_code == 404:  # el dag-processor todavía no lo cargó
    if time.monotonic() > limite:
        sys.exit("el DAG medicitas_etl no apareció en Airflow")
    time.sleep(5)
# Las corridas de un DAG pausado se quedan en cola: hay que despausarlo. Se deja activo (no se vuelve a pausar),
# porque al despausar Airflow puede crear la corrida programada del último intervalo, y pausado esa quedaría en
# cola para siempre. Con max_active_runs=1 nunca corren dos a la vez.
api.patch(f"{URL}/api/v2/dags/{DAG}", json={"is_paused": False}, timeout=30).raise_for_status()
respuesta = api.post(f"{URL}/api/v2/dags/{DAG}/dagRuns", timeout=30,
                     json={"logical_date": None, "conf": json.loads(os.environ["CONF"])})
respuesta.raise_for_status()
run_id = respuesta.json()["dag_run_id"]
print(f"    corrida {run_id}", flush=True)
vistos = {}
while True:
    estado = api.get(f"{URL}/api/v2/dags/{DAG}/dagRuns/{run_id}", timeout=30).json()["state"]
    tareas = api.get(f"{URL}/api/v2/dags/{DAG}/dagRuns/{run_id}/taskInstances?limit=100", timeout=30).json()
    for t in tareas["task_instances"]:
        clave = (t["state"], t["try_number"])
        if t["state"] and vistos.get(t["task_id"]) != clave:
            vistos[t["task_id"]] = clave
            print(f"    {t['task_id']:<24} {t['state']:<16} intento {t['try_number']}", flush=True)
    if estado in ("success", "failed"):
        break
    time.sleep(10)
print(f"    estado final: {estado}")
sys.exit(0 if estado == "success" else 1)
PY
