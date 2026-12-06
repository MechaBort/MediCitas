"""Etapa 12: pruebas unitarias del generador sintético con semilla y de equivalencia A/B (E2-12, CA8).

Verifica:
  - Determinismo del generador: misma semilla -> mismo hash; otra semilla -> otro hash;
  - Cumplimiento del contrato de lotes crudos (sin PII, con duplicados, cambios de estado y reprogramaciones);
  - Equivalencia exacta de resultados entre Variante A (sin poda) y Variante B (con poda por mes_atencion),
    y presencia de PartitionFilters en el plan físico de B frente a A.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

RAIZ_OLAP = Path(__file__).parents[2]
if str(RAIZ_OLAP) not in sys.path:
    sys.path.insert(0, str(RAIZ_OLAP))

CAMPOS_PII = {"patient_id", "appointment_description", "cancel_reason", "cancelled_by", "license_number"}


def _hash_directorio(raiz: Path) -> str:
    h = hashlib.sha256()
    for archivo in sorted(raiz.rglob("*.jsonl")):
        h.update(archivo.relative_to(raiz).as_posix().encode("utf-8"))
        h.update(b"\0")
        h.update(archivo.read_bytes())
        h.update(b"\0")
    return h.hexdigest()


@pytest.mark.req("E2-12", "CA8")
def test_generador_determinista(tmp_path):
    """Misma semilla produce exactamente los mismos archivos crudos; otra semilla produce un hash distinto, sin PII."""
    from generador import generar

    dir_a = tmp_path / "run_a"
    dir_b = tmp_path / "run_b"
    dir_c = tmp_path / "run_c"

    params = dict(clinicas=3, profesionales_por_clinica=2, meses=6, citas_por_dia_profesional=2, dias_por_mes=5)
    lotes_a = generar.generar_lotes(dir_a, semilla=42, **params)
    lotes_b = generar.generar_lotes(dir_b, semilla=42, **params)
    lotes_c = generar.generar_lotes(dir_c, semilla=99, **params)

    assert len(lotes_a) == 4, "Deben generarse 1 lote inicial + 3 incrementales"
    assert [p.name for p in lotes_a] == [p.name for p in lotes_b]
    assert _hash_directorio(dir_a) == _hash_directorio(dir_b), "Misma semilla debe ser 100% determinista"
    assert _hash_directorio(dir_a) != _hash_directorio(dir_c), "Otra semilla debe producir datos distintos"

    # Verificar contrato sin PII y presencia de cambios de estado, duplicados y reprogramaciones.
    estados_vistos: set[str] = set()
    hubo_reprogramada_con_origen = False
    versiones_por_cita: dict[tuple[int, int], list[int]] = {}
    for lote in lotes_a:
        for archivo in sorted(lote.glob("*.jsonl")):
            for linea in archivo.read_text(encoding="utf-8").splitlines():
                if not linea.strip():
                    continue
                reg = json.loads(linea)
                assert not (CAMPOS_PII & set(reg.keys())), f"Se encontró PII en {archivo}: {CAMPOS_PII & set(reg.keys())}"
                if archivo.name == "citas.jsonl":
                    estados_vistos.add(reg["estado"])
                    if reg.get("cita_origen_id") is not None:
                        hubo_reprogramada_con_origen = True
                    versiones_por_cita.setdefault((reg["clinica_id"], reg["cita_id"]), []).append(reg["version"])

    assert {"reservada", "atendida", "ausente", "cancelada", "reprogramada"}.issubset(estados_vistos), estados_vistos
    assert hubo_reprogramada_con_origen, "Los lotes incrementales deben incluir citas originadas por reprogramación"
    assert any(len(vs) > len(set(vs)) for vs in versiones_por_cita.values()), (
        "Los lotes incrementales deben incluir al menos un duplicado (misma cita y versión)"
    )


@pytest.mark.req("E2-12", "CA8")
def test_variantes_equivalentes(spark, tmp_path):
    """Variante A (sin poda) y Variante B (con poda por mes_atencion) dan el mismo hash y B poda particiones en el plan."""
    from bench import experimento

    # Crear una tabla Parquet particionada por mes_atencion en un directorio temporal (6 meses).
    filas = []
    meses = ["2024-01", "2024-02", "2024-03", "2024-04", "2024-05", "2024-06"]
    estados = ["reservada", "atendida", "ausente", "cancelada", "reprogramada"]
    cid = 1
    for m_idx, mes in enumerate(meses, start=1):
        for dia in (5, 15, 25):
            for e_idx, estado in enumerate(estados):
                filas.append((
                    "PERF-01" if (cid % 2 == 1) else "PERF-02",
                    cid,
                    mes,
                    date(2024, m_idx, dia),
                    estado,
                ))
                cid += 1

    df = spark.createDataFrame(
        filas,
        "clinica_codigo STRING, cita_id BIGINT, mes_atencion STRING, fecha_atencion DATE, estado STRING",
    )
    ruta_tabla = (tmp_path / "v_citas_perf").as_posix()
    df.write.mode("overwrite").partitionBy("mes_atencion").parquet(ruta_tabla)
    spark.sql("DROP TABLE IF EXISTS test_v_citas_perf")
    spark.sql(
        f"CREATE TABLE test_v_citas_perf (clinica_codigo STRING, cita_id BIGINT, fecha_atencion DATE, estado STRING) "
        f"USING PARQUET PARTITIONED BY (mes_atencion STRING) LOCATION 'file:{ruta_tabla}'"
    )
    for mes in meses:
        spark.sql(
            f"ALTER TABLE test_v_citas_perf ADD IF NOT EXISTS PARTITION (mes_atencion='{mes}') "
            f"LOCATION 'file:{ruta_tabla}/mes_atencion={mes}'"
        )

    sql_a = experimento.construir_sql("A", tabla="test_v_citas_perf", clinica="PERF-01", desde="2024-01", hasta="2024-03")
    sql_b = experimento.construir_sql("B", tabla="test_v_citas_perf", clinica="PERF-01", desde="2024-01", hasta="2024-03")

    res_a = spark.sql(sql_a).collect()
    res_b = spark.sql(sql_b).collect()
    assert res_a, "La consulta debe devolver filas"
    assert experimento.hash_filas(res_a) == experimento.hash_filas(res_b), "A y B deben producir el mismo resultado"

    plan_a = experimento.explicar(spark, sql_a)
    plan_b = experimento.explicar(spark, sql_b)
    assert "PartitionFilters: []" in plan_a or "PartitionFilters:" not in plan_a, (
        f"Variante A no debería podar particiones:\n{plan_a}"
    )
    assert "PartitionFilters:" in plan_b and "PartitionFilters: []" not in plan_b and "mes_atencion" in plan_b, (
        f"Variante B debe podar particiones por mes_atencion:\n{plan_b}"
    )

    spark.sql("DROP TABLE IF EXISTS test_v_citas_perf")
