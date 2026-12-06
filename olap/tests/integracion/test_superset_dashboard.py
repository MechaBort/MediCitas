"""Etapa 11: conciliación de los gráficos de Superset, invalidación de caché y compuerta cerrada (E2-8, E2-9, CA6).

Verifica que:
  - los cuatro gráficos del tablero indicadores-citas y sus dos tablas de desglose (por profesional y por servicio),
    consultados con su configuración guardada, devuelven los valores esperados del conjunto de control;
  - tras modificar una cita en el OLTP y correr el DAG, Superset refleja el cambio sin force y sin caché obsoleta;
  - con la compuerta bi cerrada, Superset devuelve error (sin cachearlo) y al abrirla vuelve con datos frescos;
  - superset_cache.invalidar() funciona contra el Superset real usando la cuenta de servicio svc_etl.
"""

from __future__ import annotations

import os
from fractions import Fraction
from pathlib import Path

import pytest
import yaml

from medicitas_olap import config, publicacion, superset_cache, thrift
from tests import airflow as af
from tests import superset_api as sa
from tests.conftest import crear_cita

DATOS_CONTROL = Path(__file__).parents[2] / "datos" / "control" / "esperados.yaml"
USUARIOS_CONTROL = {
    "CTRL-A": "analista.ctrl_a",
    "CTRL-B": "analista.ctrl_b",
    "CTRL-C": "analista.ctrl_c",
}


def _numero(valor) -> float | None:
    return None if valor is None else float(Fraction(str(valor)))


@pytest.fixture(scope="module", autouse=True)
def superset_listo() -> None:
    sa.verificar_disponible()


@pytest.fixture(scope="module")
def admin():
    return sa.sesion_admin()


@pytest.mark.req("E2-8", "E2-9")
def test_invalidacion_cache_con_svc_etl():
    """superset_cache.invalidar() autentica con svc_etl e invalida los datasets de bi en el Superset real."""
    assert os.environ.get("SUPERSET_URL"), "Falta SUPERSET_URL en el entorno de pruebas"
    invalidados = superset_cache.invalidar()
    assert invalidados >= 3, f"Se esperaban al menos 3 datasets de bi invalidados, fueron {invalidados}"


MESES_CONTROL = ["2025-01", "2025-02", "2025-03"]
FILTRO_PERIODO = [{"col": "mes_atencion", "op": "IN", "val": MESES_CONTROL}]
# Columnas por estado de las tablas de desglose (métricas ad hoc SUM(es_<estado>)), como las rotula el gráfico.
COLUMNAS_ESTADO = {
    "Reservadas": "reservada",
    "Atendidas": "atendida",
    "Ausentes": "ausente",
    "Canceladas": "cancelada",
    "Reprogramadas": "reprogramada",
}


def _control_cargado() -> None:
    try:
        cargado = thrift.consultar("SELECT count(*) FROM bi.v_citas WHERE clinica_codigo = 'CTRL-A'")[0][0]
    except Exception as error:
        pytest.skip(f"No se pudo leer bi.v_citas: {error}")
    if not cargado:
        pytest.skip("El conjunto de control no está cargado: correr scripts/etapa2/control.sh")


def _graficos(admin, nombres: set[str]) -> dict[str, dict]:
    """{nombre: params guardados} de los gráficos de indicadores-citas; falla si falta alguno."""
    por_nombre = {c["slice_name"]: c["id"] for c in sa.buscar_charts_de_dashboard(admin, "indicadores-citas")}
    assert nombres <= set(por_nombre), f"Faltan gráficos en indicadores-citas: {nombres - set(por_nombre)}"
    return {nombre: sa.parametros_grafico(admin, por_nombre[nombre]) for nombre in nombres}


def _filas(resp) -> list[dict]:
    assert resp.status_code == 200, resp.text
    return resp.json()["result"][0]["data"]


def _igual(obtenido, esperado, contexto) -> None:
    valor = _numero(esperado)
    if valor is None:
        assert obtenido is None, (*contexto, obtenido)
    else:
        assert obtenido == pytest.approx(valor, abs=1e-6), (*contexto, obtenido, valor)


