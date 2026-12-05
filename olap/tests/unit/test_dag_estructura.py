"""Etapa 9: estructura del DAG medicitas_etl, sin servicios (solo se carga el archivo con DagBag)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

# En la imagen, los DAGs están en /opt/airflow/dags; en el repo, en olap/dags.
CARPETAS = [os.environ.get("MEDICITAS_DAGS", "/opt/airflow/dags"), str(Path(__file__).parents[2] / "dags")]
JOBS_SPARK = {"extraer", "transformar", "validar_staging"}


@pytest.fixture(scope="module")
def dag():
    from airflow.dag_processing.dagbag import DagBag

    carpeta = next(c for c in CARPETAS if Path(c, "medicitas_etl.py").is_file())
    bolsa = DagBag(dag_folder=carpeta)
    assert bolsa.import_errors == {}, bolsa.import_errors
    return bolsa.dags["medicitas_etl"]  # get_dag consultaría la base de Airflow


def anteriores(dag, tarea: str) -> set[str]:
    return set(dag.get_task(tarea).upstream_task_ids)


@pytest.mark.req("E2-6")
def test_dag_estructura(dag):
    """Programación, concurrencia, reintentos, dependencias, pool, reglas de disparo y parámetros del DAG."""
    assert dag.max_active_runs == 1
    assert dag.catchup is False
    assert dag.is_paused_upon_creation is True
    assert dag.timetable.expression == "0 */2 * * *"

    # Dependencias: la recuperación va primero, la rama decide si se extrae y la publicación sigue en orden.
    assert anteriores(dag, "asegurar_catalogo") == {"recuperar_publicacion"}
    assert anteriores(dag, "elegir_rama") == {"asegurar_catalogo"}
    assert anteriores(dag, "extraer") == {"elegir_rama"}
    assert anteriores(dag, "validar_lote_crudo") == {"extraer"}
    assert anteriores(dag, "transformar") == {"elegir_rama", "validar_lote_crudo"}
    cadena = ["transformar", "validar_staging", "cerrar_compuerta", "aplicar_particiones", "verificar_y_abrir",
              "limpiar_versiones", "registrar_ejecucion"]
    for anterior, siguiente in zip(cadena, cadena[1:]):
        assert anterior in anteriores(dag, siguiente), (anterior, siguiente)
    assert anteriores(dag, "vigilante") == {t.task_id for t in dag.tasks} - {"vigilante"}

    # Reglas de disparo y reintentos.
    assert dag.get_task("transformar").trigger_rule == "none_failed_min_one_success"
    assert dag.get_task("registrar_ejecucion").trigger_rule == "all_done"
    assert dag.get_task("vigilante").trigger_rule == "one_failed"
    assert dag.get_task("vigilante").retries == 0
    assert all(t.retries == 2 for t in dag.tasks if t.task_id != "vigilante")
    assert {t.task_id for t in dag.tasks if t.pool == "spark"} == JOBS_SPARK

    # Parámetros con su esquema JSON.
    esquema = {nombre: dag.params.get_param(nombre).schema for nombre in dag.params}
    assert esquema["modo"]["enum"] == ["incremental", "inicial", "reprocesar"]
    assert dag.params["modo"] == "incremental"
    assert esquema["lotes"]["items"] == {"type": "integer"}
    assert esquema["meses"]["items"]["pattern"] == "^[0-9]{4}-[0-9]{2}$"
    assert dag.params["falla_simulada"] == ""
