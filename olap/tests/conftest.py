"""Fixtures comunes de las pruebas de la Etapa 2.

Conexiones al OLTP con cada rol real:
  - mc_owner: solo para PREPARAR y VERIFICAR datos (como tests/integration/db.js de la Etapa 1).
  - mc_olap_extract: la cuenta de extracción, para probar el contrato con sus permisos reales.
  - mc_agenda_svc: un servicio de la Etapa 1, para comprobar lo que NO puede hacer.
"""

from __future__ import annotations

import json
import os
import random
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import psycopg
import pytest

from medicitas_olap import ctl

OWNER_DSN = os.environ.get("OLTP_OWNER_DSN", "postgresql://mc_owner:mc_owner_dev@localhost:5432/medicitas")
EXTRACT_DSN = os.environ.get(
    "OLTP_EXTRACT_DSN", "postgresql://mc_olap_extract:mc_olap_extract_dev@localhost:5432/medicitas"
)
AGENDA_SVC_DSN = os.environ.get(
    "OLTP_AGENDA_SVC_DSN", "postgresql://mc_agenda_svc:mc_agenda_svc_dev@localhost:5432/medicitas"
)
CTL_DSN = os.environ.get("OLAP_CTL_DSN", "postgresql://olap_ctl:olap_ctl_dev@localhost:5432/medicitas_ctl")


# --- Matriz de trazabilidad -----------------------------------------------------------------------------------
# Cada prueba declara con @pytest.mark.req(...) los requisitos que cubre. Al terminar, si MEDICITAS_RESULTADOS
# indica un archivo, se escribe ahí una lista JSON con prueba, requisitos, descripción y resultado. La matriz
# (tests/herramientas/matriz.py) se arma desde ese archivo, así nunca se escribe a mano.
_pruebas: dict[str, dict] = {}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        codigos = [c for marca in item.iter_markers("req") for c in marca.args]
        funcion = getattr(item, "function", None)
        doc = (funcion.__doc__ or "").strip().splitlines() if funcion else []
        _pruebas[item.nodeid] = {
            "prueba": item.nodeid,
            "codigos": codigos,
            "descripcion": doc[0] if doc else "",
            "resultado": "no ejecutada",
        }


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    prueba = _pruebas.get(report.nodeid)
    if prueba is None:
        return
    if report.when == "call" or report.outcome != "passed":
        # Un fallo en la preparación (setup) también cuenta como fallo de la prueba.
        if prueba["resultado"] in ("no ejecutada", "passed"):
            prueba["resultado"] = report.outcome


def pytest_sessionfinish(session: pytest.Session) -> None:
    destino = os.environ.get("MEDICITAS_RESULTADOS")
    if destino:
        with open(destino, "w", encoding="utf-8") as archivo:
            json.dump(list(_pruebas.values()), archivo, ensure_ascii=False, indent=1)


# --- Base de control temporal ---------------------------------------------------------------------------------


@pytest.fixture
def control() -> Iterator[ctl.Control]:
    """Una base de control nueva por prueba: un esquema propio, creado con el mismo migrador y borrado al final."""
    esquema = f"ctl_prueba_{uuid.uuid4().hex[:10]}"
    ctl.migrar(CTL_DSN, esquema)
    yield ctl.Control(CTL_DSN, esquema)
    with psycopg.connect(CTL_DSN, autocommit=True) as conexion:
        conexion.execute(f"DROP SCHEMA {esquema} CASCADE")


# --- Spark local ----------------------------------------------------------------------------------------------


@pytest.fixture(scope="session")
def spark():
    """Sesión Spark local para pruebas unitarias de transformaciones: sin metastore (catálogo en memoria).

    Toma el resto de la configuración del mismo SPARK_CONF_DIR que los jobs (zona horaria UTC incluida).
    """
    from pyspark.sql import SparkSession

    sesion = (
        SparkSession.builder.appName("medicitas-pruebas")
        .master("local[2]")
        .config("spark.sql.catalogImplementation", "in-memory")
        # Datos de prueba diminutos: una partición por shuffle, sin re-planificación adaptativa y sin generar código,
        # que aquí solo agregan tareas, planificación y compilación a cada consulta.
        .config("spark.sql.shuffle.partitions", "1")
        .config("spark.default.parallelism", "2")
        .config("spark.sql.adaptive.enabled", "false")
        .config("spark.sql.codegen.wholeStage", "false")
        .config("spark.ui.enabled", "false")
        # La sesión vive toda la suite (~40 corridas de aplicar). Spark guarda el plan de cada consulta en su
        # historial aunque la UI esté apagada (1000 por defecto) y, con 1 GB, el recolector de basura de Java terminaba
        # ocupando casi toda la CPU (2026-12-05). Historial corto y 2 GB de memoria.
        .config("spark.driver.memory", "2g")
        .config("spark.sql.ui.retainedExecutions", "20")
        .config("spark.ui.retainedJobs", "50")
        .config("spark.ui.retainedStages", "50")
        .getOrCreate()
    )
    yield sesion
    sesion.stop()


