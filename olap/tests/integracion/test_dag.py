"""Etapa 9: el DAG medicitas_etl de punta a punta, disparado por la API REST v2 de Airflow (E2-6).

Necesita la pila completa con Airflow y fallas permitidas en el scheduler:
    MEDICITAS_PERMITIR_FALLAS=1 docker compose up -d
    docker compose --profile test run --rm olap-tests tests/integracion/test_dag.py
Cada corrida real tarda minutos (Spark en modo local), así que las pruebas comparten corridas cuando pueden.
"""

from __future__ import annotations

import os
import time

import psycopg
import pytest
import requests

from medicitas_olap import thrift
from medicitas_olap.ctl import Control
from tests.conftest import CTL_DSN, crear_cita

URL = os.environ.get("AIRFLOW_URL", "http://airflow-apiserver:8080").rstrip("/")
DAG = "medicitas_etl"
ESPERA_MAXIMA_S = 1800


# --- Cliente mínimo de la API REST v2 --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def api() -> requests.Session:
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
    run_id = disparar(api, **conf)
    return run_id, esperar(api, run_id)


# --- Estado del warehouse ----------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def control() -> Control:
    return Control(CTL_DSN, "ctl")


@pytest.fixture(scope="module")
def cargado(api, control) -> None:
    """El warehouse tiene la carga inicial: si el punto de control está en 0, la hace el propio DAG."""
    if control.checkpoint() == 0:
        _, estado = correr(api, modo="inicial")
        assert estado == "success"


def en_bi(cita_id: int, clinica: str | None = None) -> int:
    filtro = f" AND clinica_codigo = '{clinica}'" if clinica else ""
    return thrift.consultar(f"SELECT count(*) FROM bi.v_citas WHERE cita_id = {cita_id}{filtro}")[0][0]


def huella(mes: str) -> str:
    """Hash del contenido de una partición (sin lote_aplicado, que dice de dónde vino la fila y no qué contiene)."""
    columnas = [fila[0] for fila in thrift.consultar("DESCRIBE wh.fact_cita") if fila[0] and not fila[0].startswith("#")]
    columnas = [c for c in dict.fromkeys(columnas) if c not in ("lote_aplicado", "mes_atencion")]
    fila = thrift.consultar(
        f"SELECT sha2(concat_ws(',', sort_array(collect_list(sha2(to_json(struct({', '.join(columnas)})), 256)))), 256)"
        f" FROM wh.fact_cita WHERE mes_atencion = '{mes}'"
    )
    return fila[0][0]


def ubicacion(mes: str) -> str:
    filas = thrift.consultar(f"DESCRIBE FORMATTED wh.fact_cita PARTITION (mes_atencion='{mes}')")
    return next(f[1].strip() for f in filas if (f[0] or "").strip() == "Location")


@pytest.fixture(scope="module")
def corrida_incremental(api, cargado, owner_modulo) -> tuple[str, str, object]:
    """Una corrida incremental manual con una cita nueva en el OLTP. La comparten dos pruebas."""
    cita = crear_cita(owner_modulo)
    run_id, estado = correr(api)
    return run_id, estado, cita


@pytest.fixture(scope="module")
def owner_modulo():
    from tests.conftest import OWNER_DSN

    with psycopg.connect(OWNER_DSN, autocommit=True) as conexion:
        yield conexion


# --- Pruebas -------------------------------------------------------------------------------------------------------


@pytest.mark.req("E2-6", "CA2")
def test_corrida_manual_incremental_exitosa(api, corrida_incremental):
    """Una corrida manual extrae la cita nueva, la publica y la deja visible en bi.v_citas."""
    run_id, estado, cita = corrida_incremental
    assert estado == "success"
    estados = {t: d["state"] for t, d in tareas(api, run_id).items()}
    assert estados.pop("vigilante") == "skipped", "sin fallas, el vigilante no corre"
    assert set(estados.values()) == {"success"}, estados
    assert en_bi(cita.cita_id) == 1


