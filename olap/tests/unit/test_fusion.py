"""Etapa 6: deduplicación y fusión por (version, hash_contenido) y reconstrucción por partición.

El warehouse es una función determinista de los lotes crudos: el orden total (version, hash) decide cada cita, sin
importar el orden en que llegan los lotes. Corren con Spark local (fixture spark), sin servicios.
"""

from __future__ import annotations

import pytest
from pyspark.sql import functions as F

from medicitas_olap.metricas import Conteos
from tests.unit.crudo import aplicar, cita, filas_por_cita, malformado, vacio

MARZO = "2025-03-10T15:00:00.000000Z"
ABRIL = "2025-04-07T15:00:00.000000Z"


def estados(df) -> dict:
    return {cita_id: (fila["estado"], fila["version_aplicada"]) for cita_id, fila in filas_por_cita(df).items()}


@pytest.mark.req("E2-5", "CA3")
def test_duplicados_exactos_colapsan(spark):
    """La misma versión con el mismo contenido, repetida en un lote o en dos, deja una sola fila."""
    from tests.unit.crudo import lote
    from medicitas_olap.transformacion import ejecutar

    citas_1, dims_1 = lote(spark, [cita(1), cita(1)], numero=1)
    citas_2, dims_2 = lote(spark, [cita(1)], numero=2)
    dims = {e: dims_1[e].unionByName(dims_2[e]) for e in dims_1}
    resultado = ejecutar.aplicar(spark, citas_1.unionByName(citas_2), dims, vacio(spark))
    assert resultado.fact.count() == 1
    assert filas_por_cita(resultado.fact)[1]["lote_aplicado"] == 1, "entre copias exactas queda la del primer lote"
    assert (resultado.conteos.aplicados, resultado.conteos.duplicados) == (1, 2)


@pytest.mark.req("E2-5", "CA5")
def test_conflicto_version_determinista(spark, instantanea_hechos):
    """Misma cita y versión con contenido distinto: gana el hash mayor en cualquier orden; el perdedor va a cuarentena."""
    base, _ = aplicar(spark, vacio(spark), [cita(1)], numero=1)
    a = cita(1, version=2, estado="atendida")
    b = cita(1, version=2, estado="ausente")

    a_luego_b, r_a = aplicar(spark, base, [a], numero=2)
    a_luego_b, r_ab = aplicar(spark, a_luego_b, [b], numero=3)
    b_luego_a, r_b = aplicar(spark, base, [b], numero=3)
    b_luego_a, r_ba = aplicar(spark, b_luego_a, [a], numero=2)
    juntos, r_juntos = aplicar(spark, base, [a, b], numero=2)

    assert instantanea_hechos(a_luego_b.fact) == instantanea_hechos(b_luego_a.fact) == instantanea_hechos(juntos.fact)
    ganador = estados(juntos.fact)[1][0]
    perdedor = ({"atendida", "ausente"} - {ganador}).pop()
    for corrida in ((r_a, r_ab), (r_b, r_ba), (r_juntos,)):
        cuarentena = [r for resultado in corrida for r in resultado.cuarentena.collect()]
        assert [(r["motivo"], r["clase"], r["cita_id"]) for r in cuarentena] == [("CONFLICTO_VERSION", "CONFLICTO", 1)]
        assert f'"estado":"{perdedor}"' in cuarentena[0]["registro_json"]
    assert r_juntos.conteos.conflictos == 1 and r_juntos.conteos.aplicados == 1


@pytest.mark.req("E2-5", "E2-8", "CA5")
def test_version_antigua_no_revierte(spark):
    """Una versión menor que la aplicada (un lote viejo reinyectado) no cambia el hecho ni reescribe particiones."""
    estado, _ = aplicar(spark, vacio(spark), [cita(1, version=2, estado="cancelada")], numero=1)
    despues, resultado = aplicar(spark, estado, [cita(1, version=1, estado="reservada")], numero=2)
    assert estados(despues.fact) == {1: ("cancelada", 2)}
    assert (resultado.conteos.obsoletos, resultado.conteos.aplicados) == (1, 0)
    assert resultado.particiones == []


def test_version_igual_es_sin_cambio_no_obsoleta(spark):
    """La misma versión con el mismo contenido que ya está aplicada cuenta como sin cambio, no como obsoleta."""
    estado, _ = aplicar(spark, vacio(spark), [cita(1)], numero=1)
    _, resultado = aplicar(spark, estado, [cita(1)], numero=2)
    assert (resultado.conteos.sin_cambio, resultado.conteos.obsoletos, resultado.conteos.aplicados) == (1, 0, 0)
    assert resultado.particiones == []


