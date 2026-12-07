"""Etapa 7: SCD tipo 2 en dim_profesional (§5, R7).

Corren con Spark local, sin servicios. Cada lote de prueba trae la instantánea completa de profesionales, como la
extracción real. El profesional 100 (Ana Mora) es el que cambia; el 300 no cambia nunca.
  - Paso 1: las versiones de la dimensión.
  - Paso 2: a qué versión apunta cada cita (la vigente cuando se creó) y la reasociación de las ya publicadas.
"""

from __future__ import annotations

from datetime import datetime

import pytest
from pyspark.sql import functions as F

from medicitas_olap.transformacion import ejecutar, scd2
from medicitas_olap.transformacion.dimensiones import alinear
from tests.unit.crudo import PROFESIONALES, aplicar, cita, lote, vacio

ANA, LUIS = PROFESIONALES
INICIO, FIN = datetime(1900, 1, 1), datetime(9999, 12, 31)


def ana(**cambios) -> list[dict]:
    """La instantánea de profesionales con Ana modificada (Luis igual)."""
    return [{**ANA, **cambios}, LUIS]


CAMBIO = datetime(2025, 3, 5, 10, 0)  # cambio_en de CON_PEDIATRIA
CON_PEDIATRIA = ana(especialidades="Medicina general, Pediatría", cambio_en="2025-03-05T10:00:00.000000Z")
INACTIVA = ana(especialidades="Medicina general, Pediatría", activo="false", cambio_en="2025-06-01T08:00:00.000000Z")


def versiones(estado, profesional_id: int) -> list[tuple]:
    """(vigente_desde, vigente_hasta, es_actual, especialidades) de cada versión, en orden."""
    filas = estado.dim_profesional.where(F.col("profesional_id") == profesional_id).orderBy("vigente_desde").collect()
    return [(f["vigente_desde"], f["vigente_hasta"], f["es_actual"], f["especialidades"]) for f in filas]


def foto(estado) -> list[tuple]:
    """Toda la dimensión, ordenada: para comparar dos estados fila por fila."""
    columnas = ["profesional_id", "profesional_sk", "vigente_desde", "vigente_hasta", "es_actual", "atributos_hash"]
    return [tuple(f) for f in estado.dim_profesional.select(*columnas).orderBy(*columnas).collect()]


def en_orden(spark, *instantaneas: list[dict]):
    """Aplica una corrida por instantánea (lotes 1, 2, …), cada una sobre lo publicado por la anterior."""
    estado = vacio(spark)
    for numero, profesionales in enumerate(instantaneas, start=1):
        estado, _ = aplicar(spark, estado, [], numero=numero, profesionales=profesionales)
    return estado


@pytest.mark.req("SCD2")
def test_cambio_crea_version_sin_solape(spark):
    """Un cambio de especialidades cierra la versión actual y abre otra desde cambio_en, sin solape ni hueco."""
    estado = en_orden(spark, PROFESIONALES, CON_PEDIATRIA)

    assert versiones(estado, 100) == [
        (INICIO, CAMBIO, False, "Medicina general"),
        (CAMBIO, FIN, True, "Medicina general, Pediatría"),
    ]
    assert versiones(estado, 300) == [(INICIO, FIN, True, "Odontología")], "Luis no cambió"
    scd2.validar_vigencias(estado.dim_profesional)

    # Cada versión tiene la SK determinista de (profesional_id, vigente_desde).
    sk = estado.dim_profesional.select(
        "profesional_sk", F.xxhash64(F.concat_ws("|", F.col("profesional_id").cast("string"),
                                                 F.col("vigente_desde").cast("string"))).alias("esperada")
    ).collect()
    assert all(f["profesional_sk"] == f["esperada"] for f in sk)

    # Otro cambio con el MISMO cambio_en (por ejemplo, dos lotes en el mismo instante): empieza 1 µs después.
    mismo_instante = ana(especialidades="Pediatría", cambio_en="2025-03-05T10:00:00.000000Z")
    estado, _ = aplicar(spark, estado, [], numero=3, profesionales=mismo_instante)
    desde = [v[0] for v in versiones(estado, 100)]
    assert desde == [INICIO, CAMBIO, CAMBIO.replace(microsecond=1)]
    scd2.validar_vigencias(estado.dim_profesional)


@pytest.mark.req("SCD2")
def test_repetir_cambio_no_crea_version(spark):
    """Volver a recibir los mismos atributos (el mismo lote otra vez, o uno nuevo sin cambios) no crea versiones."""
    una_vez = en_orden(spark, PROFESIONALES, CON_PEDIATRIA)
    repetido = en_orden(spark, PROFESIONALES, CON_PEDIATRIA, CON_PEDIATRIA)
    assert foto(repetido) == foto(una_vez)
    assert len(versiones(repetido, 100)) == 2


@pytest.mark.req("SCD2")
def test_cambio_ajeno_no_crea_version(spark):
    """Si cambia otro dato del usuario, cambio_en se mueve pero los atributos tipo 2 no: no hay versión nueva."""
    ajeno = ana(cambio_en="2025-04-20T09:30:00.000000Z")
    estado = en_orden(spark, PROFESIONALES, ajeno)
    assert versiones(estado, 100) == [(INICIO, FIN, True, "Medicina general")]


