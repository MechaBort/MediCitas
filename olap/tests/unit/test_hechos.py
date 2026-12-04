"""Etapa 6: normalización de la cita al hecho (fecha local, roles de fecha, banderas, medida y reprogramación).

Corren con Spark local (fixture spark), sin servicios.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from medicitas_olap import catalogo
from tests.unit.crudo import aplicar, cita, filas_por_cita, vacio


def tipos(df) -> list[tuple[str, str]]:
    return [(campo.name, campo.dataType.simpleString()) for campo in df.schema.fields]


def tipos_ddl(tabla: str) -> list[tuple[str, str]]:
    return [(nombre, tipo.lower()) for nombre, tipo in catalogo.columnas(tabla)]


@pytest.mark.req("E2-5")
def test_fecha_local_distinta_de_utc(spark):
    """Una cita a las 23:30 del 31 de enero en Bogotá ya es 1 de febrero en UTC, pero cuenta en enero (mes local)."""
    _, resultado = aplicar(spark, vacio(spark), [
        cita(1, clinica_id=3, inicio="2025-01-31T23:30:00.000000-05:00", creada="2025-01-31T22:00:00.000000-05:00"),
    ])
    hecho = filas_por_cita(resultado.fact)[1]
    assert hecho["atencion_inicio_utc"] == datetime(2025, 2, 1, 4, 30)
    assert hecho["atencion_inicio_local"] == datetime(2025, 1, 31, 23, 30)
    assert (hecho["fecha_atencion"], hecho["fecha_atencion_sk"], hecho["mes_atencion"]) == (date(2025, 1, 31), 20250131, "2025-01")
    assert (hecho["fecha_creacion"], hecho["fecha_creacion_sk"]) == (date(2025, 1, 31), 20250131)
    assert resultado.particiones == ["2025-01"]


@pytest.mark.req("E2-8", "CA2")
def test_reprogramacion_vincula_identidades(spark):
    """La cita reprogramada y la nueva son dos filas: la nueva apunta a la original con cita_origen_id."""
    _, resultado = aplicar(spark, vacio(spark), [
        cita(1, version=2, estado="reprogramada"),
        cita(2, inicio="2025-03-12T15:00:00.000000Z", cita_origen_id="1"),
    ])
    filas = filas_por_cita(resultado.fact)
    original, nueva = filas[1], filas[2]
    assert (original["es_reprogramada"], original["es_originada_por_reprogramacion"], original["cita_origen_id"]) == (1, 0, None)
    assert (nueva["es_reservada"], nueva["es_originada_por_reprogramacion"], nueva["cita_origen_id"]) == (1, 1, 1)
    assert nueva["clinica_id"] == original["clinica_id"]
    vinculo = resultado.fact.alias("n").join(
        resultado.fact.alias("o"), on=["clinica_id"]
    ).where("n.cita_origen_id = o.cita_id").select("n.cita_id", "o.cita_id").collect()
    assert [tuple(f) for f in vinculo] == [(2, 1)]


def test_hecho_coincide_con_ddl(spark):
    """El hecho, las dimensiones y la cuarentena salen con las columnas y tipos exactos del DDL; banderas y medida."""
    estado, resultado = aplicar(spark, vacio(spark), [
        cita(1, version=3, estado="cancelada", cancelada_en="2025-03-05T10:00:00.000000Z"),
    ])
    assert tipos(resultado.fact) == tipos_ddl("fact_cita")
    assert tipos(resultado.cuarentena) == tipos_ddl("cuarentena")
    for tabla, df in resultado.dimensiones.items():
        assert tipos(df) == tipos_ddl(tabla), tabla
    hecho = filas_por_cita(resultado.fact)[1]
    banderas = [hecho[c] for c in ("es_reservada", "es_atendida", "es_ausente", "es_cancelada", "es_reprogramada")]
    assert (hecho["estado"], hecho["estado_sk"], banderas) == ("cancelada", 4, [0, 0, 0, 1, 0])
    # Reservada el 1 de marzo a las 12:00 UTC para el 10 de marzo a las 15:00 UTC: 9 días y 3 horas.
    assert hecho["anticipacion_horas"] == pytest.approx(219.0)
    assert (hecho["version_aplicada"], hecho["lote_aplicado"]) == (3, 1)
    assert len(hecho["hash_contenido"]) == 64
    assert estado.dim_clinica.where("clinica_id = 1").first()["clinica_sk"] == hecho["clinica_sk"]
