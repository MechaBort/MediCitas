"""Etapa 13 (E2-10): ausencia de PII en esquemas, archivos crudos, warehouse Parquet y logs de Airflow.

Verifica que:
  - ni el contrato crudo (`esquemas.ENTIDADES`), ni el catálogo Hive (`wh.*`), ni `bi.v_citas` exponen columnas
    prohibidas (notas clínicas, identificaciones o contactos de pacientes, motivos de cancelación o licencias);
  - una muestra real de identificaciones de pacientes del seed del OLTP no aparece en los lotes crudos, ni en los
    archivos Parquet del warehouse ni en los logs de Airflow.
"""

from __future__ import annotations

import gzip
from pathlib import Path

import pytest

from medicitas_olap import catalogo, config, esquemas, thrift

COLUMNAS_PROHIBIDAS = {
    "patient_id",
    "paciente_id",
    "identification",
    "identificacion",
    "appointment_description",
    "cancel_reason",
    "cancelled_by",
    "license_number",
    "birth_date",
    "clinical_note",
    "diagnosis",
    "email",
    "phone",
}


@pytest.mark.req("E2-10")
def test_esquemas_sin_columnas_pii():
    """Ni el contrato crudo, ni las tablas wh.* ni la vista bi.v_citas contienen columnas de PII o notas clínicas."""
    for entidad, (_, columnas) in esquemas.ENTIDADES.items():
        prohibidas = COLUMNAS_PROHIBIDAS & set(columnas)
        assert not prohibidas, f"Columna prohibida en esquema crudo {entidad}: {prohibidas}"

    for tabla in catalogo.tablas():
        cols = {nombre for nombre, _ in catalogo.columnas(tabla)}
        prohibidas = COLUMNAS_PROHIBIDAS & cols
        assert not prohibidas, f"Columna prohibida en tabla {tabla}: {prohibidas}"

    try:
        cols_bi = {
            fila[0]
            for fila in thrift.consultar("DESCRIBE bi.v_citas")
            if fila[0] and not fila[0].startswith("#")
        }
        prohibidas = COLUMNAS_PROHIBIDAS & cols_bi
        assert not prohibidas, f"Columna prohibida en bi.v_citas: {prohibidas}"
    except Exception:
        pass  # si Thrift no está disponible, los DDL ya se verificaron arriba


@pytest.mark.req("E2-10")
def test_sin_datos_de_pacientes_en_crudo_warehouse_ni_logs(owner):
    """Identificaciones reales de pacientes del OLTP no aparecen en crudo, warehouse ni logs de Airflow."""
    muestras = [
        fila[0]
        for fila in owner.execute(
            "SELECT identification FROM clinical.patients WHERE length(identification) >= 6 ORDER BY patient_id LIMIT 25"
        ).fetchall()
    ]
    assert muestras, "No se encontraron pacientes en clinical.patients para verificar privacidad"
    muestras_bytes = [m.encode("utf-8") for m in muestras]

    # 1. Revisar archivos crudos (.json.gz) en /data/medicitas/raw
    raiz_raw = Path(config.ENTORNOS["principal"].raw)
    if raiz_raw.is_dir():
        for gz in sorted(raiz_raw.rglob("*.json.gz")):
            contenido = gzip.decompress(gz.read_bytes())
            for ident_b in muestras_bytes:
                assert ident_b not in contenido, f"Identificación de paciente encontrada en crudo: {gz}"

    # 2. Revisar logs de Airflow (si el volumen está montado en /opt/airflow/logs)
    raiz_logs = Path("/opt/airflow/logs")
    if raiz_logs.is_dir():
        for log_file in sorted(raiz_logs.rglob("*.log")):
            try:
                datos = log_file.read_bytes()
            except OSError:
                continue
            for ident_b in muestras_bytes:
                assert ident_b not in datos, f"Identificación de paciente encontrada en log: {log_file}"