@pytest.fixture(autouse=True)
def _liberar_memoria_spark(request):
    """Después de cada prueba que usó Spark, libera lo que dejó en memoria la sesión compartida.

    Las pruebas llaman ejecutar.aplicar directamente, y aplicar guarda en caché tablas intermedias que en producción
    libera transformar (clearCache). Además, ejecutar.publicado congela cada estado con localCheckpoint, y Spark solo
    suelta esos bloques cuando Java recolecta basura (por defecto, cada 30 minutos). Sin esta limpieza la memoria se
    acumula prueba tras prueba: la suite se vuelve cada vez más lenta y, pasada la media hora, una prueba cualquiera
    falla con SparkOutOfMemoryError (2026-12-05).
    """
    yield
    if "spark" not in request.fixturenames:
        return
    import gc

    sesion = request.getfixturevalue("spark")
    sesion.catalog.clearCache()
    gc.collect()                    # suelta en Python las referencias a los DataFrames de la prueba
    sesion._jvm.System.gc()         # y en Java, para que Spark libere los bloques de esos localCheckpoint


@pytest.fixture
def instantanea_hechos(spark):
    """Función que resume el contenido de fact_cita en un hash: recibe un DataFrame o el nombre de una base.

    Excluye lote_aplicado, que dice de qué lote salió la fila y no qué contiene: así una carga inicial y una inicial
    más un incremental se pueden comparar. Se calcula en Spark (un hash por fila, ordenados); al driver solo llega
    el hash final. Se comparan hashes, no bytes de archivos.
    """
    from pyspark.sql import functions as F

    from medicitas_olap import catalogo

    columnas = [nombre for nombre, _ in catalogo.columnas("fact_cita") if nombre != "lote_aplicado"]

    def calcular(fuente) -> str:
        df = spark.table(f"{fuente}.fact_cita") if isinstance(fuente, str) else fuente
        por_fila = df.select(F.sha2(F.to_json(F.struct(*columnas)), 256).alias("h"))
        return por_fila.agg(F.sha2(F.concat_ws(",", F.sort_array(F.collect_list("h"))), 256)).first()[0]

    return calcular


@pytest.fixture
def owner() -> Iterator[psycopg.Connection]:
    with psycopg.connect(OWNER_DSN, autocommit=True) as conexion:
        yield conexion


@pytest.fixture
def extractor() -> Iterator[psycopg.Connection]:
    with psycopg.connect(EXTRACT_DSN, autocommit=True) as conexion:
        yield conexion


@pytest.fixture
def agenda_svc() -> Iterator[psycopg.Connection]:
    with psycopg.connect(AGENDA_SVC_DSN, autocommit=True) as conexion:
        yield conexion


@dataclass(frozen=True)
class Cita:
    cita_id: int
    clinica_id: int
    profesional_id: int
    servicio_id: int
    paciente_id: int


def crear_cita(conexion: psycopg.Connection, clinica_id: int = 1, profesional_id: int | None = None) -> Cita:
    """Crea una cita reservada en un día futuro libre del profesional, con su bloque de horario.

    El día se elige entre 2 y 24 meses adelante (no a 100 años como en la Etapa 1), para que las citas de prueba
    caigan en periodos razonables cuando el ETL las cargue. Lo registra el usuario Sistema (user_id 1).
    profesional_id: el profesional de la cita (la prueba SCD2 necesita dos citas del mismo); si falta, uno al azar.
    """
    profesional_id, servicio_id = conexion.execute(
        """SELECT spp.professional_id, spp.service_id
             FROM services_per_professionals spp
             JOIN services s ON s.service_id = spp.service_id AND s.is_active
             JOIN users u ON u.user_id = spp.professional_id AND u.is_active
             JOIN professionals p ON p.user_id = u.user_id AND p.is_active
            WHERE spp.clinic_id = %s AND spp.is_active AND (%s::int IS NULL OR spp.professional_id = %s)
            ORDER BY random() LIMIT 1""",
        (clinica_id, profesional_id, profesional_id),
    ).fetchone()
    paciente_id = conexion.execute(
        "SELECT patient_id FROM patients WHERE clinic_id = %s AND is_active ORDER BY random() LIMIT 1", (clinica_id,)
    ).fetchone()[0]
    fila = conexion.execute(
        """SELECT d::date FROM (SELECT current_date + 60 + (random() * 660)::int AS d FROM generate_series(1, 50)) c
            WHERE NOT EXISTS (SELECT 1 FROM professional_schedules s
                               WHERE s.professional_id = %s
                                 AND s.period && tstzrange((d - 1)::timestamptz, (d + 2)::timestamptz))
            LIMIT 1""",
        (profesional_id,),
    ).fetchone()
    assert fila, "no se encontró un día libre para la prueba"
    dia = fila[0]
    with conexion.transaction():
        conexion.execute(
            """INSERT INTO professional_schedules (clinic_id, professional_id, period, updated_by)
               SELECT %s, %s, tstzrange((%s::date + time '08:00') AT TIME ZONE time_zone,
                                        (%s::date + time '12:00') AT TIME ZONE time_zone), 1
                 FROM clinics WHERE clinic_id = %s""",
            (clinica_id, profesional_id, dia, dia, clinica_id),
        )
        hora = random.choice(["08:00", "09:00", "10:00", "11:00"])
        cita_id = conexion.execute(
            """INSERT INTO appointments (clinic_id, patient_id, professional_id, service_id, period, updated_by)
               SELECT %s, %s, %s, %s, tstzrange((%s::date + %s::time) AT TIME ZONE time_zone, NULL), 1
                 FROM clinics WHERE clinic_id = %s
               RETURNING appointment_id""",
            (clinica_id, paciente_id, profesional_id, servicio_id, dia, hora, clinica_id),
        ).fetchone()[0]
    return Cita(cita_id, clinica_id, profesional_id, servicio_id, paciente_id)


@pytest.fixture
def cita(owner: psycopg.Connection) -> Cita:
    return crear_cita(owner)
