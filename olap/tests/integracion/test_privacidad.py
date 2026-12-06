"""Etapa 13 (E2-10): ausencia de PII en esquemas, archivos crudos, warehouse Parquet y logs de Airflow.

Verifica que:
  - ni el contrato crudo (`esquemas.ENTIDADES`), ni el catálogo Hive (`wh.*`), ni `bi.v_citas` exponen columnas
    prohibidas (notas clínicas, identificaciones o contactos de pacientes, motivos de cancelación o licencias);
  - una muestra real de identificaciones, contactos (correos y teléfonos) y notas clínicas de pacientes del OLTP no
    aparece en los lotes crudos, ni en los valores de texto de los Parquet del warehouse, ni en los logs de Airflow.
"""

from __future__ import annotations

import gzip
from pathlib import Path

import pyarrow.parquet as pq
import pyarrow.types as pat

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

    # Solo la consulta va en el try: un assert dentro de "except Exception" se tragaría la falla.
    try:
        filas = thrift.consultar("DESCRIBE bi.v_citas")
    except Exception as error:
        pytest.skip(f"Thrift no responde, no se pudo revisar bi.v_citas (los DDL sí se revisaron): {error}")
    cols_bi = {fila[0] for fila in filas if fila[0] and not fila[0].startswith("#")}
    prohibidas = COLUMNAS_PROHIBIDAS & cols_bi
    assert not prohibidas, f"Columna prohibida en bi.v_citas: {prohibidas}"


def _muestras_pii(owner) -> list[str]:
    """Valores reales de pacientes que nunca deben salir del OLTP: identificaciones, contactos y notas clínicas.

    No se usan nombres sueltos: un nombre de pila de paciente puede coincidir con el de un profesional, que sí se
    publica, y la prueba fallaría sin que hubiera fuga."""
    consultas = (
        "SELECT identification FROM clinical.patients WHERE length(identification) >= 6 ORDER BY patient_id LIMIT 25",
        "SELECT contact_value FROM clinical.patient_contacts WHERE length(contact_value) >= 6 ORDER BY contact_id LIMIT 25",
        "SELECT note_text FROM clinical.clinical_notes WHERE length(note_text) >= 20 ORDER BY clinical_note_id LIMIT 10",
    )
    return [fila[0] for sql in consultas for fila in owner.execute(sql).fetchall()]


def _textos_parquet(raiz: Path) -> tuple[int, str]:
    """Todos los valores de texto de los Parquet bajo raiz, unidos en un solo texto (los Parquet van comprimidos: buscar
    bytes en el archivo no serviría). Devuelve (archivos leídos, texto)."""
    archivos, valores = 0, set()
    for archivo in sorted(raiz.rglob("*.parquet")):
        tabla = pq.read_table(archivo)
        for nombre in tabla.column_names:
            if pat.is_string(tabla.schema.field(nombre).type) or pat.is_large_string(tabla.schema.field(nombre).type):
                valores.update(v for v in tabla.column(nombre).to_pylist() if v)
        archivos += 1
    return archivos, "\n".join(sorted(valores))


@pytest.mark.req("E2-10")
def test_sin_datos_de_pacientes_en_crudo_warehouse_ni_logs(owner):
    """Identificaciones, contactos y notas clínicas reales de pacientes del OLTP no aparecen en los lotes crudos, ni en
    los Parquet del warehouse ni en los logs de Airflow."""
    muestras = _muestras_pii(owner)
    assert muestras, "No se encontraron pacientes en clinical.patients para verificar privacidad"

    entorno = config.ENTORNOS["principal"]
    crudos = sorted(Path(entorno.raw).rglob("*.json.gz"))
    if not crudos:
        pytest.skip("No hay lotes crudos: correr la carga (control.sh o carga-inicial.sh) antes de esta prueba")

    # 1. Lotes crudos (.json.gz)
    for gz in crudos:
        contenido = gzip.decompress(gz.read_bytes()).decode("utf-8")
        for muestra in muestras:
            assert muestra not in contenido, f"Dato de paciente encontrado en el crudo: {gz}"

    # 2. Warehouse: los valores de texto de todas las tablas de wh (hechos, dimensiones, cuarentena y meta)
    archivos, texto = _textos_parquet(Path(entorno.dir_base))
    assert archivos, f"Hay lotes crudos pero ningún Parquet en {entorno.dir_base}"
    for muestra in muestras:
        assert muestra not in texto, f"Dato de paciente encontrado en el warehouse ({entorno.dir_base})"

    # 3. Logs de Airflow (el volumen airflow-logs está montado en olap-tests)
    logs = sorted(Path("/opt/airflow/logs").rglob("*.log"))
    assert logs, "No hay logs de Airflow en /opt/airflow/logs (¿se montó el volumen airflow-logs?)"
    for log in logs:
        datos = log.read_text(encoding="utf-8", errors="replace")
        for muestra in muestras:
            assert muestra not in datos, f"Dato de paciente encontrado en el log: {log}"