@pytest.mark.req("E2-6")
def test_metricas_registradas(api, control, corrida_incremental):
    """Cada tarea deja su métrica en ctl y la ejecución queda cerrada; meta_ejecucion las publica."""
    run_id, _, _ = corrida_incremental
    metricas = {m["tarea"]: m for m in control.metricas(run_id)}
    esperadas = {"recuperar_publicacion", "asegurar_catalogo", "extraer", "validar_lote_crudo", "transformar",
                 "validar_staging", "cerrar_compuerta", "aplicar_particiones", "verificar_y_abrir",
                 "limpiar_versiones"}
    assert esperadas <= set(metricas), esperadas - set(metricas)
    assert {m["estado"] for m in metricas.values()} == {"EXITOSA"}
    assert metricas["extraer"]["leidos"] >= 1 and metricas["transformar"]["aplicados"] >= 1
    assert control.ejecucion(run_id)["estado"] == "EXITOSA"
    filas = thrift.consultar(f"SELECT count(*) FROM wh.meta_ejecucion WHERE run_id = '{run_id}'")[0][0]
    assert filas >= len(esperadas) - 3, "las métricas hasta la publicación quedan en meta_ejecucion"


@pytest.mark.req("E2-6", "E2-4")
def test_reprocesar_periodo_sin_editar_codigo(api, cargado):
    """Reprocesar un mes desde el crudo, solo con parámetros, deja la partición idéntica en una versión nueva."""
    mes = thrift.consultar("SELECT max(mes_atencion) FROM wh.fact_cita")[0][0]
    antes, ubicacion_antes = huella(mes), ubicacion(mes)

    run_id, estado = correr(api, modo="reprocesar", meses=[mes])

    assert estado == "success"
    assert tareas(api, run_id)["extraer"]["state"] == "skipped", "reprocesar no extrae"
    assert ubicacion(mes) != ubicacion_antes, "la partición se reconstruyó"
    assert huella(mes) == antes


@pytest.mark.req("E2-6")
def test_tarea_fallida_no_aparenta_exito(api, control, cargado, owner_modulo):
    """Una falla en aplicar_particiones agota los reintentos y deja la corrida failed con bi bloqueada. La
    corrida siguiente recupera la publicación primero y todo queda visible."""
    cita = crear_cita(owner_modulo)
    run_id, estado = correr(api, falla_simulada="publicacion.tras_primera_particion")

    assert estado == "failed"
    estados = tareas(api, run_id)
    assert estados["aplicar_particiones"]["state"] == "failed"
    assert estados["aplicar_particiones"]["try_number"] == 3, "dos reintentos"
    assert estados["verificar_y_abrir"]["state"] == "upstream_failed"
    assert estados["registrar_ejecucion"]["state"] == "success"
    assert estados["vigilante"]["state"] == "failed"
    assert control.ejecucion(run_id)["estado"] == "FALLIDA"
    with pytest.raises(Exception, match="publicación en curso"):
        thrift.consultar("SELECT count(*) FROM bi.v_citas")

    siguiente, estado = correr(api)

    assert estado == "success"
    recuperacion = next(m for m in control.metricas(siguiente) if m["tarea"] == "recuperar_publicacion")
    assert recuperacion["detalle"] == "COMPLETADA"
    assert en_bi(cita.cita_id) == 1


@pytest.mark.req("E2-6")
def test_no_hay_corridas_solapadas(api, cargado):
    """Dos corridas disparadas juntas no corren a la vez (max_active_runs=1): la segunda espera en cola."""
    primera, segunda = disparar(api), disparar(api)
    limite = time.monotonic() + 2 * ESPERA_MAXIMA_S
    maximo = 0
    while {r["dag_run_id"] for r in corridas(api, "queued", "running")} & {primera, segunda}:
        maximo = max(maximo, len(corridas(api, "running")))
        assert time.monotonic() < limite
        time.sleep(5)
    assert maximo == 1
    assert esperar(api, primera) == esperar(api, segunda) == "success"
