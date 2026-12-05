#!/usr/bin/env bash
# =============================================================================
# Dispara el DAG medicitas_etl por la API REST v2 de Airflow, espera a que termine y muestra cada tarea (Etapa 9).
# Uso: scripts/etapa2/ejecutar-dag.sh                                     (corrida incremental)
#      scripts/etapa2/ejecutar-dag.sh '{"modo": "inicial"}'                (carga histórica)
#      scripts/etapa2/ejecutar-dag.sh '{"modo": "reprocesar", "meses": ["2025-01"]}'
#      scripts/etapa2/ejecutar-dag.sh '{"falla_simulada": "publicacion.tras_primera_particion"}'
#        (la falla solo ocurre si la pila se levantó con MEDICITAS_PERMITIR_FALLAS=1)
#      scripts/etapa2/ejecutar-dag.sh --activar                            (solo despausa y espera; no dispara)
# Sale con 0 si la corrida terminó en success y con 1 si terminó en failed.
# Si el DAG estaba pausado, primero espera la corrida programada que Airflow crea al despausarlo: si no, esa corrida
# (incremental desde el punto de control 0, o sea una carga completa) correría antes que la pedida.
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
source scripts/etapa2/lib.sh

activar=0
if [[ "${1:-}" == "--activar" ]]; then activar=1; shift; fi
conf="${1:-{\}}"
leer_env() { grep -E "^$1=" .env | tail -1 | cut -d= -f2-; }
esperar_sano airflow-apiserver airflow-scheduler airflow-dag-processor >/dev/null

if [[ $activar -eq 1 ]]; then paso "Activación de medicitas_etl (sin disparar)"; else paso "Disparo de medicitas_etl con conf $conf"; fi
# El cliente corre en el scheduler (tiene requests y llega al api-server por la red interna de Compose).
docker compose exec -T \
    -e AIRFLOW_USUARIO="$(leer_env AIRFLOW_ADMIN_USER)" -e AIRFLOW_PASSWORD="$(leer_env AIRFLOW_ADMIN_PASSWORD)" \
    -e CONF="$conf" -e ACTIVAR="$activar" airflow-scheduler python - <<'PY'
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

def activas():
    filtro = "&".join(f"state={e}" for e in ("queued", "running"))
    return api.get(f"{URL}/api/v2/dags/{DAG}/dagRuns?limit=100&{filtro}", timeout=30).json()["dag_runs"]


pausado = api.get(f"{URL}/api/v2/dags/{DAG}", timeout=30).json()["is_paused"]
api.patch(f"{URL}/api/v2/dags/{DAG}", json={"is_paused": False}, timeout=30).raise_for_status()
if pausado or os.environ["ACTIVAR"] == "1":
    # La corrida programada aparece unos segundos después de despausar (catchup=False: solo la del último intervalo).
    limite = time.monotonic() + (90 if pausado else 0)
    while pausado and not api.get(f"{URL}/api/v2/dags/{DAG}/dagRuns?limit=1", timeout=30).json()["dag_runs"]:
        if time.monotonic() > limite:
            break
        time.sleep(5)
    while activas():
        print("    esperando a que terminen las corridas en curso", flush=True)
        time.sleep(15)
if os.environ["ACTIVAR"] == "1":
    print("    DAG activo y sin corridas en curso")
    sys.exit(0)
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
