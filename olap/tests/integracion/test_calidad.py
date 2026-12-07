"""Etapa 10: calidad de los datos con el conjunto de control: cuarentena, versiones atrasadas, dimensión tardía y
rastreo (CA5, E2-5 y E2-7; el rastreo es la herramienta de la defensa, riesgo R8).

Necesita el conjunto cargado (scripts/etapa2/control.sh); si no, las pruebas se saltan con el motivo a la vista.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from medicitas_olap import rastreo, thrift

DATOS = Path(__file__).parents[2] / "datos" / "control"


@pytest.fixture(scope="module")
def puntuales() -> dict:
    return yaml.safe_load((DATOS / "esperados.yaml").read_text(encoding="utf-8"))["puntuales"]


@pytest.fixture(scope="module", autouse=True)
def control_cargado() -> None:
    try:
        cargado = thrift.consultar("SELECT count(*) FROM bi.v_citas WHERE clinica_codigo = 'CTRL-A'")[0][0]
    except Exception as error:
        pytest.skip(f"no se pudo leer bi.v_citas: {error}")
    if not cargado:
        pytest.skip("el conjunto de control no está cargado: correr scripts/etapa2/control.sh")


@pytest.mark.req("CA5")
def test_cuarentena_con_motivo(puntuales):
    """Cada registro rechazado del lote de anomalías está en la cuarentena con su motivo y su registro crudo, y
    v_calidad lo cuenta para CTRL-A. Ninguno llegó al hecho."""
    for esperado in puntuales["cuarentena"]:
        filas = thrift.consultar(
            "SELECT motivo, registro_json FROM wh.cuarentena "
            f"WHERE clinica_id = 9001 AND cita_id = {esperado['cita_id']} AND motivo = '{esperado['motivo']}'"
        )
        assert filas, esperado
        assert all(str(esperado["cita_id"]) in registro for _, registro in filas)
    assert thrift.consultar("SELECT count(*) FROM wh.fact_cita WHERE clinica_id = 9001 AND cita_id = 900199")[0][0] == 0
    motivos = {fila[0] for fila in thrift.consultar("DESCRIBE bi.v_calidad")}
    assert "motivo" in motivos
    por_motivo = dict(thrift.consultar(
        "SELECT motivo, sum(registros) FROM bi.v_calidad WHERE clinica_codigo = 'CTRL-A' GROUP BY motivo"
    ))
    assert por_motivo.get("ESTADO_INVALIDO", 0) >= 1 and por_motivo.get("CONFLICTO_VERSION", 0) >= 1


@pytest.mark.req("CA5", "E2-5")
def test_version_atrasada_no_revierte(puntuales):
    """La versión 1 (reservada) de 900101 llegó en el lote de anomalías después de la versión 2 (atendida): se
    descarta como obsoleta y la cita sigue atendida, con la versión 2."""
    caso = puntuales["version_atrasada"]
    filas = thrift.consultar(
        f"SELECT estado, version_aplicada FROM wh.fact_cita WHERE clinica_id = 9001 AND cita_id = {caso['cita_id']}"
    )
    assert filas == [(caso["estado"], 2)]


@pytest.mark.req("E2-7")
def test_dimension_tardia_se_resuelve(puntuales):
    """900150 llegó con un profesional desconocido (miembro inferido); el lote siguiente trajo al profesional. La cita
    nunca se perdió y ahora muestra su nombre real; el profesional ya no es inferido."""
    caso = puntuales["dimension_tardia"]
    filas = thrift.consultar(
        "SELECT profesional_id, profesional_nombre FROM bi.v_citas "
        f"WHERE clinica_codigo = '{caso['clinica']}' AND cita_id = {caso['cita_id']}"
    )
    assert filas == [(caso["profesional_id"], caso["profesional_nombre"])]
    inferidos = thrift.consultar(
        f"SELECT es_inferido FROM wh.dim_profesional WHERE profesional_id = {caso['profesional_id']} AND es_actual"
    )
    assert inferidos == [(False,)]


@pytest.mark.req("E2-7", "CA5")
def test_rastreo_recorre_la_cita():
    """rastrear() sigue a 900101 por todas las capas: OLTP (versión 2), los lotes que la traen (también la copia
    atrasada del lote de anomalías), el hecho con su carpeta de versión, la versión SCD2 y bi.v_citas."""
    from medicitas_olap.ctl import Control
    from tests.conftest import CTL_DSN, EXTRACT_DSN

    recorrido = rastreo.rastrear("CTRL-A", 900101, control=Control(CTL_DSN, "ctl"), oltp_dsn=EXTRACT_DSN)

    assert recorrido["oltp"]["version"] == 2
    versiones = {(copia["modo"], copia["version"]) for copia in recorrido["lotes"]}
    assert ("inicial", 2) in versiones and ("inyeccion", 1) in versiones
    assert recorrido["hecho"]["estado"] == "atendida"
    assert recorrido["particion"]["mes_atencion"] == "2025-01"
    assert "/fact_cita/mes_atencion=2025-01/v" in recorrido["particion"]["ubicacion"]
    assert recorrido["profesional"]["especialidades"] == "Control Medicina"
    assert recorrido["bi"]["estado"] == "atendida"
