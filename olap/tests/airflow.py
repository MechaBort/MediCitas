"""Cliente mínimo de la API REST v2 de Airflow para las pruebas que disparan el DAG medicitas_etl (Etapas 9 y 10).

Lo usan test_dag.py y test_conciliacion.py. Sin Airflow levantado, abrir_api() salta la prueba con el motivo a la
vista: la regresión normal corre solo con la base, el metastore y Thrift.
"""

from __future__ import annotations

import os
import time

import pytest
import requests

URL = os.environ.get("AIRFLOW_URL", "http://airflow-apiserver:8080").rstrip("/")
DAG = "medicitas_etl"
ESPERA_MAXIMA_S = 1800


# --- Cliente mínimo de la API REST v2 --------------------------------------------------------------------------


def abrir_api() -> requests.Session:
    """Sesión con el token JWT del administrador. Despausa el DAG y espera a que no haya corridas activas.

    Sin Airflow (la regresión corre con base, metastore y Thrift nada más) el módulo se salta, con el motivo a la vista.
    """
    try:
        requests.get(f"{URL}/api/v2/version", timeout=5)
    except requests.ConnectionError:
        pytest.skip(f"Airflow no responde en {URL}: levantar la pila completa para probar el DAG")
    token = requests.post(f"{URL}/auth/token", timeout=30, json={
        "username": os.environ.get("AIRFLOW_USUARIO", "admin"),
        "password": os.environ["AIRFLOW_PASSWORD"],
    })
    token.raise_for_status()
    sesion = requests.Session()
    sesion.headers["Authorization"] = f"Bearer {token.json()['access_token']}"
    limite = time.monotonic() + 300
    while sesion.get(f"{URL}/api/v2/dags/{DAG}", timeout=30).status_code == 404:  # el dag-processor lo carga
        assert time.monotonic() < limite, "el DAG no apareció en Airflow"
        time.sleep(5)
    pausado = sesion.get(f"{URL}/api/v2/dags/{DAG}", timeout=30).json()["is_paused"]
    sesion.patch(f"{URL}/api/v2/dags/{DAG}", json={"is_paused": False}, timeout=30).raise_for_status()
    if pausado:
        # Al despausar, el scheduler crea la corrida programada del último intervalo (catchup=False) unos segundos
        # después. Se espera a que aparezca: si no, la prueba pediría una carga inicial que esa corrida ya hace.
        limite = time.monotonic() + 120
        while not corridas(sesion) and time.monotonic() < limite:
            time.sleep(5)
    esperar_sin_corridas(sesion)
    return sesion


def corridas(api: requests.Session, *estados: str) -> list[dict]:
    filtro = "".join(f"&state={e}" for e in estados)
    respuesta = api.get(f"{URL}/api/v2/dags/{DAG}/dagRuns?limit=100&order_by=-start_date{filtro}", timeout=30)
    respuesta.raise_for_status()
    return respuesta.json()["dag_runs"]


def esperar_sin_corridas(api: requests.Session) -> None:
    """Espera a que terminen las corridas en curso (por ejemplo, la programada que crea despausar el DAG)."""
    limite = time.monotonic() + ESPERA_MAXIMA_S
    while corridas(api, "queued", "running"):
        assert time.monotonic() < limite, "quedaron corridas activas"
        time.sleep(10)


def disparar(api: requests.Session, **conf) -> str:
    """Dispara una corrida manual (logical_date null: no ocupa un intervalo del cron). Devuelve su run_id."""
    respuesta = api.post(f"{URL}/api/v2/dags/{DAG}/dagRuns", json={"logical_date": None, "conf": conf}, timeout=30)
    respuesta.raise_for_status()
    return respuesta.json()["dag_run_id"]


def esperar(api: requests.Session, run_id: str) -> str:
    limite = time.monotonic() + ESPERA_MAXIMA_S
    while True:
        estado = api.get(f"{URL}/api/v2/dags/{DAG}/dagRuns/{run_id}", timeout=30).json()["state"]
        if estado in ("success", "failed"):
            return estado
        assert time.monotonic() < limite, f"la corrida {run_id} no terminó a tiempo"
        time.sleep(10)


def tareas(api: requests.Session, run_id: str) -> dict[str, dict]:
    respuesta = api.get(f"{URL}/api/v2/dags/{DAG}/dagRuns/{run_id}/taskInstances?limit=100", timeout=30)
    respuesta.raise_for_status()
    return {t["task_id"]: t for t in respuesta.json()["task_instances"]}


def correr(api: requests.Session, **conf) -> tuple[str, str]:
    """Dispara una corrida manual con conf y espera a que termine. Devuelve (run_id, estado)."""
    run_id = disparar(api, **conf)
    return run_id, esperar(api, run_id)
