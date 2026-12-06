"""Etapa 13 (CA2): recorrido real de punta a punta desde la API HTTP de MediCitas hasta el warehouse (E2-1, E2-2, E2-8).

Usa tokens reales de Keycloak (`recepcion.sanjose` / `medicitas`) contra el gateway Nginx (`API_URL`):
  1. Crear y cancelar una cita desde la API -> ejecutar DAG -> verificar `estado = 'cancelada'` y `version = 2`.
  2. Registrar desenlace (`POST /appointments/:id/outcome`) sobre una cita pasada -> ejecutar DAG -> verificar `atendida`.
  3. Reprogramar una cita (`POST /appointments/:id/reschedule`) -> ejecutar DAG -> verificar conciliación de
     identidades: la original queda `reprogramada` y la nueva apunta a ella con `cita_origen_id`.

Las tres operaciones comparten una única corrida incremental del DAG para mantener el tiempo de prueba razonable
sin sacrificar cobertura real.
"""

from __future__ import annotations

import os
from datetime import datetime

import psycopg
import pytest
import requests

from medicitas_olap import thrift
from tests import airflow as af
from tests.conftest import OWNER_DSN

API_URL = os.environ.get("API_URL", "http://gateway:3000").rstrip("/")
KEYCLOAK_URL = os.environ.get("KEYCLOAK_URL", "http://keycloak:8080").rstrip("/")


def _token(username: str = "recepcion.sanjose", password: str = "medicitas") -> str:
    try:
        resp = requests.post(
            f"{KEYCLOAK_URL}/realms/medicitas/protocol/openid-connect/token",
            data={
                "grant_type": "password",
                "client_id": "medicitas-api",
                "username": username,
                "password": password,
            },
            timeout=20,
        )
    except requests.RequestException as error:
        pytest.skip(f"Keycloak no responde en {KEYCLOAK_URL}: {error}")
    resp.raise_for_status()
    return resp.json()["access_token"]


