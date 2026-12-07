-- =============================================================================
-- Conjunto de control, fase 1 (Etapa 10). Se ejecuta como mc_owner: scripts/etapa2/control.sh.
--
-- Tres clínicas CTRL-*, seis profesionales y citas de enero a marzo de 2025 con fechas absolutas. Los ids son fijos
-- (OVERRIDING SYSTEM VALUE) para que los lotes armados a mano (lote-anomalias, lote-dimension-tardia) puedan
-- nombrar citas reales. Todo lo que el ETL lee lleva fecha explícita: created_at y updated_at al insertar (el trigger
-- de updated_at es solo BEFORE UPDATE) y cancelled_at al cancelar.
--
-- Cada cita, su estado final y su anticipación están en docs/etapa2/datos-control.md, de donde salen a mano los
-- esperados de esperados.yaml. Horas locales: CTRL-A y CTRL-C en Costa Rica (UTC-6), CTRL-B en Bogotá (UTC-5).
-- =============================================================================
\set ON_ERROR_STOP on
SET search_path = admin, agenda, clinical;
BEGIN;

-- --- Clínicas, especialidades y servicios ---------------------------------------------------------------------
INSERT INTO clinics (clinic_id, clinic_code, clinic_name, time_zone, created_at, updated_at, updated_by)
OVERRIDING SYSTEM VALUE VALUES
    (9001, 'CTRL-A', 'Control A', 'America/Costa_Rica', '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1),
    (9002, 'CTRL-B', 'Control B', 'America/Bogota',     '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1),
    (9003, 'CTRL-C', 'Control C', 'America/Costa_Rica', '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1);

INSERT INTO specialties (specialty_name)
VALUES ('Control Medicina'), ('Control Pediatría'), ('Control Cardiología')
ON CONFLICT (specialty_name) DO NOTHING;

INSERT INTO services (service_id, clinic_id, service_name, duration_minutes, specialty_id, created_at, updated_at,
                      updated_by)
OVERRIDING SYSTEM VALUE
SELECT v.service_id, v.clinic_id, v.service_name, 30, sp.specialty_id, '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1
  FROM (VALUES (9101, 9001, 'Consulta general',    'Control Medicina'),
               (9102, 9001, 'Consulta pediátrica', 'Control Pediatría'),
               (9201, 9002, 'Consulta general',    'Control Medicina'),
               (9202, 9002, 'Electrocardiograma',  'Control Cardiología'),
               (9301, 9003, 'Consulta general',    'Control Medicina'),
               (9302, 9003, 'Consulta pediátrica', 'Control Pediatría')) v(service_id, clinic_id, service_name, especialidad)
  JOIN specialties sp ON sp.specialty_name = v.especialidad;

-- --- Profesionales (usuario con rol 4) -------------------------------------------------------------------------
-- created_at y updated_at en 2024-12-01: el cambio de especialidad de la fase 2 (2025-02-15T12:00Z) es entonces el
-- cambio más reciente del profesional, y abre su versión SCD2 en ese instante.
INSERT INTO users (user_id, keycloak_sub, clinic_id, role_id, name, last_name, created_at, updated_at, updated_by)
OVERRIDING SYSTEM VALUE VALUES
    (90001, gen_random_uuid(), 9001, 4, 'Ana',    'Control A1', '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1),
    (90002, gen_random_uuid(), 9001, 4, 'Bruno',  'Control A2', '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1),
    (90003, gen_random_uuid(), 9002, 4, 'Carla',  'Control B1', '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1),
    (90004, gen_random_uuid(), 9002, 4, 'Diego',  'Control B2', '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1),
    (90005, gen_random_uuid(), 9003, 4, 'Elena',  'Control C1', '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1),
    (90006, gen_random_uuid(), 9003, 4, 'Fabián', 'Control C2', '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1);

INSERT INTO professionals (user_id, license_number, created_at, updated_at, updated_by)
SELECT user_id, 'CTRL-' || user_id, '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1
  FROM users WHERE user_id BETWEEN 90001 AND 90006;

INSERT INTO specialties_per_professionals (professional_id, specialty_id, created_at, updated_at, updated_by)
SELECT v.profesional, sp.specialty_id, '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1
  FROM (VALUES (90001, 'Control Medicina'), (90002, 'Control Pediatría'), (90003, 'Control Medicina'),
               (90004, 'Control Cardiología'), (90005, 'Control Medicina'), (90006, 'Control Pediatría'))
       v(profesional, especialidad)
  JOIN specialties sp ON sp.specialty_name = v.especialidad;

-- A1 atiende los dos servicios de CTRL-A: así el desglose por servicio no es igual al desglose por profesional.
INSERT INTO services_per_professionals (clinic_id, professional_id, service_id, created_at, updated_at, updated_by)
VALUES (9001, 90001, 9101, '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1),
       (9001, 90001, 9102, '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1),
       (9001, 90002, 9102, '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1),
       (9002, 90003, 9201, '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1),
       (9002, 90004, 9202, '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1),
       (9003, 90005, 9301, '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1),
       (9003, 90006, 9302, '2024-12-01 00:00Z', '2024-12-01 00:00Z', 1);

-- Un bloque de horario por profesional que cubre todo el trimestre (I3 exige que la cita caiga dentro).
INSERT INTO professional_schedules (clinic_id, professional_id, period, updated_by)
SELECT u.clinic_id, u.user_id, tstzrange('2025-01-01 00:00Z', '2025-04-02 00:00Z'), 1
  FROM users u WHERE u.user_id BETWEEN 90001 AND 90006;

-- --- Pacientes (datos ficticios; nunca llegan a la capa analítica) ------------------------------------------
INSERT INTO patients (patient_id, clinic_id, identification, name, last_name, birth_date, updated_by)
OVERRIDING SYSTEM VALUE VALUES
    (9101, 9001, 'CTRL-A-1', 'Paciente', 'Control A1', '1990-01-01', 1),
    (9102, 9001, 'CTRL-A-2', 'Paciente', 'Control A2', '1990-01-01', 1),
    (9201, 9002, 'CTRL-B-1', 'Paciente', 'Control B1', '1990-01-01', 1),
    (9202, 9002, 'CTRL-B-2', 'Paciente', 'Control B2', '1990-01-01', 1),
    (9301, 9003, 'CTRL-C-1', 'Paciente', 'Control C1', '1990-01-01', 1),
    (9302, 9003, 'CTRL-C-2', 'Paciente', 'Control C2', '1990-01-01', 1);

-- --- Citas -----------------------------------------------------------------------------------------------------
-- Todas nacen reservadas (RF13); los estados se ponen después con UPDATE, como lo haría la API.
-- Columnas: id, clínica, paciente, profesional, servicio, inicio (hora local con su desfase), creada.
CREATE TEMP TABLE citas_fase1 (id, clinica, paciente, profesional, servicio, inicio, creada) AS VALUES
    -- CTRL-A, Costa Rica (-06)
    (900101, 9001, 9101, 90001, 9101, '2025-01-10 09:00-06'::timestamptz, '2025-01-08 09:00-06'::timestamptz),
    (900102, 9001, 9101, 90001, 9101, '2025-01-10 10:00-06', '2025-01-09 10:00-06'),
    (900103, 9001, 9102, 90001, 9102, '2025-01-15 09:00-06', '2025-01-12 09:00-06'),
    (900104, 9001, 9102, 90002, 9102, '2025-01-20 09:00-06', '2025-01-18 09:00-06'),
    (900106, 9001, 9101, 90002, 9102, '2025-01-25 09:00-06', '2025-01-24 21:00-06'),
    (900107, 9001, 9101, 90001, 9101, '2025-02-10 09:00-06', '2025-02-08 09:00-06'),
    (900108, 9001, 9102, 90002, 9102, '2025-02-12 09:00-06', '2025-02-11 09:00-06'),
    (900111, 9001, 9101, 90001, 9101, '2025-03-05 09:00-06', '2025-03-01 09:00-06'),
    (900112, 9001, 9102, 90002, 9102, '2025-03-05 09:00-06', '2025-03-04 09:00-06'),
    -- CTRL-B, Bogotá (-05). 900201 es el borde de mes: 23:30 local del 31 de enero = 04:30Z del 1 de febrero.
    (900201, 9002, 9201, 90003, 9201, '2025-01-31 23:30-05', '2025-01-30 23:30-05'),
    (900202, 9002, 9202, 90004, 9202, '2025-01-14 08:00-05', '2025-01-10 08:00-05'),
    (900203, 9002, 9201, 90004, 9202, '2025-01-14 09:00-05', '2025-01-13 21:00-05'),
    (900204, 9002, 9201, 90003, 9201, '2025-02-01 08:00-05', '2025-01-31 08:00-05'),
    (900205, 9002, 9202, 90003, 9201, '2025-02-03 08:00-05', '2025-01-30 08:00-05'),
    (900206, 9002, 9202, 90004, 9202, '2025-02-05 08:00-05', '2025-02-03 08:00-05'),
    (900208, 9002, 9201, 90003, 9201, '2025-03-10 08:00-05', '2025-03-09 08:00-05'),
    -- CTRL-C, Costa Rica (-06). Febrero queda vacío a propósito.
    (900301, 9003, 9301, 90005, 9301, '2025-01-08 09:00-06', '2025-01-07 09:00-06'),
    (900302, 9003, 9302, 90006, 9302, '2025-01-08 10:00-06', '2025-01-05 10:00-06'),
    (900303, 9003, 9302, 90006, 9302, '2025-03-03 09:00-06', '2025-03-01 09:00-06');

INSERT INTO appointments (appointment_id, clinic_id, patient_id, professional_id, service_id, period, created_at,
                          updated_at, updated_by)
OVERRIDING SYSTEM VALUE
SELECT id, clinica, paciente, profesional, servicio, tstzrange(inicio, NULL), creada, creada, 1
  FROM citas_fase1 ORDER BY id;

-- Desenlaces y cancelaciones (la fecha de cancelación es explícita: el ETL la lee).
UPDATE appointments SET appointment_status_id = 2 WHERE appointment_id IN (900101, 900106, 900201, 900203, 900208, 900301, 900302);
UPDATE appointments SET appointment_status_id = 3 WHERE appointment_id IN (900102, 900111, 900202);
UPDATE appointments SET appointment_status_id = 4, cancel_reason = 'control', cancelled_by = professional_id,
       cancelled_at = '2025-01-13 09:00-06' WHERE appointment_id = 900103;
UPDATE appointments SET appointment_status_id = 4, cancel_reason = 'control', cancelled_by = professional_id,
       cancelled_at = '2025-02-01 10:00-05' WHERE appointment_id = 900205;

-- Reprogramaciones (RF10): la original queda reprogramada y la nueva apunta a ella, con su propia fecha de creación.
UPDATE appointments SET appointment_status_id = 5 WHERE appointment_id IN (900104, 900206, 900303);
INSERT INTO appointments (appointment_id, clinic_id, patient_id, professional_id, service_id, period, created_at,
                          updated_at, updated_by, rescheduled_from_id)
OVERRIDING SYSTEM VALUE VALUES
    (900105, 9001, 9102, 90002, 9102, tstzrange('2025-01-22 09:00-06', NULL), '2025-01-19 09:00-06', '2025-01-19 09:00-06', 1, 900104),
    (900207, 9002, 9202, 90004, 9202, tstzrange('2025-02-06 08:00-05', NULL), '2025-02-04 08:00-05', '2025-02-04 08:00-05', 1, 900206),
    -- 900303 (C2, pediatría) se reprograma con C1 en consulta general: C2 queda en marzo solo con una reprogramada.
    (900304, 9003, 9302, 90005, 9301, tstzrange('2025-03-04 09:00-06', NULL), '2025-03-02 09:00-06', '2025-03-02 09:00-06', 1, 900303);
UPDATE appointments SET appointment_status_id = 2 WHERE appointment_id IN (900105, 900304);

COMMIT;
