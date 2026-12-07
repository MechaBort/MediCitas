-- Tabla de hechos del warehouse (Etapa 5). Mismas reglas que 10_dimensiones.sql.
--
-- Grano: una cita identificada dentro de una clínica, (clinica_id, cita_id), como snapshot acumulativo.
-- La fila se reemplaza cuando llega una versión mayor de la cita, así que siempre muestra su último estado.
-- Partición: mes_atencion, el mes LOCAL de la atención (YYYY-MM). Debe ser la última columna.

CREATE TABLE IF NOT EXISTS ${base}.fact_cita (
    clinica_id             INT       COMMENT 'Id de la clínica en el OLTP. Junto con cita_id forma el grano del hecho',
    cita_id                BIGINT    COMMENT 'Id de la cita en el OLTP (agenda.appointments.appointment_id)',
    profesional_id         INT       COMMENT 'Id del profesional en el OLTP',
    servicio_id            INT       COMMENT 'Id del servicio en el OLTP',
    clinica_sk             BIGINT    COMMENT 'Referencia a dim_clinica',
    servicio_sk            BIGINT    COMMENT 'Referencia a dim_servicio',
    profesional_sk         BIGINT    COMMENT 'Referencia a dim_profesional: la versión vigente cuando se creó la cita',
    fecha_atencion_sk      INT       COMMENT 'Referencia a dim_fecha en el rol de fecha de atención (local, yyyymmdd)',
    fecha_creacion_sk      INT       COMMENT 'Referencia a dim_fecha en el rol de fecha de creación (local, yyyymmdd)',
    estado_sk              SMALLINT  COMMENT 'Referencia a dim_estado',
    estado                 STRING    COMMENT 'Último estado confirmado de la cita',
    es_reservada           TINYINT   COMMENT '1 si el estado es reservada, si no 0. Sumable',
    es_atendida            TINYINT   COMMENT '1 si el estado es atendida, si no 0. Sumable',
    es_ausente             TINYINT   COMMENT '1 si el paciente no se presentó, si no 0. Sumable',
    es_cancelada           TINYINT   COMMENT '1 si la cita se canceló, si no 0. Sumable',
    es_reprogramada        TINYINT   COMMENT '1 si la cita se reprogramó (la nueva es otra fila), si no 0. Sumable',
    atencion_inicio_utc    TIMESTAMP COMMENT 'Inicio de la atención, en UTC',
    atencion_fin_utc       TIMESTAMP COMMENT 'Fin de la atención, en UTC',
    atencion_inicio_local  TIMESTAMP COMMENT 'Inicio de la atención en la hora local de la clínica',
    fecha_atencion         DATE      COMMENT 'Fecha local de la atención',
    creada_en_utc          TIMESTAMP COMMENT 'Momento en que se reservó la cita, en UTC. Es el instante de negocio del SCD2',
    fecha_creacion         DATE      COMMENT 'Fecha local de la reserva',
    cancelada_en_utc       TIMESTAMP COMMENT 'Momento de la cancelación, en UTC. Nulo si no se canceló',
    cita_origen_id         BIGINT    COMMENT 'Cita que se reprogramó para crear esta. Nulo si no viene de una reprogramación',
    es_originada_por_reprogramacion TINYINT COMMENT '1 si la cita nació de una reprogramación, si no 0',
    anticipacion_horas     DOUBLE    COMMENT 'Medida: horas entre la reserva y el inicio de la atención',
    version_aplicada       BIGINT    COMMENT 'Versión de la cita en el OLTP que produjo esta fila. Solo la reemplaza una versión mayor',
    hash_contenido         STRING    COMMENT 'Hash del contenido de la versión. Desempata dos lotes con la misma versión',
    lote_aplicado          BIGINT    COMMENT 'Lote crudo del que salió esta fila (ctl.lote)',
    mes_atencion           STRING    COMMENT 'Partición: mes local de la atención, con formato YYYY-MM'
)
USING parquet
PARTITIONED BY (mes_atencion)
COMMENT 'Hecho cita: una fila por cita y clínica, con su último estado (snapshot acumulativo)'
LOCATION '${ubicacion}/fact_cita';