@pytest.mark.req("CA6", "E2-9")
def test_cuatro_graficos_coinciden_con_control(admin):
    """Cada uno de los cuatro gráficos de indicadores-citas, consultado con SU configuración guardada (eje, agrupación y
    métrica) y con la cuenta restringida de cada clínica de control, da los valores de esperados.yaml."""
    _control_cargado()
    esperados = yaml.safe_load(DATOS_CONTROL.read_text(encoding="utf-8"))
    ds_citas = sa.buscar_dataset_id(admin, "v_citas")
    graficos = _graficos(
        admin,
        {"Citas por estado y periodo", "Tasa de ausentismo", "Tasa de cancelación", "Anticipación promedio de reservas"},
    )
    assert "Última actualización (corte)" in {c["slice_name"] for c in sa.buscar_charts_de_dashboard(admin, "indicadores-citas")}

    for clinica, usuario in USUARIOS_CONTROL.items():
        sesion = sa.sesion_clinica(usuario)
        datos_esperados = esperados[clinica]

        # a) Citas por estado y periodo: eje mes_atencion, serie por estado, métrica citas
        params = graficos["Citas por estado y periodo"]
        metrica = params["metrics"][0]
        por_mes_estado: dict[str, dict[str, int]] = {}
        for fila in _filas(sa.consultar_grafico(sesion, ds_citas, params, FILTRO_PERIODO)):
            por_mes_estado.setdefault(fila["mes_atencion"], {})[fila["estado"]] = int(fila[metrica])
        assert por_mes_estado == {mes: d["total"]["estados"] for mes, d in datos_esperados.items()}, clinica

        # b), c), d) una serie por mes con la métrica que el gráfico tiene guardada
        for nombre, clave in (
            ("Tasa de ausentismo", "ausentismo"),
            ("Tasa de cancelación", "cancelacion"),
            ("Anticipación promedio de reservas", "anticipacion"),
        ):
            params = graficos[nombre]
            metrica = params["metrics"][0]
            obtenido = {f["mes_atencion"]: f[metrica] for f in _filas(sa.consultar_grafico(sesion, ds_citas, params, FILTRO_PERIODO))}
            assert set(obtenido) == set(datos_esperados), (clinica, nombre, obtenido)
            for mes, d in datos_esperados.items():
                _igual(obtenido[mes], d["total"][clave], (clinica, nombre, mes))


@pytest.mark.req("CA6", "E2-9")
def test_desgloses_por_profesional_y_servicio_coinciden_con_control(admin):
    """Las tablas de desglose del tablero (por profesional y por servicio), con su configuración guardada y la cuenta de
    cada clínica de control, dan por mes y grupo los estados y los tres indicadores de esperados.yaml."""
    _control_cargado()
    esperados = yaml.safe_load(DATOS_CONTROL.read_text(encoding="utf-8"))
    ds_citas = sa.buscar_dataset_id(admin, "v_citas")
    graficos = _graficos(admin, {"Indicadores por profesional", "Indicadores por servicio"})

    for nombre, desglose, columna_id in (
        ("Indicadores por profesional", "profesional", "profesional_id"),
        ("Indicadores por servicio", "servicio", "servicio_id"),
    ):
        params = graficos[nombre]
        assert columna_id in params["groupby"] and "mes_atencion" in params["groupby"], (nombre, params["groupby"])
        for clinica, usuario in USUARIOS_CONTROL.items():
            filas = _filas(sa.consultar_grafico(sa.sesion_clinica(usuario), ds_citas, params, FILTRO_PERIODO))
            obtenido = {(f["mes_atencion"], int(f[columna_id])): f for f in filas}
            esperado = {
                (mes, int(grupo)): valores
                for mes, d in esperados[clinica].items()
                for grupo, valores in d[desglose].items()
            }
            assert set(obtenido) == set(esperado), (nombre, clinica, sorted(obtenido), sorted(esperado))
            for clave, valores in esperado.items():
                fila = obtenido[clave]
                estados = {estado: int(fila[col]) for col, estado in COLUMNAS_ESTADO.items() if fila[col]}
                assert estados == valores["estados"], (nombre, clinica, clave, estados)
                _igual(fila["tasa_ausentismo"], valores["ausentismo"], (nombre, clinica, clave, "ausentismo"))
                _igual(fila["tasa_cancelacion"], valores["cancelacion"], (nombre, clinica, clave, "cancelacion"))
                _igual(fila["anticipacion_promedio_horas"], valores["anticipacion"], (nombre, clinica, clave, "anticipacion"))