@pytest.mark.req("E2-8", "CA4")
def test_reconstruccion_conserva_citas_ajenas(spark):
    """Reconstruir una partición conserva las citas que el lote no trae y no toca las otras particiones."""
    estado, _ = aplicar(spark, vacio(spark), [cita(1), cita(2), cita(3, inicio=ABRIL)], numero=1)
    despues, resultado = aplicar(spark, estado, [cita(1, version=2, estado="atendida")], numero=2)
    assert resultado.particiones == ["2025-03"]
    assert estados(resultado.fact) == {1: ("atendida", 2), 2: ("reservada", 1)}
    assert estados(despues.fact) == {1: ("atendida", 2), 2: ("reservada", 1), 3: ("reservada", 1)}


@pytest.mark.req("E2-8")
def test_cambio_de_particion_considera_ambas(spark):
    """Si una cita cambia de mes, se reconstruyen el mes nuevo y el anterior: no queda duplicada ni perdida."""
    estado, _ = aplicar(spark, vacio(spark), [cita(1), cita(2)], numero=1)
    despues, resultado = aplicar(spark, estado, [cita(1, version=2, inicio=ABRIL)], numero=2)
    assert resultado.particiones == ["2025-03", "2025-04"]
    meses = {f["cita_id"]: f["mes_atencion"] for f in despues.fact.collect()}
    assert meses == {1: "2025-04", 2: "2025-03"}


@pytest.mark.req("E2-8", "CA3")
def test_reaplicar_mismo_lote_es_identico(spark, instantanea_hechos):
    """Aplicar dos veces el mismo lote deja el hecho idéntico: la segunda vez todo es sin cambio."""
    lote_1 = [cita(1), cita(2, inicio=ABRIL)]
    lote_2 = [cita(1, version=2, estado="atendida"), cita(3)]
    estado, _ = aplicar(spark, vacio(spark), lote_1, numero=1)
    una_vez, _ = aplicar(spark, estado, lote_2, numero=2)
    dos_veces, resultado = aplicar(spark, una_vez, lote_2, numero=2)
    assert instantanea_hechos(una_vez.fact) == instantanea_hechos(dos_veces.fact)
    assert sorted(map(tuple, una_vez.fact.collect())) == sorted(map(tuple, dos_veces.fact.collect()))
    assert resultado.conteos == Conteos(leidos=2, sin_cambio=2)


@pytest.mark.req("E2-4")
def test_inicial_vs_inicial_mas_incremental(spark, instantanea_hechos):
    """Una carga inicial hasta T2 da el mismo hecho que una inicial hasta T1 más el incremental (T1, T2]."""
    inicial_t1 = [cita(1), cita(2, inicio=ABRIL)]
    incremental = [cita(1, version=2, estado="cancelada", cancelada_en="2025-03-05T10:00:00.000000Z"), cita(3)]
    inicial_t2 = [incremental[0], inicial_t1[1], incremental[1]]

    por_partes, _ = aplicar(spark, vacio(spark), inicial_t1, numero=1)
    por_partes, _ = aplicar(spark, por_partes, incremental, numero=2)
    de_una_vez, _ = aplicar(spark, vacio(spark), inicial_t2, numero=7)
    assert instantanea_hechos(por_partes.fact) == instantanea_hechos(de_una_vez.fact)


@pytest.mark.req("E2-6")
def test_invariante_de_conteos_por_corrida(spark):
    """Cada registro leído termina en un solo destino y los conteos de la corrida suman lo leído."""
    estado, _ = aplicar(spark, vacio(spark), [cita(1, version=2, estado="atendida"), cita(2)], numero=1)
    _, resultado = aplicar(spark, estado, [
        cita(3), cita(3),                                            # nueva + copia exacta
        cita(1, version=1),                                          # versión vieja
        cita(2),                                                     # igual a la aplicada
        malformado(),                                                # inválido
        cita(4, estado="atendida"), cita(4, estado="ausente"),       # misma versión, contenido distinto
    ], numero=2)
    esperado = Conteos(leidos=7, aplicados=2, sin_cambio=1, duplicados=1, obsoletos=1, conflictos=1, cuarentena=1)
    assert resultado.conteos == esperado
    esperado.verificar()
    motivos = sorted(r["motivo"] for r in resultado.cuarentena.where(F.col("entidad") == "citas").collect())
    assert motivos == ["CONFLICTO_VERSION", "REGISTRO_MALFORMADO"]
