-- =============================================================================
-- Conjunto de control, fase 2 (Etapa 10). Se ejecuta como mc_owner después de la carga inicial de la fase 1.
--
-- 1. A1 (90001) suma la especialidad Control Cardiología el 2025-02-15T12:00Z (fechas explícitas en el INSERT: el
--    trigger de updated_at es solo BEFORE UPDATE). Abre su segunda versión SCD2 en ese instante.
-- 2. Citas de A1 creadas antes (900109) y después (900110) de ese instante. 900111, cargada en la fase 1 con la única
--    versión que había, se creó el 2025-03-01: queda reasociada a la versión nueva (reasociación tardía).
-- 3. Desenlaces y cancelaciones de citas que en la fase 1 quedaron reservadas.
-- =============================================================================
\set ON_ERROR_STOP on
SET search_path = admin, agenda, clinical;
BEGIN;

INSERT INTO specialties_per_professionals (professional_id, specialty_id, created_at, updated_at, updated_by)
SELECT 90001, specialty_id, '2025-02-15 12:00Z', '2025-02-15 12:00Z', 1
  FROM specialties WHERE specialty_name = 'Control Cardiología';

INSERT INTO appointments (appointment_id, clinic_id, patient_id, professional_id, service_id, period, created_at,
                          updated_at, updated_by)
OVERRIDING SYSTEM VALUE VALUES
    -- 2025-02-14 09:00-06 = 15:00Z, antes del cambio: versión 1 (solo Control Medicina). Queda reservada.
    (900109, 9001, 9101, 90001, 9101, tstzrange('2025-02-20 09:00-06', NULL), '2025-02-14 09:00-06', '2025-02-14 09:00-06', 1),
    -- 2025-02-16 10:00-06 = 16:00Z, después del cambio: versión 2.
    (900110, 9001, 9102, 90001, 9101, tstzrange('2025-02-20 10:00-06', NULL), '2025-02-16 10:00-06', '2025-02-16 10:00-06', 1),
    (900209, 9002, 9201, 90003, 9201, tstzrange('2025-03-12 08:00-05', NULL), '2025-03-10 08:00-05', '2025-03-10 08:00-05', 1);

UPDATE appointments SET appointment_status_id = 2 WHERE appointment_id IN (900107, 900110, 900207);
UPDATE appointments SET appointment_status_id = 3 WHERE appointment_id = 900204;
UPDATE appointments SET appointment_status_id = 4, cancel_reason = 'control', cancelled_by = professional_id,
       cancelled_at = '2025-02-11 15:00-06' WHERE appointment_id = 900108;
UPDATE appointments SET appointment_status_id = 4, cancel_reason = 'control', cancelled_by = professional_id,
       cancelled_at = '2025-03-11 08:00-05' WHERE appointment_id = 900209;

COMMIT;
