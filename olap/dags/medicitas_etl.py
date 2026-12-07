"""DAG medicitas_etl (Etapa 9, E2-6): extracción, transformación y publicación recuperable, cada 2 horas.

Las tareas se coordinan por la base de control (ctl), no por XCom: cada una mira en ctl qué hay pendiente (el lote
escrito, la publicación en curso) y lo retoma. Así una tarea que se reintenta, o una corrida nueva después de una
caída, sabe dónde quedó la anterior.

Los jobs de Spark corren con BashOperator, `python -m medicitas_olap <comando> --run-id {{ run_id }}`, igual que
scripts/etapa2/carga-inicial.sh: PySpark arranca Spark en modo local dentro del scheduler y el CLI cierra su sesión.
Todos usan el pool "spark" (un solo cupo): nunca hay dos JVM de Spark a la vez en la máquina. Las tareas de catálogo
y de compuerta van por PyHive hacia Thrift, sin JVM.

Detalle en docs/etapa2/dag.md.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG, Param, get_current_context, task

ENTORNO = "principal"
PARAMS = {
    "modo": Param("incremental", type="string", enum=["incremental", "inicial", "reprocesar"],
                  description="incremental: lo nuevo del OLTP. inicial: la carga histórica (checkpoint en 0). "
                              "reprocesar: rehace desde el crudo los meses o lotes indicados, sin extraer"),
    "lotes": Param([], type="array", items={"type": "integer"},
                   description="Solo con reprocesar: lotes ya aplicados que se vuelven a transformar"),
    "meses": Param([], type="array", items={"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}$"},
                   description="Solo con reprocesar: meses (YYYY-MM) que se reconstruyen desde todo el crudo aplicado"),
    "falla_simulada": Param("", type="string",
                            description="Punto de falla para demostrar reintentos y recuperación (por ejemplo "
                                        "publicacion.tras_primera_particion). Solo funciona si el contenedor tiene "
                                        "MEDICITAS_PERMITIR_FALLAS=1"),
}
# Cada job de Spark recibe la falla simulada por el entorno; append_env conserva JAVA_HOME y las cadenas de conexión.
ENTORNO_JOB = {"MEDICITAS_FALLA": "{{ params.falla_simulada }}"}


def _registrar(tarea: str, funcion, metrica_propia: bool = False):
    """Corre una tarea de Python: registra su métrica en ctl y deja una línea JSON de resumen en el log.

    metrica_propia: la función ya registra su métrica con conteos (validar_lote_crudo); aquí solo se registra si falla.
    """
    from medicitas_olap.ctl import Control
    from medicitas_olap.metricas import Conteos

    contexto = get_current_context()
    run_id, intento = contexto["run_id"], contexto["ti"].try_number
    if contexto["params"]["falla_simulada"]:
        os.environ["MEDICITAS_FALLA"] = contexto["params"]["falla_simulada"]
    control = Control()
    inicio, reloj = datetime.now(timezone.utc), time.monotonic()
    estado, resultado = "FALLIDA", None
    try:
        resultado = funcion(control, run_id)
        estado = "EXITOSA"
        return resultado
    except Exception as error:
        resultado = f"{type(error).__name__}: {error}"  # queda como detalle de la métrica FALLIDA
        raise
    finally:
        if not (metrica_propia and estado == "EXITOSA"):
            control.registrar_metrica(run_id, tarea, Conteos(), inicio, datetime.now(timezone.utc), estado, intento,
                                      detalle=None if resultado is None else str(resultado)[:2000])
        print(json.dumps({"tarea": tarea, "run_id": run_id, "intento": intento, "estado": estado,
                          "duracion_s": round(time.monotonic() - reloj, 1), "resultado": resultado}, default=str))


def _entorno():
    from medicitas_olap.config import ENTORNOS

    return ENTORNOS[ENTORNO]


def _en_curso(control, *estados: str) -> int | None:
    """La publicación en curso, si está en alguno de los estados indicados."""
    datos = control.publicacion_en_curso()
    return datos["publicacion_id"] if datos and datos["estado"] in estados else None


with DAG(
    dag_id="medicitas_etl",
    description="Extrae del OLTP, transforma en Spark y publica en el warehouse detrás de la compuerta de bi",
    schedule="0 */2 * * *",
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=True,
    params=PARAMS,
    default_args={
        "retries": 2,
        "retry_delay": timedelta(minutes=1),
        "retry_exponential_backoff": True,
        "max_retry_delay": timedelta(minutes=5),
    },
    tags=["medicitas", "etapa2"],
    doc_md=__doc__,
) as dag:

    @task
    def recuperar_publicacion() -> str:
        """Primera tarea: completa, revierte o descarta una publicación que quedó a medias, y abre la ejecución."""

        def hacer(control, run_id):
            from medicitas_olap.recuperacion import recuperar

            control.iniciar_ejecucion(run_id, get_current_context()["params"]["modo"])
            return recuperar(control, _entorno())

        return _registrar("recuperar_publicacion", hacer)

    @task
    def asegurar_catalogo() -> None:
        """Crea lo que falte del catálogo. Las vistas van con IF NOT EXISTS: no abre una compuerta cerrada."""

        def hacer(control, run_id):
            from medicitas_olap import catalogo

            catalogo.crear(ENTORNO)

        _registrar("asegurar_catalogo", hacer)

    @task.branch
    def elegir_rama() -> list[str]:
        """reprocesar no extrae: salta a transformar. transformar va siempre en la lista porque es hija directa de
        esta tarea, y una rama marca como saltada a toda hija que no devuelve."""
        modo = get_current_context()["params"]["modo"]
        return ["transformar"] if modo == "reprocesar" else ["extraer", "transformar"]

    extraer = BashOperator(
        task_id="extraer",
        bash_command="python -m medicitas_olap extraer --modo {{ params.modo }} --run-id {{ run_id }}",
        env=ENTORNO_JOB,
        append_env=True,
        pool="spark",
    )

    @task
    def validar_lote_crudo() -> int | None:
        """Valida el lote recién escrito contra su manifiesto y avanza el punto de control."""

        def hacer(control, run_id):
            from medicitas_olap.extraccion import validar_lote_crudo as validar

            lote = control.ultimo_lote_escrito()
            if lote is not None:
                validar(control, run_id, lote)
            return lote

        return _registrar("validar_lote_crudo", hacer, metrica_propia=True)

    transformar = BashOperator(
        task_id="transformar",
        bash_command=(
            "python -m medicitas_olap transformar --run-id {{ run_id }}"
            "{% if params.modo == 'reprocesar' and params.lotes %} --lotes {{ params.lotes | join(',') }}{% endif %}"
            "{% if params.modo == 'reprocesar' and params.meses %} --meses {{ params.meses | join(',') }}{% endif %}"
        ),
        env=ENTORNO_JOB,
        append_env=True,
        pool="spark",
        trigger_rule="none_failed_min_one_success",
    )

    validar_staging = BashOperator(
        task_id="validar_staging",
        bash_command="python -m medicitas_olap validar-staging --run-id {{ run_id }}",
        env=ENTORNO_JOB,
        append_env=True,
        pool="spark",
    )

    @task
    def cerrar_compuerta() -> int | None:
        """Bloquea las vistas bi. En un reintento (ya PUBLICANDO) vuelve a bloquearlas: es idempotente."""

        def hacer(control, run_id):
            from medicitas_olap import publicacion
            from medicitas_olap.bloqueo import exclusion_etl

            with exclusion_etl(control):
                if pub := _en_curso(control, "PREPARADA"):
                    publicacion.cerrar_compuerta(control, _entorno(), pub)
                elif pub := _en_curso(control, "PUBLICANDO"):
                    publicacion.bloquear_vistas(_entorno(), pub)
                return pub

        return _registrar("cerrar_compuerta", hacer)

    @task
    def aplicar_particiones() -> int | None:
        def hacer(control, run_id):
            from medicitas_olap import publicacion
            from medicitas_olap.bloqueo import exclusion_etl

            with exclusion_etl(control):
                if pub := _en_curso(control, "PUBLICANDO"):
                    publicacion.aplicar_particiones(control, _entorno(), pub)
                return pub

        return _registrar("aplicar_particiones", hacer)

    @task
    def verificar_y_abrir() -> int | None:
        def hacer(control, run_id):
            from medicitas_olap import publicacion
            from medicitas_olap.bloqueo import exclusion_etl

            with exclusion_etl(control):
                if pub := _en_curso(control, "PUBLICANDO"):
                    publicacion.verificar_y_abrir(control, _entorno(), pub)
                return pub

        return _registrar("verificar_y_abrir", hacer)

    @task
    def limpiar_versiones() -> int:
        def hacer(control, run_id):
            from medicitas_olap import publicacion

            return len(publicacion.limpiar_versiones(_entorno(), conservar=3))

        return _registrar("limpiar_versiones", hacer)

    @task(trigger_rule="all_done")
    def registrar_ejecucion() -> str:
        """Cierra ctl.ejecucion. Corre siempre (all_done): una corrida fallida también queda registrada."""
        from medicitas_olap.ctl import Control

        run_id = get_current_context()["run_id"]
        estado = Control().cerrar_ejecucion(run_id)
        print(json.dumps({"tarea": "registrar_ejecucion", "run_id": run_id, "estado": estado}))
        return estado

    @task(trigger_rule="one_failed", retries=0)
    def vigilante() -> None:
        """Si alguna tarea falló, falla: así la corrida queda failed aunque registrar_ejecucion haya terminado bien.

        Es el patrón "watcher" de Airflow: un callback de DAG corre en el dag-processor y sin reintentos, así que no
        sirve para marcar la corrida. Si nada falla, esta tarea queda saltada (skipped) y la corrida, exitosa.
        También deja ctl.ejecucion en FALLIDA: cubre la tarea que murió sin registrar su métrica (por ejemplo, el
        sistema mató al job por memoria)."""
        from medicitas_olap.ctl import Control

        Control().cerrar_ejecucion(get_current_context()["run_id"], "FALLIDA")
        raise RuntimeError("una tarea de la corrida falló: ver la tarea en rojo y ctl.metrica_tarea")

    inicio = recuperar_publicacion()
    rama = elegir_rama()
    validado = validar_lote_crudo()
    final = registrar_ejecucion()
    inicio >> asegurar_catalogo() >> rama >> [extraer, transformar]
    extraer >> validado >> transformar
    publicado = cerrar_compuerta()
    aplicado = aplicar_particiones()
    abierto = verificar_y_abrir()
    limpio = limpiar_versiones()
    transformar >> validar_staging >> publicado >> aplicado >> abierto >> limpio >> final
    guardia = vigilante()
    for tarea in dag.tasks:
        if tarea is not guardia.operator:
            tarea >> guardia  # el vigilante mira a todas las demás
