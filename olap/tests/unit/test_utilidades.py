"""Utilidades transversales sin servicios externos: inyección de fallas, conteos y sesión Spark."""

from __future__ import annotations

import pytest

from medicitas_olap.fallas import FallaInyectada, punto_de_falla
from medicitas_olap.metricas import Conteos, ConteosInconsistentes


@pytest.mark.req("CA4")
def test_fallas_requieren_permiso_explicito(monkeypatch):
    """MEDICITAS_FALLA sola no hace nada: también hace falta MEDICITAS_PERMITIR_FALLAS=1."""
    monkeypatch.delenv("MEDICITAS_PERMITIR_FALLAS", raising=False)
    monkeypatch.setenv("MEDICITAS_FALLA", "extraccion.antes_manifiesto")
    punto_de_falla("extraccion.antes_manifiesto")
    monkeypatch.setenv("MEDICITAS_PERMITIR_FALLAS", "1")
    with pytest.raises(FallaInyectada):
        punto_de_falla("extraccion.antes_manifiesto")
    punto_de_falla("otro.punto")  # solo falla el punto pedido


@pytest.mark.req("E2-5", "E2-6")
def test_invariante_de_conteos():
    Conteos(leidos=10, aplicados=5, sin_cambio=1, duplicados=1, obsoletos=1, conflictos=1, cuarentena=1).verificar()
    Conteos(leidos=3, aplicados=3, inferidos=2).verificar()  # los inferidos se aplican: no son otro destino
    with pytest.raises(ConteosInconsistentes):
        Conteos(leidos=10, aplicados=5, cuarentena=1).verificar()


@pytest.mark.req("E2-5")
def test_sesion_spark_en_utc(spark):
    """La zona horaria de las sesiones sale de olap/conf/spark/spark-defaults.conf: UTC, nunca la del contenedor."""
    assert spark.conf.get("spark.sql.session.timeZone") == "UTC"
    fila = spark.sql("SELECT CAST(TIMESTAMP '2025-01-31 23:30:00-05:00' AS STRING) AS t").first()
    assert fila.t == "2025-02-01 04:30:00"
