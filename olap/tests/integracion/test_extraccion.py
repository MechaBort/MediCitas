"""Extracción por lotes (Etapa 4) contra el OLTP real, con la cuenta mc_olap_extract.

Cada prueba usa una base de control temporal (checkpoint en 0) y una zona raw temporal: la carga inicial de la
prueba lee todas las citas del OLTP de desarrollo (unas 4 000), lo que tarda pocos segundos.
    docker compose --profile test run --rm olap-tests tests/integracion/test_extraccion.py
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from medicitas_olap import manifiesto
from medicitas_olap.bloqueo import EjecucionSolapada, exclusion_etl
from medicitas_olap.esquemas import ENTIDADES
from medicitas_olap.extraccion import LoteRechazado, extraer, nombre_lote, validar_lote_crudo
from medicitas_olap.fallas import FallaInyectada
from tests.conftest import EXTRACT_DSN, crear_cita


@pytest.fixture
def raw(tmp_path: Path) -> Path:
    return tmp_path / "raw"


def extraer_lote(spark, control, raw, modo, **kwargs) -> int:
    return extraer(spark, control, "prueba", modo, raw, EXTRACT_DSN, **kwargs)


def citas_del_lote(raw: Path, lote_id: int) -> dict[int, dict]:
    citas = {}
    for archivo in manifiesto.archivos_de_datos(raw / nombre_lote(lote_id) / "citas"):
        with gzip.open(archivo, "rt", encoding="utf-8") as entrada:
            for linea in entrada:
                registro = json.loads(linea)
                citas[registro["cita_id"]] = registro
    return citas


def cancelar(owner, cita_id: int) -> None:
    admin = owner.execute(
        "SELECT user_id FROM users u JOIN appointments a USING (clinic_id) WHERE a.appointment_id = %s AND u.role_id = 2 LIMIT 1",
        (cita_id,),
    ).fetchone()[0]
    owner.execute(
        """UPDATE appointments SET appointment_status_id = 4, cancel_reason = 'prueba extracción', cancelled_by = %s,
                  cancelled_at = now(), updated_by = 1 WHERE appointment_id = %s""",
        (admin, cita_id),
    )


@pytest.mark.req("E2-4", "E2-2")
def test_carga_inicial_lee_todo_hasta_el_corte(spark, control, raw, owner):
    lote_id = extraer_lote(spark, control, raw, "inicial")
    datos = control.lote(lote_id)
    hasta = datos["hasta_seq"]
    esperadas = owner.execute("SELECT count(*) FROM appointments WHERE change_seq <= %s", (hasta,)).fetchone()[0]
    assert datos["filas"]["citas"] == esperadas == len(citas_del_lote(raw, lote_id))
    assert datos["filas"]["clinicas"] == owner.execute("SELECT count(*) FROM clinics").fetchone()[0]
    assert control.checkpoint() == 0, "el checkpoint no avanza hasta validar el lote"
    validar_lote_crudo(control, "prueba", lote_id)
    assert control.checkpoint() == hasta
    assert control.lote(lote_id)["estado"] == "LISTO"


@pytest.mark.req("E2-2", "CA2")
def test_incremental_trae_altas_y_cambios(spark, control, raw, owner):
    existente = crear_cita(owner)
    validar_lote_crudo(control, "prueba", extraer_lote(spark, control, raw, "inicial"))
    nueva = crear_cita(owner)
    cancelar(owner, existente.cita_id)
    lote_id = extraer_lote(spark, control, raw, "incremental")
    citas = citas_del_lote(raw, lote_id)
    assert set(citas) == {nueva.cita_id, existente.cita_id}
    assert (citas[existente.cita_id]["estado"], citas[existente.cita_id]["version"]) == ("cancelada", 2)
    assert (citas[nueva.cita_id]["estado"], citas[nueva.cita_id]["version"]) == ("reservada", 1)


@pytest.mark.req("E2-2", "CA4")
def test_cambio_tras_corte_llega_en_siguiente_lote(spark, control, raw, owner):
    """Una cita que cambia entre el corte y la lectura de Spark no entra en este lote: entra completa en el siguiente."""
    cita = crear_cita(owner)
    primero = extraer_lote(spark, control, raw, "inicial", al_cortar=lambda: cancelar(owner, cita.cita_id))
    assert cita.cita_id not in citas_del_lote(raw, primero)
    validar_lote_crudo(control, "prueba", primero)
    segundo = extraer_lote(spark, control, raw, "incremental")
    registro = citas_del_lote(raw, segundo)[cita.cita_id]
    assert (registro["estado"], registro["version"]) == ("cancelada", 2)


@pytest.mark.req("E2-3", "CA4")
def test_falla_antes_de_manifiesto_no_avanza(spark, control, raw, owner, monkeypatch):
    monkeypatch.setenv("MEDICITAS_FALLA", "extraccion.antes_manifiesto")
    with pytest.raises(FallaInyectada):
        extraer_lote(spark, control, raw, "inicial")
    [interrumpido] = control.lotes_en_extraccion()
    assert (raw / nombre_lote(interrumpido)).is_dir(), "los archivos quedaron escritos"
    assert not manifiesto.validar(raw / nombre_lote(interrumpido)).valido, "pero sin manifiesto no es un lote"
    with pytest.raises(LoteRechazado):
        validar_lote_crudo(control, "prueba", interrumpido)
    assert control.checkpoint() == 0

    monkeypatch.delenv("MEDICITAS_FALLA")
    lote_id = extraer_lote(spark, control, raw, "inicial")  # el reintento descarta el intento anterior
    assert control.lote(interrumpido)["estado"] == "DESCARTADO"
    validar_lote_crudo(control, "prueba", lote_id)
    hasta = control.lote(lote_id)["hasta_seq"]
    assert control.checkpoint() == hasta
    assert len(citas_del_lote(raw, lote_id)) == owner.execute(
        "SELECT count(*) FROM appointments WHERE change_seq <= %s", (hasta,)
    ).fetchone()[0]


@pytest.mark.req("E2-3", "CA4")
def test_falla_durante_escritura_ignora_temporal(spark, control, raw, monkeypatch):
    monkeypatch.setenv("MEDICITAS_FALLA", "extraccion.durante_escritura")
    with pytest.raises(FallaInyectada):
        extraer_lote(spark, control, raw, "inicial")
    [interrumpido] = control.lotes_en_extraccion()
    assert not (raw / nombre_lote(interrumpido)).exists(), "lo escrito quedó solo en la zona temporal"
    temporales_previos = set((raw / "_tmp").iterdir())
    assert temporales_previos

    monkeypatch.delenv("MEDICITAS_FALLA")
    lote_id = extraer_lote(spark, control, raw, "inicial")
    assert not temporales_previos & set((raw / "_tmp").iterdir()), "el reintento borra los temporales viejos"
    validar_lote_crudo(control, "prueba", lote_id)
    assert control.checkpoint() == control.lote(lote_id)["hasta_seq"]


@pytest.mark.req("E2-3", "CA4")
def test_lote_alterado_se_descarta_y_no_avanza(spark, control, raw):
    lote_id = extraer_lote(spark, control, raw, "inicial")
    archivo = manifiesto.archivos_de_datos(raw / nombre_lote(lote_id) / "citas")[0]
    with gzip.open(archivo, "at", encoding="utf-8") as salida:
        salida.write('{"cita_id": -1}\n')
    with pytest.raises(LoteRechazado):
        validar_lote_crudo(control, "prueba", lote_id)
    assert control.lote(lote_id)["estado"] == "DESCARTADO"
    assert control.checkpoint() == 0


@pytest.mark.req("E2-10", "E2-1")
def test_crudo_tiene_exactamente_el_contrato(spark, control, raw):
    """Cada registro crudo trae las columnas del contrato, ni una más (ni datos personales), también las nulas."""
    lote_id = extraer_lote(spark, control, raw, "inicial")
    for entidad, (_, columnas) in ENTIDADES.items():
        for archivo in manifiesto.archivos_de_datos(raw / nombre_lote(lote_id) / entidad):
            with gzip.open(archivo, "rt", encoding="utf-8") as entrada:
                claves = {tuple(json.loads(linea)) for linea in entrada}
            assert claves == {columnas}, entidad


@pytest.mark.req("E2-5", "E2-1")
def test_microsegundos_preservados(spark, control, raw, owner):
    cita = crear_cita(owner)
    lote_id = extraer_lote(spark, control, raw, "inicial")
    en_oltp = owner.execute(
        """SELECT to_char(created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"')
             FROM appointments WHERE appointment_id = %s""",
        (cita.cita_id,),
    ).fetchone()[0]
    assert citas_del_lote(raw, lote_id)[cita.cita_id]["creada_en"] == en_oltp


@pytest.mark.req("E2-6")
def test_extraccion_solapada_rechazada(spark, control, raw):
    with exclusion_etl(control):
        with pytest.raises(EjecucionSolapada):
            extraer_lote(spark, control, raw, "inicial")
    assert control.checkpoint() == 0
