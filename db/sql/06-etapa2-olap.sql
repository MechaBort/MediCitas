-- =============================================================================
-- MediCitas · Etapa 2: contrato de extracción para la capa analítica (E2-1, E2-2, E2-10)
--
-- Agrega al OLTP lo mínimo para extraer citas por lotes sin huecos ni pérdidas:
--   1. version: contador por cita (1 al crearla, +1 en cada cambio). Resuelve el orden de las versiones en el ETL:
--      una versión vieja nunca revierte una más nueva (E2-5, E2-8).
--   2. change_seq: número global y único por cada cambio, tomado de una secuencia. Permite pedir "todo lo que cambió
--      después del último corte" sin depender de marcas de tiempo (updated_at = now() es el INICIO de la
--      transacción, y una transacción larga podría confirmar un cambio "en el pasado").
--   3. olap.registrar_corte(): fija un corte consistente con un bloqueo SHARE de milisegundos.
--   4. Esquema olap con vistas sin datos personales: lo único que ve la cuenta de extracción mc_olap_extract.
--
-- Es IDEMPOTENTE: lo ejecuta 00-init.sh en una instalación limpia (antes de que exista el rol de extracción) y el
-- servicio db-migrate en cada "docker compose up" (que crea el rol y vuelve a aplicar este archivo). Así también se
-- migra una base que ya tenía datos de la Etapa 1.
-- =============================================================================

SET search_path = admin, agenda, clinical, public;

BEGIN;

-- -----------------------------------------------------------------------------
-- 1 y 2. Versión por cita y secuencia global de cambios
-- -----------------------------------------------------------------------------

-- CACHE 1 (el valor por defecto, explícito a propósito): con caché, cada sesión reservaría bloques de valores y dos
-- sesiones podrían entregar números fuera de orden respecto del momento en que piden el valor.
CREATE SEQUENCE IF NOT EXISTS agenda.appointments_change_seq AS BIGINT CACHE 1;

-- El DEFAULT volátil (nextval) rellena las filas existentes una por una al agregar la columna, SIN disparar
-- triggers: un UPDATE de relleno fallaría con MC002 en las citas en estado final. Después se quitan los DEFAULT:
-- el trigger es la única fuente de ambos valores.
ALTER TABLE agenda.appointments
    ADD COLUMN IF NOT EXISTS version    BIGINT NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS change_seq BIGINT NOT NULL DEFAULT nextval('agenda.appointments_change_seq');
ALTER TABLE agenda.appointments
    ALTER COLUMN version    DROP DEFAULT,
    ALTER COLUMN change_seq DROP DEFAULT;
ALTER SEQUENCE agenda.appointments_change_seq OWNED BY agenda.appointments.change_seq;

-- Único (dos cambios nunca comparten número) e indexado (el corte lee max(change_seq) y la extracción pide rangos).
CREATE UNIQUE INDEX IF NOT EXISTS ix_appointments_change_seq ON agenda.appointments (change_seq);

-- SECURITY DEFINER: corre como mc_owner, así los perfiles (mc_reception, ...) no necesitan permiso sobre la
-- secuencia. Siempre sobrescribe ambos valores: un INSERT o UPDATE no puede falsificar la versión ni el orden.
CREATE OR REPLACE FUNCTION agenda.appointments_olap_version() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, agenda AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        NEW.version := 1;
    ELSE
        NEW.version := OLD.version + 1;
    END IF;
    NEW.change_seq := nextval('agenda.appointments_change_seq');
    RETURN NEW;
END $$;

-- "40": corre después de las validaciones (10 período, 20 agenda, 30 estado). Un cambio rechazado no llega aquí,
-- y si la transacción aborta, el número que consumió simplemente queda sin usar (los huecos no importan).
CREATE OR REPLACE TRIGGER trg_appointments_40_olap_version
    BEFORE INSERT OR UPDATE ON agenda.appointments
    FOR EACH ROW EXECUTE FUNCTION agenda.appointments_olap_version();

-- -----------------------------------------------------------------------------
-- Cambios de especialidad de un profesional (dimensión SCD2 de la Etapa 7)
-- -----------------------------------------------------------------------------

-- Agregar o desactivar una especialidad deja huella en specialties_per_professionals (created_at / updated_at). Un
-- borrado físico (mc_clinic_admin tiene DELETE) no deja nada: este trigger marca al profesional como modificado.
CREATE OR REPLACE FUNCTION admin.specialties_per_professionals_touch() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, admin AS $$
BEGIN
    -- El UPDATE no cambia datos: lo hace para que trg_set_updated_at ponga updated_at = now().
    UPDATE admin.professionals SET updated_by = updated_by WHERE user_id = OLD.professional_id;
    RETURN NULL;