@pytest.mark.req("SCD2")
def test_reconstruccion_desde_todo_el_crudo_igual_a_vigente(spark):
    """Aplicar los lotes de uno en uno o todos en una sola corrida deja las mismas versiones, SK y vigencias."""
    incremental = en_orden(spark, PROFESIONALES, CON_PEDIATRIA, CON_PEDIATRIA, INACTIVA)

    lotes = [lote(spark, [], numero, profesionales=p)
             for numero, p in enumerate([PROFESIONALES, CON_PEDIATRIA, CON_PEDIATRIA, INACTIVA], start=1)]
    citas = lotes[0][0]
    dims = {entidad: lotes[0][1][entidad] for entidad in lotes[0][1]}
    for citas_lote, dims_lote in lotes[1:]:
        citas = citas.unionByName(citas_lote)
        dims = {entidad: dims[entidad].unionByName(dims_lote[entidad]) for entidad in dims}
    de_una_vez = ejecutar.publicado(vacio(spark), ejecutar.aplicar(spark, citas, dims, vacio(spark)))

    assert foto(de_una_vez) == foto(incremental)
    assert [v[2:] for v in versiones(incremental, 100)] == [
        (False, "Medicina general"),
        (False, "Medicina general, Pediatría"),
        (True, "Medicina general, Pediatría"),  # la tercera versión: activo pasó a false
    ]


@pytest.mark.req("SCD2")
def test_vigencias_rotas_se_detectan(spark):
    """validar_vigencias rechaza solapes, huecos y profesionales sin exactamente una versión actual."""
    sano = en_orden(spark, PROFESIONALES, CON_PEDIATRIA).dim_profesional
    scd2.validar_vigencias(sano)

    def con(**cambios):
        """La dimensión sana con la primera versión de Ana modificada."""
        primera = (F.col("profesional_id") == 100) & (F.col("vigente_desde") == F.lit(INICIO))
        return alinear(sano.select(*[
            F.when(primera, F.lit(valor)).otherwise(F.col(columna)).alias(columna) if columna in cambios
            else F.col(columna) for columna, valor in [(c, cambios.get(c)) for c in sano.columns]
        ]), "dim_profesional")

    with pytest.raises(scd2.VigenciaInvalida, match="solape o hueco"):
        scd2.validar_vigencias(con(vigente_hasta=datetime(2025, 4, 1)))   # termina después de que empieza la v2
    with pytest.raises(scd2.VigenciaInvalida, match="solape o hueco"):
        scd2.validar_vigencias(con(vigente_hasta=datetime(2025, 2, 1)))   # termina antes: hueco
    with pytest.raises(scd2.VigenciaInvalida):
        scd2.validar_vigencias(con(es_actual=True))                        # dos versiones actuales


# --- Paso 2: asociación de cada cita con la versión vigente al crearla ------------------------------------------

ANTES = "2025-03-01T12:00:00.000000Z"    # antes del cambio de Ana (CAMBIO)
DESPUES = "2025-03-06T12:00:00.000000Z"  # después


def version_de_cita(estado, cita_id: int) -> datetime:
    """vigente_desde de la versión del profesional a la que apunta la cita publicada."""
    fila = (
        estado.fact.where(F.col("cita_id") == cita_id)
        .join(estado.dim_profesional, "profesional_sk")
        .select("vigente_desde")
        .collect()
    )
    assert len(fila) == 1, f"la cita {cita_id} debe apuntar a exactamente una versión"
    return fila[0]["vigente_desde"]


@pytest.mark.req("SCD2")
def test_hecho_anterior_y_posterior_al_cambio(spark):
    """La cita creada antes del cambio queda en la versión 1 y la creada después, en la versión 2."""
    estado, _ = aplicar(spark, vacio(spark), [cita(1, creada=ANTES)], numero=1)
    estado, _ = aplicar(spark, estado, [cita(2, creada=DESPUES)], numero=2, profesionales=CON_PEDIATRIA)

    assert version_de_cita(estado, 1) == INICIO
    assert version_de_cita(estado, 2) == CAMBIO
    scd2.validar_asociacion(estado.fact)


@pytest.mark.req("SCD2", "E2-8")
def test_actualizar_estado_no_mueve_asociacion(spark):
    """Cancelar después del cambio la cita creada antes no la mueve de versión: el instante es la creación."""
    estado, _ = aplicar(spark, vacio(spark), [cita(1, creada=ANTES)], numero=1)
    estado, _ = aplicar(spark, estado, [], numero=2, profesionales=CON_PEDIATRIA)
    cancelada = cita(1, version=2, estado="cancelada", creada=ANTES, cancelada_en="2025-03-08T09:00:00.000000Z",
                     actualizada_en="2025-03-08T09:00:00.000000Z")
    estado, resultado = aplicar(spark, estado, [cancelada], numero=3, profesionales=CON_PEDIATRIA)

    assert resultado.conteos.aplicados == 1
    assert estado.fact.where("cita_id = 1").first()["estado"] == "cancelada"
    assert version_de_cita(estado, 1) == INICIO


@pytest.mark.req("SCD2")
def test_reasociacion_tardia(spark):
    """Una cita publicada creada después de un cambio que se observa en un lote posterior pasa a la versión nueva.

    Solo se reconstruye el mes de esa cita: la de Luis, en otro mes, no se toca.
    """
    de_luis = cita(3, clinica_id=3, creada=DESPUES, inicio="2025-05-12T15:00:00.000000Z")
    estado, _ = aplicar(spark, vacio(spark), [cita(2, creada=DESPUES), de_luis], numero=1)
    assert version_de_cita(estado, 2) == INICIO, "en el lote 1 Ana tiene una sola versión"

    estado, resultado = aplicar(spark, estado, [], numero=2, profesionales=CON_PEDIATRIA)

    assert resultado.particiones == ["2025-03"], "solo el mes de la cita de Ana"
    assert version_de_cita(estado, 2) == CAMBIO
    assert version_de_cita(estado, 3) == INICIO
    assert resultado.conteos.leidos == 0, "ninguna cita llegó en el lote: solo se reasoció"
