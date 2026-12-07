-- Vista de consumo de las citas (Etapa 8): el hecho con sus dimensiones, sin claves sustitutas. La leen Superset y los
-- indicadores. ${wh} es la base del warehouse (wh o wh_perf). Solo el SELECT: catalogo.py arma el CREATE VIEW.
--
-- El profesional aparece de dos formas (ver docs/etapa2/scd2.md):
--   - profesional_id y profesional_nombre, de la versión ACTUAL: los desgloses no se parten cuando el perfil cambia;
--   - especialidades_al_crear, de la versión HISTÓRICA a la que apunta el hecho: las que tenía al reservarse la cita.
-- Los joins son internos: validar_staging garantiza que toda SK del hecho existe en su dimensión.
SELECT
    c.codigo                          AS clinica_codigo,
    c.nombre                          AS clinica_nombre,
    f.cita_id,
    f.mes_atencion,
    f.fecha_atencion,
    f.atencion_inicio_local,
    f.fecha_creacion,
    f.estado,
    f.es_reservada,
    f.es_atendida,
    f.es_ausente,
    f.es_cancelada,
    f.es_reprogramada,
    f.es_originada_por_reprogramacion,
    f.anticipacion_horas,
    actual.profesional_id,
    actual.nombre_mostrado            AS profesional_nombre,
    historica.especialidades          AS especialidades_al_crear,
    s.servicio_id,
    s.nombre                          AS servicio_nombre,
    s.especialidad                    AS servicio_especialidad
FROM ${wh}.fact_cita f
JOIN ${wh}.dim_clinica c            ON c.clinica_sk = f.clinica_sk
JOIN ${wh}.dim_servicio s           ON s.servicio_sk = f.servicio_sk
JOIN ${wh}.dim_profesional historica ON historica.profesional_sk = f.profesional_sk
JOIN ${wh}.dim_profesional actual   ON actual.profesional_id = historica.profesional_id AND actual.es_actual