END $$;

CREATE OR REPLACE TRIGGER trg_spp_40_touch_professional
    AFTER DELETE ON admin.specialties_per_professionals
    FOR EACH ROW EXECUTE FUNCTION admin.specialties_per_professionals_touch();

-- -----------------------------------------------------------------------------
-- 3 y 4. Esquema olap: contrato de extracción
-- -----------------------------------------------------------------------------

CREATE SCHEMA IF NOT EXISTS olap;

-- Las vistas leen las tablas con los permisos de su dueño (mc_owner): la cuenta de extracción solo recibe SELECT
-- sobre ellas, nunca sobre las tablas. Ninguna filtra por "activo": el ETL necesita ver también las bajas lógicas.
-- Sin datos personales: ni paciente, ni motivo de consulta, ni motivo de cancelación, ni licencia, ni contactos.

CREATE OR REPLACE VIEW olap.v_citas AS
SELECT a.clinic_id            AS clinica_id,
       a.appointment_id       AS cita_id,
       a.professional_id      AS profesional_id,
       a.service_id           AS servicio_id,
       st.status_name         AS estado,
       lower(a.period)        AS atencion_inicio,
       upper(a.period)        AS atencion_fin,
       a.created_at           AS creada_en,
       a.cancelled_at         AS cancelada_en,
       a.rescheduled_from_id  AS cita_origen_id,
       a.updated_at           AS actualizada_en,
       a.version,
       a.change_seq
  FROM agenda.appointments a
  JOIN agenda.appointment_statuses st ON st.appointment_status_id = a.appointment_status_id;

CREATE OR REPLACE VIEW olap.v_clinicas AS
SELECT c.clinic_id   AS clinica_id,
       c.clinic_code AS codigo,
       c.clinic_name AS nombre,
       c.time_zone   AS zona_horaria,
       c.is_active   AS activa,
       c.updated_at  AS actualizada_en
  FROM admin.clinics c;

CREATE OR REPLACE VIEW olap.v_profesionales AS
SELECT p.user_id                                AS profesional_id,
       u.clinic_id                              AS clinica_id,
       u.name || ' ' || u.last_name             AS nombre_mostrado,
       coalesce(esp.especialidades, '')         AS especialidades,
       (p.is_active AND u.is_active)            AS activo,
       greatest(u.updated_at, p.updated_at, esp.cambio_en) AS cambio_en
  FROM admin.professionals p
  JOIN admin.users u ON u.user_id = p.user_id
  LEFT JOIN LATERAL (
        SELECT string_agg(sp.specialty_name, ', ' ORDER BY sp.specialty_name)
                   FILTER (WHERE spp.is_active)                   AS especialidades,
               max(greatest(spp.created_at, spp.updated_at))      AS cambio_en
          FROM admin.specialties_per_professionals spp
          JOIN admin.specialties sp ON sp.specialty_id = spp.specialty_id
         WHERE spp.professional_id = p.user_id
       ) esp ON true;

CREATE OR REPLACE VIEW olap.v_servicios AS
SELECT s.service_id       AS servicio_id,
       s.clinic_id        AS clinica_id,
       s.service_name     AS nombre,
       s.duration_minutes AS duracion_min,
       s.specialty_id     AS especialidad_id,
       sp.specialty_name  AS especialidad,
       s.is_active        AS activo,
       s.updated_at       AS actualizada_en
  FROM admin.services s
  JOIN admin.specialties sp ON sp.specialty_id = s.specialty_id;

-- Corte consistente (E2-2). LOCK ... IN SHARE MODE espera a que confirmen o aborten todas las transacciones que
-- están escribiendo citas (tienen ROW EXCLUSIVE, incompatible con SHARE) e impide que empiecen otras mientras dura.
-- Con el bloqueo tomado, todo change_seq <= max(change_seq) ya está confirmado, y todo cambio posterior recibirá
-- un número mayor: no hay huecos por confirmaciones tardías ni empates. El bloqueo se libera al terminar la
-- transacción del que llama, que debe confirmar enseguida: la pausa de las escrituras dura milisegundos.
--   - SECURITY DEFINER: mc_olap_extract no tiene permiso de escritura (necesario para pedir el modo SHARE).
--   - lock_timeout como cláusula de la función: si un escritor tarda más de 5 s, el corte falla (y se reintenta)
--     en lugar de dejar las reservas en cola indefinidamente. No afecta al resto de la sesión.
--   - Exige READ COMMITTED: allí cada sentencia toma una instantánea nueva, así el SELECT posterior al LOCK ve lo
--     que confirmaron los escritores que se esperaron. En REPEATABLE READ la instantánea podría ser anterior al
--     bloqueo y el corte sería incorrecto.
CREATE OR REPLACE FUNCTION olap.registrar_corte(OUT hasta_change_seq BIGINT, OUT corte_en TIMESTAMPTZ)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog
SET lock_timeout = '5s' AS $$
BEGIN
    IF current_setting('transaction_isolation') <> 'read committed' THEN
        RAISE EXCEPTION 'olap.registrar_corte() debe llamarse en READ COMMITTED (actual: %)',
                        current_setting('transaction_isolation')
              USING ERRCODE = '25001';
    END IF;
    LOCK TABLE agenda.appointments IN SHARE MODE;
    SELECT coalesce(max(a.change_seq), 0) INTO hasta_change_seq FROM agenda.appointments a;
    corte_en := clock_timestamp();
