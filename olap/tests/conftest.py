"""Fixtures comunes de las pruebas de la Etapa 2.

Conexiones al OLTP con cada rol real:
  - mc_owner: solo para PREPARAR y VERIFICAR datos (como tests/integration/db.js de la Etapa 1).
  - mc_olap_extract: la cuenta de extracción, para probar el contrato con sus permisos reales.
  - mc_agenda_svc: un servicio de la Etapa 1, para comprobar lo que NO puede hacer.
"""

from __future__ import annotations

import os
import random
from collections.abc import Iterator
from dataclasses import dataclass

import psycopg
import pytest

OWNER_DSN = os.environ.get("OLTP_OWNER_DSN", "postgresql://mc_owner:mc_owner_dev@localhost:5432/medicitas")
EXTRACT_DSN = os.environ.get(
    "OLTP_EXTRACT_DSN", "postgresql://mc_olap_extract:mc_olap_extract_dev@localhost:5432/medicitas"
)
AGENDA_SVC_DSN = os.environ.get(
    "OLTP_AGENDA_SVC_DSN", "postgresql://mc_agenda_svc:mc_agenda_svc_dev@localhost:5432/medicitas"
)


@pytest.fixture
def owner() -> Iterator[psycopg.Connection]:
    with psycopg.connect(OWNER_DSN, autocommit=True) as conexion:
        yield conexion


@pytest.fixture
def extractor() -> Iterator[psycopg.Connection]:
    with psycopg.connect(EXTRACT_DSN, autocommit=True) as conexion:
        yield conexion


@pytest.fixture
def agenda_svc() -> Iterator[psycopg.Connection]:
    with psycopg.connect(AGENDA_SVC_DSN, autocommit=True) as conexion:
        yield conexion


@dataclass(frozen=True)
class Cita:
    cita_id: int
    clinica_id: int
    profesional_id: int
    servicio_id: int
    paciente_id: int


def crear_cita(conexion: psycopg.Connection, clinica_id: int = 1) -> Cita:
    """Crea una cita reservada en un día futuro libre del profesional, con su bloque de horario.

    El día se elige entre 2 y 24 meses adelante (no a 100 años como en la Etapa 1), para que las citas de prueba
    caigan en periodos razonables cuando el ETL las cargue. Lo registra el usuario Sistema (user_id 1).
    """
    profesional_id, servicio_id = conexion.execute(
        """SELECT spp.professional_id, spp.service_id
             FROM services_per_professionals spp
             JOIN services s ON s.service_id = spp.service_id AND s.is_active
             JOIN users u ON u.user_id = spp.professional_id AND u.is_active
             JOIN professionals p ON p.user_id = u.user_id AND p.is_active
            WHERE spp.clinic_id = %s AND spp.is_active
            ORDER BY random() LIMIT 1""",
        (clinica_id,),
    ).fetchone()
    paciente_id = conexion.execute(
        "SELECT patient_id FROM patients WHERE clinic_id = %s AND is_active ORDER BY random() LIMIT 1", (clinica_id,)
    ).fetchone()[0]
    fila = conexion.execute(
        """SELECT d::date FROM (SELECT current_date + 60 + (random() * 660)::int AS d FROM generate_series(1, 50)) c
            WHERE NOT EXISTS (SELECT 1 FROM professional_schedules s
                               WHERE s.professional_id = %s
                                 AND s.period && tstzrange((d - 1)::timestamptz, (d + 2)::timestamptz))
            LIMIT 1""",
        (profesional_id,),
    ).fetchone()
    assert fila, "no se encontró un día libre para la prueba"
    dia = fila[0]
    with conexion.transaction():
        conexion.execute(
            """INSERT INTO professional_schedules (clinic_id, professional_id, period, updated_by)
               SELECT %s, %s, tstzrange((%s::date + time '08:00') AT TIME ZONE time_zone,
                                        (%s::date + time '12:00') AT TIME ZONE time_zone), 1
                 FROM clinics WHERE clinic_id = %s""",
            (clinica_id, profesional_id, dia, dia, clinica_id),
        )
        hora = random.choice(["08:00", "09:00", "10:00", "11:00"])
        cita_id = conexion.execute(
            """INSERT INTO appointments (clinic_id, patient_id, professional_id, service_id, period, updated_by)
               SELECT %s, %s, %s, %s, tstzrange((%s::date + %s::time) AT TIME ZONE time_zone, NULL), 1
                 FROM clinics WHERE clinic_id = %s
               RETURNING appointment_id""",
            (clinica_id, paciente_id, profesional_id, servicio_id, dia, hora, clinica_id),
        ).fetchone()[0]
    return Cita(cita_id, clinica_id, profesional_id, servicio_id, paciente_id)


@pytest.fixture
def cita(owner: psycopg.Connection) -> Cita:
    return crear_cita(owner)