@pytest.mark.req("E2-8", "E2-9")
def test_compuerta_cerrada_superset_error_no_cacheado(admin):
    """Con la compuerta bi cerrada, Superset falla en count(*), RLS y DISTINCT sin cachear el error; al abrir vuelve fresco."""
    try:
        total = thrift.consultar("SELECT count(*) FROM bi.v_citas WHERE clinica_codigo = 'CR-SJ-001'")[0][0]
    except Exception as error:
        pytest.skip(f"No se pudo leer bi.v_citas: {error}")
    if not total:
        pytest.skip("CR-SJ-001 no tiene filas en bi.v_citas")

    ds_citas = sa.buscar_dataset_id(admin, "v_citas")
    sesion = sa.sesion_clinica("analista.sanjose")
    entorno = config.ENTORNOS["principal"]

    # 1. Calentar caché con la compuerta abierta
    r_ok = sa.consultar_datos(sesion, ds_citas, metrics=["citas"], force=False)
    assert r_ok.status_code == 200, r_ok.text
    valor_inicial = r_ok.json()["result"][0]["data"][0]["citas"]
    assert valor_inicial > 0

    try:
        # 2. Cerrar la compuerta e invalidar la caché (exactamente como hace publicar())
        publicacion.bloquear_vistas(entorno, 999999)
        superset_cache.invalidar()

        # 3. count(*), filtro RLS (automático) y DISTINCT deben fallar, sin usar caché
        for desc, kwargs in (
            ("count(*)", {"metrics": ["citas"], "force": False}),
            ("RLS+estado", {"columns": ["estado"], "metrics": ["citas"], "force": False}),
            ("DISTINCT", {"columns": ["estado"], "force": False}),
        ):
            r_err = sa.consultar_datos(sesion, ds_citas, **kwargs)
            assert r_err.status_code >= 400, f"{desc} no falló con compuerta cerrada: {r_err.status_code} {r_err.text}"
    finally:
        # 4. Reabrir la compuerta e invalidar caché
        publicacion.abrir_vistas(entorno)
        superset_cache.invalidar()

    # 5. Al reabrir, las consultas vuelven frescas sin necesidad de force
    r_recuperado = sa.consultar_datos(sesion, ds_citas, metrics=["citas"], force=False)
    assert r_recuperado.status_code == 200, r_recuperado.text
    assert r_recuperado.json()["result"][0]["data"][0]["citas"] == valor_inicial


@pytest.mark.req("CA6", "E2-9")
def test_dashboard_refleja_lote_sin_cache_obsoleta(admin, owner):
    """Tras cancelar una cita en el OLTP y ejecutar el DAG, Superset refleja el cambio sin force y avanza última carga."""
    api_airflow = af.abrir_api()
    ds_citas = sa.buscar_dataset_id(admin, "v_citas")
    ds_ultima = sa.buscar_dataset_id(admin, "v_ultima_carga")
    sesion = sa.sesion_clinica("analista.sanjose")

    # 1. Crear una cita nueva en CR-SJ-001 (clinica_id=1) y llevarla al warehouse con el DAG
    nueva = crear_cita(owner, clinica_id=1)
    _, estado_1 = af.correr(api_airflow, modo="incremental")
    assert estado_1 == "success"

    # 2. Calentar la caché de Superset (force=False)
    def _contar_canceladas() -> int:
        r = sa.consultar_datos(
            sesion,
            ds_citas,
            columns=["estado"],
            metrics=["citas"],
            force=False,
        )
        assert r.status_code == 200, r.text
        por_estado = {f["estado"]: int(f["citas"]) for f in r.json()["result"][0]["data"]}
        return por_estado.get("cancelada", 0)

    def _ultima_pub() -> int:
        r = sa.consultar_datos(
            sesion,
            ds_ultima,
            columns=["publicacion_id"],
            force=False,
        )
        assert r.status_code == 200, r.text
        filas = r.json()["result"][0]["data"]
        assert filas, "v_ultima_carga no devolvió filas"
        return int(filas[0]["publicacion_id"])

    canceladas_antes = _contar_canceladas()
    pub_antes = _ultima_pub()

    # 3. Cancelar esa cita en el OLTP y ejecutar el DAG incremental (invalida caché al publicar)
    admin_clinica = owner.execute(
        "SELECT user_id FROM users u JOIN appointments a USING (clinic_id) "
        "WHERE a.appointment_id = %s AND u.role_id = 2 LIMIT 1",
        (nueva.cita_id,),
    ).fetchone()[0]
    owner.execute(
        """UPDATE appointments
              SET appointment_status_id = 4, cancel_reason = 'prueba superset',
                  cancelled_by = %s, cancelled_at = now(), updated_by = 1
            WHERE appointment_id = %s""",
        (admin_clinica, nueva.cita_id),
    )

    _, estado_2 = af.correr(api_airflow, modo="incremental")
    assert estado_2 == "success"

    # 4. Consultar Superset SIN force: debe mostrar +1 cancelada y publicacion_id mayor
    canceladas_despues = _contar_canceladas()
    pub_despues = _ultima_pub()
    assert canceladas_despues == canceladas_antes + 1, (canceladas_antes, canceladas_despues)
    assert pub_despues > pub_antes, (pub_antes, pub_despues)