END $$;

-- Las funciones nacen ejecutables por PUBLIC (ver 02-grants.sql): cualquier servicio podría bloquear las citas.
REVOKE EXECUTE ON FUNCTION olap.registrar_corte(),
                           agenda.appointments_olap_version(),
                           admin.specialties_per_professionals_touch()
   FROM PUBLIC;

-- Permisos de la cuenta de extracción. El rol lo crea db/migrate/etapa2.sh (crear roles exige superusuario); en la
-- primera pasada de una instalación limpia todavía no existe y este bloque no hace nada.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mc_olap_extract') THEN
        EXECUTE format('GRANT CONNECT ON DATABASE %I TO mc_olap_extract', current_database());
        GRANT USAGE ON SCHEMA olap TO mc_olap_extract;
        GRANT SELECT ON olap.v_citas, olap.v_clinicas, olap.v_profesionales, olap.v_servicios TO mc_olap_extract;
        GRANT EXECUTE ON FUNCTION olap.registrar_corte() TO mc_olap_extract;
    END IF;
END $$;

-- -----------------------------------------------------------------------------
-- Diccionario de datos (COMMENT ON, como en 05-comments.sql)
-- -----------------------------------------------------------------------------

COMMENT ON COLUMN agenda.appointments.version IS
    'Etapa 2: versión de la cita; 1 al crearla y +1 en cada cambio (la asigna trg_appointments_40_olap_version). El ETL aplica solo versiones mayores a la ya cargada.';
COMMENT ON COLUMN agenda.appointments.change_seq IS
    'Etapa 2: número global y único del último cambio de la cita (secuencia appointments_change_seq). La extracción incremental pide los cambios con change_seq mayor al último corte.';
COMMENT ON SEQUENCE agenda.appointments_change_seq IS
    'Etapa 2: numeración global de los cambios de citas. CACHE 1 para que los números no salgan fuera de orden entre sesiones.';
COMMENT ON INDEX agenda.ix_appointments_change_seq IS
    'Etapa 2: unicidad de change_seq; acelera el corte (max) y la lectura por rango de la extracción incremental.';
COMMENT ON TRIGGER trg_appointments_40_olap_version ON agenda.appointments IS
    'Etapa 2: asigna version y change_seq en cada INSERT y UPDATE, sobrescribiendo lo que envíe el cliente.';
COMMENT ON TRIGGER trg_spp_40_touch_professional ON admin.specialties_per_professionals IS
    'Etapa 2: al borrar una especialidad de un profesional, actualiza professionals.updated_at para que la extracción detecte el cambio.';
COMMENT ON SCHEMA olap IS
    'Etapa 2: contrato de extracción para la capa analítica. Vistas sin datos personales y el corte consistente; es lo único que puede leer mc_olap_extract.';
COMMENT ON VIEW olap.v_citas IS
    'Etapa 2: citas para el ETL, sin paciente, motivo de consulta ni motivo de cancelación. Incluye todas (también canceladas y reprogramadas).';
COMMENT ON VIEW olap.v_clinicas IS
    'Etapa 2: clínicas con su zona horaria, que define el día y el mes locales de cada cita.';
COMMENT ON VIEW olap.v_profesionales IS
    'Etapa 2: profesionales con sus especialidades activas (lista ordenada) y cambio_en, el último cambio observado; base de la dimensión SCD2.';
COMMENT ON VIEW olap.v_servicios IS
    'Etapa 2: servicios con su especialidad.';
COMMENT ON FUNCTION olap.registrar_corte() IS
    'Etapa 2: corte consistente de la extracción. Bloquea las escrituras de citas (SHARE, máximo 5 s de espera) y devuelve el mayor change_seq confirmado. Llamar en READ COMMITTED y confirmar enseguida.';

COMMIT;
