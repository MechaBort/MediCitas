"""Etapa 10: los cuatro indicadores contra los esperados calculados a mano del conjunto de control (E2-9, CA6).

Necesita el conjunto cargado: scripts/etapa2/control.sh (las cuatro fases, con el DAG). Si CTRL-A no está en
bi.v_citas, las pruebas se saltan con el motivo a la vista. Los esperados están en olap/datos/control/esperados.yaml
y su derivación en docs/etapa2/datos-control.md: nunca se calculan con el código del pipeline.
"""

from __future__ import annotations

import hashlib
import json
from fractions import Fraction
from pathlib import Path

import pytest
import yaml

from medicitas_olap import indicadores, thrift

DATOS = Path(__file__).parents[2] / "datos" / "control"
CLINICAS = ("CTRL-A", "CTRL-B", "CTRL-C")
DESDE, HASTA = "2025-01", "2025-03"
TASAS = ("ausentismo", "cancelacion", "anticipacion")


@pytest.fixture(scope="module")
def esperados() -> dict:
    return yaml.safe_load((DATOS / "esperados.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module", autouse=True)
def control_cargado() -> None:
    try:
        cargado = thrift.consultar("SELECT count(*) FROM bi.v_citas WHERE clinica_codigo = 'CTRL-A'")[0][0]
    except Exception as error:  # sin Thrift, o con la compuerta cerrada
        pytest.skip(f"no se pudo leer bi.v_citas: {error}")
    if not cargado:
        pytest.skip("el conjunto de control no está cargado: correr scripts/etapa2/control.sh")


def numero(valor) -> float | None:
    """Un esperado ("1/3", 48 o null) como float, para comparar con lo que devuelve Spark."""
    return None if valor is None else float(Fraction(str(valor)))


def grupos(clinica: dict, desglose: str) -> dict[tuple[str, str], dict]:
    """(mes, grupo) -> esperado, para un desglose (ninguno usa el grupo 'total')."""
    clave = {"ninguno": "total", "profesional": "profesional", "servicio": "servicio"}[desglose]
    resultado = {}
    for mes, datos in clinica.items():
        if desglose == "ninguno":
            resultado[(mes, "total")] = datos["total"]
        else:
            resultado.update({(mes, str(grupo)): valor for grupo, valor in datos.get(clave, {}).items()})
    return resultado


def calculados(nombre: str, clinica: str, desglose: str, desde: str = DESDE, hasta: str = HASTA) -> dict:
    filas = indicadores.calcular(nombre, clinica, desde, hasta, desglose)
    if nombre == "estados":
        por_grupo: dict = {}
        for fila in filas:
            por_grupo.setdefault((fila["mes_atencion"], fila["grupo"]), {})[fila["estado"]] = fila["citas"]
        return por_grupo
    return {(fila["mes_atencion"], fila["grupo"]): fila["valor"] for fila in filas}


@pytest.mark.req("E2-9", "CA6")
@pytest.mark.parametrize("desglose", indicadores.DESGLOSES)
@pytest.mark.parametrize("clinica", CLINICAS)
def test_cuatro_indicadores_coinciden_con_control(esperados, clinica, desglose):
    """Los cuatro indicadores, por clínica, mes y desglose, son iguales a los calculados a mano."""
    esperado = grupos(esperados[clinica], desglose)

    assert calculados("estados", clinica, desglose) == {g: e["estados"] for g, e in esperado.items()}
    for tasa in TASAS:
        obtenido = calculados(tasa, clinica, desglose)
        assert set(obtenido) == set(esperado), (tasa, set(obtenido) ^ set(esperado))
        for grupo, valores in esperado.items():
            if valores[tasa] is None:
                assert obtenido[grupo] is None, (tasa, grupo, obtenido[grupo])
            else:
                assert obtenido[grupo] == pytest.approx(numero(valores[tasa]), abs=1e-9), (tasa, grupo)


@pytest.mark.req("E2-9", "CA6")
def test_periodo_vacio_sin_datos():
    """CTRL-C no tiene citas en febrero de 2025: ningún indicador devuelve filas (y nunca un 0 inventado)."""
    for nombre in indicadores.NOMBRES:
        assert indicadores.calcular(nombre, "CTRL-C", "2025-02", "2025-02") == [], nombre


@pytest.mark.req("E2-9", "CA6")
def test_denominador_nulo_devuelve_null():
    """Sin denominador el indicador es NULL ("sin datos"), no 0: C2 en marzo solo tiene una reprogramada, y A2 en
    febrero solo una cancelada (sin desenlaces para el ausentismo)."""
    c2 = {nombre: calculados(nombre, "CTRL-C", "profesional", "2025-03", "2025-03")[("2025-03", "90006")]
          for nombre in TASAS}
    assert c2 == {"ausentismo": None, "cancelacion": None, "anticipacion": None}
    assert calculados("ausentismo", "CTRL-A", "profesional", "2025-02", "2025-02")[("2025-02", "90002")] is None


@pytest.mark.req("SCD2")
def test_scd2_control_antes_y_despues(esperados):
    """Las citas de A1 creadas antes del cambio de especialidad (2025-02-15T12:00Z) muestran las especialidades de
    entonces; las creadas después, las nuevas. 900111 se cargó antes de conocerse el cambio y quedó reasociada."""
    scd2 = esperados["puntuales"]["scd2"]
    filas = dict(thrift.consultar(
        "SELECT cita_id, especialidades_al_crear FROM bi.v_citas "
        f"WHERE clinica_codigo = '{scd2['clinica']}' AND cita_id IN (900107, 900109, 900110, 900111)"
    ))
    assert filas == {**scd2["antes"], **scd2["despues"]}
    actuales = {fila[0] for fila in thrift.consultar(
        "SELECT DISTINCT profesional_nombre FROM bi.v_citas WHERE profesional_id = 90001")}
    assert len(actuales) == 1, "el desglose usa el nombre actual: un solo grupo para A1"


@pytest.mark.req("E2-9")
def test_borde_de_mes_cuenta_en_el_mes_local(esperados):
    """900201 se atiende a las 23:30 del 31 de enero en Bogotá (04:30Z del 1 de febrero): cuenta en enero."""
    borde = esperados["puntuales"]["borde_de_mes"]
    filas = thrift.consultar(
        f"SELECT mes_atencion FROM bi.v_citas WHERE clinica_codigo = '{borde['clinica']}' "
        f"AND cita_id = {borde['cita_id']}"
    )
    assert filas == [(borde["mes_atencion"],)]


# --- Repetir un lote (CA3, E2-8) ---------------------------------------------------------------------------------


def huella_hechos() -> str:
    """Hash del contenido del hecho de las clínicas de control, sin lote_aplicado (de dónde vino, no qué dice)."""
    columnas = [f[0] for f in thrift.consultar("DESCRIBE wh.fact_cita") if f[0] and not f[0].startswith("#")]
    columnas = [c for c in dict.fromkeys(columnas) if c != "lote_aplicado"]
    fila = thrift.consultar(
        "SELECT sha2(concat_ws(',', sort_array(collect_list(sha2(to_json(struct("
        + ", ".join(columnas) + ")), 256)))), 256) FROM wh.fact_cita WHERE clinica_id BETWEEN 9001 AND 9003"
    )
    return fila[0][0]


def huella_indicadores() -> str:
    todo = {
        f"{nombre}|{clinica}|{desglose}": indicadores.calcular(nombre, clinica, DESDE, HASTA, desglose)
        for nombre in indicadores.NOMBRES for clinica in CLINICAS for desglose in indicadores.DESGLOSES
    }
    return hashlib.sha256(json.dumps(todo, sort_keys=True, default=str).encode()).hexdigest()


def lote_de_anomalias(control) -> int:
    """El lote inyectado desde lote-anomalias/ (lo dice el manifiesto: el origen de citas.jsonl)."""
    with control.conectar() as conexion:
        lotes = conexion.execute(
            "SELECT lote_id, ruta FROM lote WHERE modo = 'inyeccion' AND aplicado_en_pub IS NOT NULL ORDER BY lote_id"
        ).fetchall()
    for lote_id, ruta in lotes:
        origen = json.loads((Path(ruta) / "_MANIFIESTO.json").read_text())["entidades"]["citas"]["origen"] or ""
        if "lote-anomalias" in origen:
            return lote_id
    pytest.skip("falta el lote de anomalías: correr scripts/etapa2/control.sh")


@pytest.mark.req("CA3", "E2-8")
def test_repetir_lote_deja_hechos_e_indicadores_iguales():
    """Reprocesar el lote de anomalías con el DAG e inyectarlo otra vez (duplicado) no cambia ni los hechos ni los
    indicadores: cada fila ya aplicada sale "sin cambio", obsoleta o en conflicto, nunca dos veces."""
    from medicitas_olap.config import ENTORNOS
    from medicitas_olap.ctl import Control
    from medicitas_olap.inyeccion import inyectar_lote
    from tests.airflow import abrir_api, correr
    from tests.conftest import CTL_DSN

    api = abrir_api()
    control = Control(CTL_DSN, "ctl")
    lote = lote_de_anomalias(control)
    hechos, valores = huella_hechos(), huella_indicadores()

    _, estado = correr(api, modo="reprocesar", lotes=[lote])
    assert estado == "success"
    inyectar_lote(DATOS / "lote-anomalias", control, "prueba-repetir", Path(ENTORNOS["principal"].raw))
    _, estado = correr(api)
    assert estado == "success"

    assert huella_hechos() == hechos
    assert huella_indicadores() == valores
