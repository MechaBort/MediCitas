"""Etapa 7: SCD2 de punta a punta, con las marcas de tiempo reales del OLTP.

Cada corrida del pipeline: extraer del OLTP con la cuenta mc_olap_extract → validar el lote contra su manifiesto →
transformar los lotes crudos reales (ejecutar.aplicar). La publicación con compuerta es de la Etapa 8: aquí lo
publicado se encadena en memoria con ejecutar.publicado, como en las pruebas unitarias. Lo que esta prueba agrega es
que los instantes (creada_en de la cita y cambio_en del profesional) los pone PostgreSQL, no la prueba.
    docker compose --profile test run --rm olap-tests tests/integracion/test_scd2_e2e.py
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
from pyspark.sql import functions as F

from medicitas_olap.extraccion import extraer, validar_lote_crudo
from medicitas_olap.transformacion import ejecutar, scd2
from tests.conftest import EXTRACT_DSN, crear_cita
from tests.integracion.test_extraccion import cancelar

INICIO = datetime(1900, 1, 1)


def corrida(spark, control, raw: Path, previo: ejecutar.Estado, modo: str) -> ejecutar.Estado:
    """Una corrida del pipeline hasta la transformación; devuelve el estado que dejaría publicarla."""
    lote_id = extraer(spark, control, "prueba", modo, raw, EXTRACT_DSN)
    validar_lote_crudo(control, "prueba", lote_id)
    citas, dims = ejecutar.leer_crudo(spark, control, [lote_id])
    estado = ejecutar.publicado(previo, ejecutar.aplicar(spark, citas, dims, previo))
    spark.catalog.clearCache()  # publicado ya materializó cada tabla: el crudo en caché sobra
    return estado


def versiones(estado: ejecutar.Estado, profesional_id: int) -> list[datetime]:
    filas = estado.dim_profesional.where(F.col("profesional_id") == profesional_id).orderBy("vigente_desde").collect()
    return [fila["vigente_desde"] for fila in filas]


def version_de_cita(estado: ejecutar.Estado, cita) -> datetime:
    fila = (
        estado.fact.where((F.col("clinica_id") == cita.clinica_id) & (F.col("cita_id") == cita.cita_id))
        .join(estado.dim_profesional, "profesional_sk")
        .select("vigente_desde")
        .collect()
    )
    assert len(fila) == 1, f"la cita {cita.cita_id} debe apuntar a exactamente una versión"
    return fila[0]["vigente_desde"]


def cambio_en(owner, profesional_id: int) -> datetime:
    """cambio_en del profesional según la vista del contrato, en UTC sin zona (como lo devuelve Spark)."""
    valor = owner.execute(
        "SELECT cambio_en FROM olap.v_profesionales WHERE profesional_id = %s", (profesional_id,)
    ).fetchone()[0]
    return valor.astimezone(timezone.utc).replace(tzinfo=None)


@pytest.mark.req("SCD2")
def test_scd2_de_punta_a_punta(spark, control, owner, tmp_path):
    """Cita A → v1; nueva especialidad; cita B → v2; cancelar A no la mueve; repetir el cambio no crea v3."""
    raw = tmp_path / "raw"
    a = crear_cita(owner)
    profesional = a.profesional_id
    especialidad = owner.execute(
        """SELECT specialty_id FROM specialties sp
            WHERE NOT EXISTS (SELECT 1 FROM specialties_per_professionals x
                               WHERE x.professional_id = %s AND x.specialty_id = sp.specialty_id)
            ORDER BY specialty_id LIMIT 1""",
        (profesional,),
    ).fetchone()[0]
    try:
        # 1. Carga inicial: el profesional tiene una sola versión y A apunta a ella.
        estado = corrida(spark, control, raw, ejecutar.Estado.vacio(spark), "inicial")
        assert versiones(estado, profesional) == [INICIO]
        assert version_de_cita(estado, a) == INICIO

        # 2 y 3. Nueva especialidad para el profesional y, después, la cita B.
        owner.execute(
            "INSERT INTO specialties_per_professionals (professional_id, specialty_id, updated_by) VALUES (%s, %s, 1)",
            (profesional, especialidad),
        )
        cambio = cambio_en(owner, profesional)
        b = crear_cita(owner, profesional_id=profesional)
        estado = corrida(spark, control, raw, estado, "incremental")

        # 4. A → v1, B → v2, la v2 empieza en el cambio_en real y no hay solapes.
        assert versiones(estado, profesional) == [INICIO, cambio]
        assert version_de_cita(estado, a) == INICIO
        assert version_de_cita(estado, b) == cambio
        scd2.validar_vigencias(estado.dim_profesional)
        scd2.validar_asociacion(estado.fact)

        # 5. Cancelar A después del cambio: A se actualiza pero sigue en v1 (el instante es su creación).
        cancelar(owner, a.cita_id)
        estado = corrida(spark, control, raw, estado, "incremental")
        fila_a = estado.fact.where((F.col("clinica_id") == a.clinica_id) & (F.col("cita_id") == a.cita_id)).first()
        assert fila_a["estado"] == "cancelada"
        assert version_de_cita(estado, a) == INICIO

        # 6. Repetir el cambio: la misma especialidad se vuelve a guardar. cambio_en se mueve, los atributos no.
        owner.execute(
            """UPDATE specialties_per_professionals SET updated_at = now(), updated_by = 1
                WHERE professional_id = %s AND specialty_id = %s""",
            (profesional, especialidad),
        )
        assert cambio_en(owner, profesional) > cambio
        estado = corrida(spark, control, raw, estado, "incremental")
        assert versiones(estado, profesional) == [INICIO, cambio], "no aparece una v3"
    finally:
        owner.execute(
            "DELETE FROM specialties_per_professionals WHERE professional_id = %s AND specialty_id = %s",
            (profesional, especialidad),
        )