def _api(method: str, path: str, token: str, body: dict | None = None) -> requests.Response:
    headers = {"Authorization": f"Bearer {token}"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    return requests.request(method, f"{API_URL}{path}", headers=headers, json=body, timeout=30)


def _preparar_dia_libre(con: psycopg.Connection, clinica_id: int, prof_id: int, pasado: bool = False):
    """Encuentra un día libre (futuro o pasado) y agrega un bloque de horario 08:00-12:00 para el profesional."""
    rango = (
        "current_date - 30 - (random() * 90)::int"
        if pasado
        else "current_date + 60 + (random() * 500)::int"
    )
    fila = con.execute(
        f"""SELECT d::date FROM (SELECT ({rango}) AS d FROM generate_series(1, 80)) c
             WHERE NOT EXISTS (
                 SELECT 1 FROM professional_schedules s
                  WHERE s.professional_id = %s
                    AND s.period && tstzrange((d - 1)::timestamptz, (d + 2)::timestamptz)
             )
             LIMIT 1""",
        (prof_id,),
    ).fetchone()
    assert fila, "No se encontró un día libre para preparar el horario"
    dia = fila[0]
    con.execute(
        """INSERT INTO professional_schedules (clinic_id, professional_id, period, updated_by)
           SELECT %s, %s, tstzrange((%s::date + time '08:00') AT TIME ZONE time_zone,
                                    (%s::date + time '12:00') AT TIME ZONE time_zone), 1
             FROM clinics WHERE clinic_id = %s""",
        (clinica_id, prof_id, dia, dia, clinica_id),
    )
    return dia


def _instante_local(con: psycopg.Connection, clinica_id: int, dia, hora: str) -> str:
    ts: datetime = con.execute(
        "SELECT ((%s::date + %s::time) AT TIME ZONE time_zone) FROM clinics WHERE clinic_id = %s",
        (dia, hora, clinica_id),
    ).fetchone()[0]
    return ts.isoformat()


@pytest.fixture(scope="module")
def escenario_ca2():
    """Ejecuta las tres operaciones reales en la API y luego dispara el DAG incremental una vez."""
    try:
        health = requests.get(f"{API_URL}/health", timeout=5)
        if health.status_code != 200:
            pytest.skip(f"Gateway no responde sano en {API_URL}/health: HTTP {health.status_code}")
    except requests.RequestException as error:
        pytest.skip(f"Gateway no responde en {API_URL}: {error}")

    api_airflow = af.abrir_api()
    bearer = _token("recepcion.sanjose", "medicitas")

    with psycopg.connect(OWNER_DSN, autocommit=True) as con:
        clinica_id = con.execute("SELECT clinic_id FROM clinics WHERE clinic_code = 'CR-SJ-001'").fetchone()[0]
        prof_id, srv_id = con.execute(
            """SELECT spp.professional_id, spp.service_id
                 FROM services_per_professionals spp
                 JOIN services s ON s.service_id = spp.service_id AND s.is_active
                 JOIN users u ON u.user_id = spp.professional_id AND u.is_active
                 JOIN professionals p ON p.user_id = u.user_id AND p.is_active
                WHERE spp.clinic_id = %s AND spp.is_active
                ORDER BY spp.professional_id LIMIT 1""",
            (clinica_id,),
        ).fetchone()
        paciente_id = con.execute(
            "SELECT patient_id FROM patients WHERE clinic_id = %s AND is_active ORDER BY patient_id LIMIT 1",
            (clinica_id,),
        ).fetchone()[0]

        # 1. Crear y cancelar una cita futura vía API HTTP
        dia_cancel = _preparar_dia_libre(con, clinica_id, prof_id, pasado=False)
        inicio_cancel = _instante_local(con, clinica_id, dia_cancel, "09:00")
        r_book1 = _api(
            "POST",
            "/appointments",
            bearer,
            {"patientId": paciente_id, "professionalId": prof_id, "serviceId": srv_id, "start": inicio_cancel},
        )
        assert r_book1.status_code == 201, r_book1.text
        cita_cancel_id = int(r_book1.json()["appointmentId"])

        r_cancel = _api(
            "POST",
            f"/appointments/{cita_cancel_id}/cancel",
            bearer,
            {"reason": "Prueba CA2 cancelación desde API"},
        )
        assert r_cancel.status_code == 200, r_cancel.text

        # 2. Preparar cita pasada en OLTP (la API no reserva en el pasado) y registrar desenlace vía API
        dia_pasado = _preparar_dia_libre(con, clinica_id, prof_id, pasado=True)
        cita_outcome_id = con.execute(
            """INSERT INTO appointments (clinic_id, patient_id, professional_id, service_id, period, updated_by)
               SELECT %s, %s, %s, %s, tstzrange((%s::date + time '09:00') AT TIME ZONE time_zone, NULL), 1
                 FROM clinics WHERE clinic_id = %s
               RETURNING appointment_id""",
            (clinica_id, paciente_id, prof_id, srv_id, dia_pasado, clinica_id),
        ).fetchone()[0]

        r_out = _api("POST", f"/appointments/{cita_outcome_id}/outcome", bearer, {"outcome": "atendida"})
        assert r_out.status_code == 200, r_out.text

        # 3. Crear y reprogramar una cita vía API HTTP
        dia_reprog = _preparar_dia_libre(con, clinica_id, prof_id, pasado=False)
        inicio_orig = _instante_local(con, clinica_id, dia_reprog, "09:00")
        inicio_nueva = _instante_local(con, clinica_id, dia_reprog, "10:30")
        r_book2 = _api(
            "POST",
            "/appointments",
            bearer,
            {"patientId": paciente_id, "professionalId": prof_id, "serviceId": srv_id, "start": inicio_orig},
        )
        assert r_book2.status_code == 201, r_book2.text
        cita_reprog_orig_id = int(r_book2.json()["appointmentId"])

        r_reprog = _api("POST", f"/appointments/{cita_reprog_orig_id}/reschedule", bearer, {"start": inicio_nueva})
        assert r_reprog.status_code == 201, r_reprog.text
        cita_reprog_nueva_id = int(r_reprog.json()["appointmentId"])

    # Ejecutar el DAG incremental real por la API REST de Airflow
    run_id, estado = af.correr(api_airflow, modo="incremental")
    assert estado == "success", f"El DAG falló en corrida CA2 ({run_id}): {estado}"

    return {
        "cancel_id": cita_cancel_id,
        "outcome_id": cita_outcome_id,
        "reprog_orig_id": cita_reprog_orig_id,
        "reprog_nueva_id": cita_reprog_nueva_id,
    }


@pytest.mark.req("CA2", "E2-1", "E2-2")
def test_crear_y_cancelar_desde_api_llega_al_warehouse(escenario_ca2):
    """Crear y cancelar una cita desde la API actualiza el OLTP y queda en el warehouse como cancelada (versión 2)."""
    cid = escenario_ca2["cancel_id"]
    filas_wh = thrift.consultar(
        f"SELECT estado, version_aplicada FROM wh.fact_cita WHERE cita_id = {cid}"
    )
    assert filas_wh == [("cancelada", 2)], filas_wh
    filas_bi = thrift.consultar(
        f"SELECT clinica_codigo, estado FROM bi.v_citas WHERE cita_id = {cid}"
    )
    assert filas_bi == [("CR-SJ-001", "cancelada")], filas_bi


@pytest.mark.req("CA2")
def test_desenlace_desde_api(escenario_ca2):
    """Registrar un desenlace (atendida) desde la API se refleja en bi.v_citas tras ejecutar el DAG."""
    cid = escenario_ca2["outcome_id"]
    filas_wh = thrift.consultar(
        f"SELECT estado, version_aplicada FROM wh.fact_cita WHERE cita_id = {cid}"
    )
    assert filas_wh == [("atendida", 2)], filas_wh
    filas_bi = thrift.consultar(
        f"SELECT clinica_codigo, estado, es_atendida FROM bi.v_citas WHERE cita_id = {cid}"
    )
    assert filas_bi == [("CR-SJ-001", "atendida", 1)], filas_bi


@pytest.mark.req("CA2", "E2-8")
def test_reprogramacion_desde_api_concilia_identidades(escenario_ca2):
    """Reprogramar desde la API conserva la cita original como reprogramada y vincula la nueva con cita_origen_id."""
    orig_id = escenario_ca2["reprog_orig_id"]
    nueva_id = escenario_ca2["reprog_nueva_id"]

    orig = thrift.consultar(
        f"SELECT estado, version_aplicada, cita_origen_id FROM wh.fact_cita WHERE cita_id = {orig_id}"
    )
    nueva = thrift.consultar(
        f"SELECT estado, version_aplicada, cita_origen_id, es_originada_por_reprogramacion "
        f"FROM wh.fact_cita WHERE cita_id = {nueva_id}"
    )
    assert orig == [("reprogramada", 2, None)], orig
    assert nueva == [("reservada", 1, orig_id, 1)], nueva
