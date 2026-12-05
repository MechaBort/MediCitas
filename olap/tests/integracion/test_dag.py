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
from tests.airflow import ESPERA_MAXIMA_S, abrir_api, corridas, correr, disparar, esperar, tareas
from tests.conftest import CTL_DSN, crear_cita

# El cliente de la API REST v2 está en tests/airflow.py (lo comparte la Etapa 10).


@pytest.fixture(scope="module")
def api() -> requests.Session:
    """Sesión con el token JWT del administrador, el DAG despausado y sin corridas activas."""
    return abrir_api()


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


@pytest.fixture(scope="module")  # mismo alcance que api: así se evalúa antes y salta sin tocar Airflow
def fallas_permitidas() -> None:
    """La falla simulada solo ocurre si la pila se levantó con MEDICITAS_PERMITIR_FALLAS=1 (compose se lo pasa también a
    olap-tests como AIRFLOW_FALLAS_PERMITIDAS). Sin eso la corrida terminaría bien y la prueba daría un falso rojo: se
    salta con el motivo a la vista."""
    if os.environ.get("AIRFLOW_FALLAS_PERMITIDAS") != "1":
        pytest.skip("levantar la pila con MEDICITAS_PERMITIR_FALLAS=1 para probar la falla simulada")


@pytest.mark.req("E2-6")
def test_tarea_fallida_no_aparenta_exito(fallas_permitidas, api, control, cargado, owner_modulo):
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
