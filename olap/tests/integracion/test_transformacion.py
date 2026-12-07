"""Etapa 6: transformación de punta a punta, desde lotes reales (extraídos del OLTP o inyectados) hasta staging.

Cada prueba usa una base de control temporal y carpetas temporales. La sesión Spark de prueba tiene el catálogo en
memoria, así que el warehouse previo está vacío: es el caso de la carga inicial.
    docker compose --profile test run --rm olap-tests tests/integracion/test_transformacion.py
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pyspark.sql import functions as F

from medicitas_olap import manifiesto
from medicitas_olap.config import Entorno, nombre_publicacion
from medicitas_olap.extraccion import extraer, nombre_lote, validar_lote_crudo
from medicitas_olap.fallas import FallaInyectada
from medicitas_olap.inyeccion import inyectar_lote
from medicitas_olap.transformacion.ejecutar import transformar
from tests.conftest import EXTRACT_DSN
from tests.unit.crudo import cita

TABLAS = {"fact_cita", "cuarentena", "dim_clinica", "dim_servicio", "dim_profesional", "dim_fecha", "dim_estado"}


@pytest.fixture
def entorno(tmp_path: Path) -> Entorno:
    return Entorno("prueba", "wh_prueba", str(tmp_path / "datos"))


def carga_inicial(spark, control, entorno: Entorno) -> int:
    lote_id = extraer(spark, control, "prueba", "inicial", Path(entorno.raw), EXTRACT_DSN)
    validar_lote_crudo(control, "prueba", lote_id)
    return lote_id


def metrica(control, tarea: str) -> dict:
    with control.conectar() as conexion:
        fila = conexion.execute(
            "SELECT leidos, aplicados, cuarentena, estado FROM metrica_tarea WHERE tarea = %s ORDER BY fin DESC LIMIT 1",
            (tarea,),
        ).fetchone()
    return dict(zip(("leidos", "aplicados", "cuarentena", "estado"), fila))


@pytest.mark.req("E2-4")
def test_carga_inicial_prepara_staging(spark, control, entorno):
    """La carga inicial deja en staging una fila por cita del lote, registra cada partición y cuadra los conteos."""
    lote_id = carga_inicial(spark, control, entorno)
    citas = control.lote(lote_id)["filas"]["citas"]

    pub = transformar(spark, control, "prueba", entorno)

    publicacion = control.publicacion(pub)
    assert (publicacion["estado"], publicacion["lotes"]) == ("PREPARANDO", [lote_id])
    staging = Path(entorno.staging) / nombre_publicacion(pub)
    hecho = spark.read.parquet(f"file:{staging}/fact_cita")
    assert hecho.count() == hecho.select("clinica_id", "cita_id").distinct().count() == citas
    particiones = control.particiones(pub)
    assert {p["tabla"] for p in particiones} == TABLAS
    assert all(p["estado"] == "PENDIENTE" for p in particiones)
    assert all(Path(entorno.ruta_staging(pub, p["tabla"], p["particion"])).is_dir() for p in particiones)
    assert all(p["ubicacion_nueva"] == entorno.ruta_publicada(pub, p["tabla"], p["particion"]) for p in particiones)
    assert sum(p["filas"] for p in particiones if p["tabla"] == "fact_cita") == citas
    assert [p["particion"] for p in particiones if p["tabla"] == "cuarentena"] == [f"lote={lote_id}"]
    assert metrica(control, "transformar") == {"leidos": citas, "aplicados": citas, "cuarentena": 0, "estado": "EXITOSA"}
    assert control.lotes_pendientes() == [lote_id], "el lote sigue pendiente hasta que se publique"


@pytest.mark.req("CA4")
def test_falla_en_transformacion_sin_efectos(spark, control, entorno, monkeypatch):
    """Si la transformación falla a mitad de staging, no queda nada escrito, el lote sigue pendiente y se reintenta."""
    lote_id = carga_inicial(spark, control, entorno)
    monkeypatch.setenv("MEDICITAS_FALLA", "transformacion.staging_parcial")
    with pytest.raises(FallaInyectada):
        transformar(spark, control, "prueba", entorno)
    assert not list(Path(entorno.staging).glob("p*")), "el staging parcial se descartó"
    assert control.publicacion_en_curso() is None
    assert control.lotes_pendientes() == [lote_id]
    assert metrica(control, "transformar")["estado"] == "FALLIDA"

    monkeypatch.delenv("MEDICITAS_FALLA")
    pub = transformar(spark, control, "prueba", entorno)
    assert control.publicacion(pub)["estado"] == "PREPARANDO"


@pytest.mark.req("E2-5")
def test_lote_inyectado_con_malformado_va_a_cuarentena(spark, control, entorno, tmp_path):
    """Un lote inyectado queda LISTO sin mover el checkpoint, y su línea mal formada termina en cuarentena."""
    origen = tmp_path / "inyectar"
    origen.mkdir()
    linea_mala = '{"cita_id": 7, "estado": '
    (origen / "citas.jsonl").write_text(json.dumps(cita(1)) + "\n" + linea_mala + "\n", encoding="utf-8")
    checkpoint = control.checkpoint()

    lote_id = inyectar_lote(origen, control, "prueba", Path(entorno.raw))

    datos = control.lote(lote_id)
    assert (datos["estado"], datos["modo"], datos["filas"]["citas"]) == ("LISTO", "inyeccion", 2)
    assert control.checkpoint() == checkpoint, "un lote inyectado no es una ventana del OLTP"
    assert manifiesto.validar(Path(entorno.raw) / nombre_lote(lote_id)).valido

    pub = transformar(spark, control, "prueba", entorno)
    staging = Path(entorno.staging) / nombre_publicacion(pub)
    rechazos = spark.read.parquet(f"file:{staging}/cuarentena").where(F.col("lote") == lote_id).collect()
    assert [(r["motivo"], r["clase"], r["registro_json"]) for r in rechazos] == [
        ("REGISTRO_MALFORMADO", "INVALIDO", linea_mala)
    ]
    assert spark.read.parquet(f"file:{staging}/fact_cita").count() == 1
    assert metrica(control, "transformar")["cuarentena"] == 1
