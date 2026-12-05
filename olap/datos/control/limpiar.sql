-- =============================================================================
-- Conjunto de control: borra del OLTP todo lo de las clínicas CTRL-* (Etapa 10). Lo corre control.sh antes de la
-- fase 1, para que el conjunto se pueda repetir desde cero. Las especialidades Control * son globales y se quedan.
-- Se ejecuta como mc_owner. Orden: de las tablas que referencian hacia las referenciadas.
-- =============================================================================
\set ON_ERROR_STOP on
SET search_path = admin, agenda, clinical;
BEGIN;
DELETE FROM appointments                  WHERE clinic_id BETWEEN 9001 AND 9003;
DELETE FROM professional_schedules        WHERE clinic_id BETWEEN 9001 AND 9003;
DELETE FROM blockades                     WHERE clinic_id BETWEEN 9001 AND 9003;
DELETE FROM services_per_professionals    WHERE clinic_id BETWEEN 9001 AND 9003;
DELETE FROM specialties_per_professionals WHERE professional_id BETWEEN 90001 AND 90006;
DELETE FROM services                      WHERE clinic_id BETWEEN 9001 AND 9003;
DELETE FROM patients                      WHERE clinic_id BETWEEN 9001 AND 9003;
DELETE FROM professionals                 WHERE user_id BETWEEN 90001 AND 90006;
DELETE FROM users                         WHERE user_id BETWEEN 90001 AND 90006;
DELETE FROM clinics                       WHERE clinic_id BETWEEN 9001 AND 9003;
COMMIT;
