"""Contrato de extracción del OLTP (Etapa 2): versión por cita, secuencia global, corte consistente y cuenta mínima.

Requiere la pila levantada (db y db-migrate). Ejecutar con:
    docker compose --profile test run --rm olap-tests tests/integracion/test_contrato_oltp.py
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import psycopg
import pytest
from psycopg import errors

from tests.conftest import EXTRACT_DSN, OWNER_DSN, Cita, crear_cita

CONTRATO = {
    "v_citas": [
        "clinica_id", "cita_id", "profesional_id", "servicio_id", "estado", "atencion_inicio", "atencion_fin",
        "creada_en", "cancelada_en", "cita_origen_id", "actualizada_en", "version", "change_seq",
    ],
    "v_clinicas": ["clinica_id", "codigo", "nombre", "zona_horaria", "activa", "actualizada_en"],
    "v_profesionales": ["profesional_id", "clinica_id", "nombre_mostrado", "especialidades", "activo", "cambio_en"],
    "v_servicios": [
        "servicio_id", "clinica_id", "nombre", "duracion_min", "especialidad_id", "especialidad", "activo",
        "actualizada_en",
    ],
}
# Columnas con datos personales o texto libre que nunca deben salir del OLTP hacia la capa analítica.
PROHIBIDAS = {
    "patient_id", "paciente_id", "identification", "identificacion", "birth_date", "appointment_description",
    "description", "cancel_reason", "motivo_cancelacion", "cancelled_by", "license_number", "contact_value",
    "note_text", "keycloak_sub",
}
SQL_06 = Path("/opt/medicitas/sql/06-etapa2-olap.sql")


def corte(conexion: psycopg.Connection) -> int:
    return conexion.execute("SELECT hasta_change_seq FROM olap.registrar_corte()").fetchone()[0]


def version_y_seq(conexion: psycopg.Connection, cita_id: int) -> tuple[int, int]:
    return conexion.execute(
        "SELECT version, change_seq FROM appointments WHERE appointment_id = %s", (cita_id,)
    ).fetchone()


def admin_de_clinica(conexion: psycopg.Connection, clinica_id: int) -> int:
    return conexion.execute(
        "SELECT user_id FROM users WHERE clinic_id = %s AND role_id = 2 AND is_active ORDER BY user_id LIMIT 1",
        (clinica_id,),
    ).fetchone()[0]


# --- Versión y secuencia --------------------------------------------------------------------------------------


@pytest.mark.req("E2-1")
def test_backfill_cada_cita_tiene_version_y_change_seq_unico(owner):
    total, distintos, sin_version = owner.execute(
        "SELECT count(*), count(DISTINCT change_seq), count(*) FILTER (WHERE version < 1) FROM appointments"
    ).fetchone()
    assert total > 0
    assert distintos == total
    assert sin_version == 0


@pytest.mark.req("E2-1")
def test_version_incrementa_y_change_seq_crece(owner, cita: Cita):
    v1, s1 = version_y_seq(owner, cita.cita_id)
    assert v1 == 1
    owner.execute(
        """UPDATE appointments SET appointment_status_id = 4, cancel_reason = 'prueba etapa 2',
                  cancelled_by = %s, cancelled_at = now(), updated_by = 1
            WHERE appointment_id = %s""",
        (admin_de_clinica(owner, cita.clinica_id), cita.cita_id),
    )
    v2, s2 = version_y_seq(owner, cita.cita_id)
    assert v2 == 2
    assert s2 > s1


@pytest.mark.req("E2-1")
def test_cliente_no_puede_falsificar_version(owner, cita: Cita):
    v1, s1 = version_y_seq(owner, cita.cita_id)
    owner.execute(
        "UPDATE appointments SET version = 99, change_seq = 1, updated_by = 1 WHERE appointment_id = %s",
        (cita.cita_id,),
    )
    v2, s2 = version_y_seq(owner, cita.cita_id)
    assert v2 == v1 + 1
    assert s2 > s1


@pytest.mark.req("E2-1", "E2-8")
def test_reprogramacion_genera_dos_cambios(owner, extractor, cita: Cita):
    previo = corte(extractor)
    with owner.transaction():
        owner.execute(
            "UPDATE appointments SET appointment_status_id = 5, updated_by = 1 WHERE appointment_id = %s",
            (cita.cita_id,),
        )
        # La nueva puede ocupar el mismo horario: la original ya no está reservada (las restricciones de solape
        # solo aplican a citas en estado reservada).
        nueva_id = owner.execute(
            """INSERT INTO appointments (clinic_id, patient_id, professional_id, service_id, period, updated_by,
                                         rescheduled_from_id)
               SELECT clinic_id, patient_id, professional_id, service_id, tstzrange(lower(period), NULL), 1,
                      appointment_id
                 FROM appointments WHERE appointment_id = %s
               RETURNING appointment_id""",
            (cita.cita_id,),
        ).fetchone()[0]
    filas = {
        f[0]: f[1:]
        for f in extractor.execute(
            "SELECT cita_id, estado, version, cita_origen_id, change_seq FROM olap.v_citas WHERE cita_id IN (%s, %s)",
            (cita.cita_id, nueva_id),
        ).fetchall()
    }
    assert filas[cita.cita_id][:3] == ("reprogramada", 2, None)
    assert filas[nueva_id][:3] == ("reservada", 1, cita.cita_id)
    assert filas[cita.cita_id][3] > previo
    assert filas[nueva_id][3] > previo


# --- Corte consistente ----------------------------------------------------------------------------------------


@pytest.mark.req("E2-2", "CA4")
def test_corte_espera_escritor_en_curso(cita: Cita):
    """Un escritor con la transacción abierta hace esperar al corte; al confirmar, su cambio queda dentro del corte."""
    resultado: dict[str, int] = {}

    def cortar() -> None:
        with psycopg.connect(EXTRACT_DSN) as conexion:  # transacción READ COMMITTED (por defecto)
            resultado["corte"] = corte(conexion)

    with psycopg.connect(OWNER_DSN) as escritor:
        escritor.execute("UPDATE appointments SET updated_by = 1 WHERE appointment_id = %s", (cita.cita_id,))
        _, seq_escritor = version_y_seq(escritor, cita.cita_id)
        hilo = threading.Thread(target=cortar)
        hilo.start()
        hilo.join(timeout=1.5)
        assert hilo.is_alive(), "el corte debió esperar al escritor que no ha confirmado"
        escritor.commit()
    hilo.join(timeout=10)
    assert not hilo.is_alive()
    assert resultado["corte"] >= seq_escritor


@pytest.mark.req("E2-2", "CA4")
def test_corte_agota_lock_timeout_sin_efectos(owner, cita: Cita):
    """Si un escritor tarda más de 5 s, el corte falla limpio (se reintenta después) y no deja bloqueos."""
    with psycopg.connect(OWNER_DSN) as escritor:
        escritor.execute("UPDATE appointments SET updated_by = 1 WHERE appointment_id = %s", (cita.cita_id,))
        with psycopg.connect(EXTRACT_DSN) as extractor:
            inicio = time.monotonic()
            with pytest.raises(errors.LockNotAvailable):
                corte(extractor)
            assert time.monotonic() - inicio >= 4.5
            extractor.rollback()
            bloqueos = owner.execute(
                """SELECT count(*) FROM pg_locks l JOIN pg_stat_activity a ON a.pid = l.pid
                    WHERE a.usename = 'mc_olap_extract' AND l.relation = 'agenda.appointments'::regclass"""
            ).fetchone()[0]
            assert bloqueos == 0
        escritor.commit()  # la reserva en curso no se vio afectada


@pytest.mark.req("E2-2", "CA4")
def test_cambio_tras_corte_supera_el_corte(owner, extractor, cita: Cita):
    hasta = corte(extractor)
    owner.execute("UPDATE appointments SET updated_by = 1 WHERE appointment_id = %s", (cita.cita_id,))
    assert version_y_seq(owner, cita.cita_id)[1] > hasta


@pytest.mark.req("E2-2", "CA4")
def test_actualizacion_de_cita_antigua_es_capturada(owner, extractor):
    """El orden lo da change_seq, no el id: modificar la cita reservada más antigua igual queda después del corte."""
    antigua = owner.execute(
        "SELECT min(appointment_id) FROM appointments WHERE appointment_status_id = 1"
    ).fetchone()[0]
    assert antigua is not None
    hasta = corte(extractor)
    owner.execute("UPDATE appointments SET updated_by = 1 WHERE appointment_id = %s", (antigua,))
    assert version_y_seq(owner, antigua)[1] > hasta


@pytest.mark.req("E2-2")
def test_corte_exige_read_committed():
    with psycopg.connect(EXTRACT_DSN) as conexion:
        conexion.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        with pytest.raises(errors.ActiveSqlTransaction):
            corte(conexion)


# --- Permisos mínimos y privacidad ---------------------------------------------------------------------------


@pytest.mark.req("E2-10")
@pytest.mark.parametrize(
    "tabla",
    ["agenda.appointments", "admin.users", "admin.professionals", "clinical.patients",
     "clinical.patient_contacts", "clinical.clinical_notes"],
)
def test_cuenta_extraccion_no_lee_tablas(extractor, tabla):
    with pytest.raises(errors.InsufficientPrivilege):
        extractor.execute(f"SELECT 1 FROM {tabla} LIMIT 1")


@pytest.mark.req("E2-10")
def test_cuenta_extraccion_lee_el_contrato(extractor):
    for vista in CONTRATO:
        assert extractor.execute(f"SELECT count(*) FROM olap.{vista}").fetchone()[0] > 0


@pytest.mark.req("E2-10")
def test_servicios_no_pueden_ejecutar_corte(agenda_svc):
    with pytest.raises(errors.InsufficientPrivilege):
        agenda_svc.execute("SELECT * FROM olap.registrar_corte()")
    with agenda_svc.transaction():
        agenda_svc.execute("SET LOCAL ROLE mc_clinic_admin")
        with pytest.raises(errors.InsufficientPrivilege):
            with agenda_svc.transaction():
                agenda_svc.execute("SELECT * FROM olap.registrar_corte()")


@pytest.mark.req("E2-1", "E2-10")
def test_vistas_exponen_exactamente_el_contrato(owner):
    for vista, columnas in CONTRATO.items():
        reales = [
            f[0]
            for f in owner.execute(
                """SELECT column_name FROM information_schema.columns
                    WHERE table_schema = 'olap' AND table_name = %s ORDER BY ordinal_position""",
                (vista,),
            ).fetchall()
        ]
        assert reales == columnas, vista
        assert not PROHIBIDAS & set(reales), vista


# --- Cambios de especialidad (insumo de la dimensión SCD2) -----------------------------------------------------


@pytest.mark.req("SCD2")
def test_borrado_de_especialidad_mueve_cambio_en(owner, extractor):
    profesional_id, especialidad_id = owner.execute(
        """SELECT p.user_id, sp.specialty_id
             FROM professionals p CROSS JOIN specialties sp
            WHERE NOT EXISTS (SELECT 1 FROM specialties_per_professionals x
                               WHERE x.professional_id = p.user_id AND x.specialty_id = sp.specialty_id)
            ORDER BY random() LIMIT 1"""
    ).fetchone()
    owner.execute(
        "INSERT INTO specialties_per_professionals (professional_id, specialty_id, updated_by) VALUES (%s, %s, 1)",
        (profesional_id, especialidad_id),
    )
    consulta = "SELECT cambio_en FROM olap.v_profesionales WHERE profesional_id = %s"
    tras_alta = extractor.execute(consulta, (profesional_id,)).fetchone()[0]
    owner.execute(
        "DELETE FROM specialties_per_professionals WHERE professional_id = %s AND specialty_id = %s",
        (profesional_id, especialidad_id),
    )
    tras_baja = extractor.execute(consulta, (profesional_id,)).fetchone()[0]
    assert tras_baja > tras_alta


# --- Migración ------------------------------------------------------------------------------------------------


@pytest.mark.req("E2-11")
def test_migracion_idempotente(owner):
    """Aplicar 06 otra vez (como hace db-migrate en cada arranque) no falla ni altera versiones ni números."""
    estado = "SELECT count(*), max(change_seq), sum(version) FROM appointments"
    antes = owner.execute(estado).fetchone()
    owner.execute(SQL_06.read_text(encoding="utf-8"))
    assert owner.execute(estado).fetchone() == antes
