"""Etapa 7: SCD tipo 2 en dim_profesional (§5, R7).

Corren con Spark local, sin servicios. Cada lote de prueba trae la instantánea completa de profesionales, como la
extracción real. El profesional 100 (Ana Mora) es el que cambia; el 300 no cambia nunca.
"""

from __future__ import annotations

from datetime import datetime

import pytest
from pyspark.sql import functions as F

from medicitas_olap.transformacion import ejecutar, scd2
from medicitas_olap.transformacion.dimensiones import alinear
from tests.unit.crudo import PROFESIONALES, aplicar, lote, vacio

ANA, LUIS = PROFESIONALES
INICIO, FIN = datetime(1900, 1, 1), datetime(9999, 12, 31)


def ana(**cambios) -> list[dict]:
    """La instantánea de profesionales con Ana modificada (Luis igual)."""
    return [{**ANA, **cambios}, LUIS]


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

    cambio = datetime(2025, 3, 5, 10, 0)
    assert versiones(estado, 100) == [
        (INICIO, cambio, False, "Medicina general"),
        (cambio, FIN, True, "Medicina general, Pediatría"),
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
    assert desde == [INICIO, cambio, cambio.replace(microsecond=1)]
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
