-- Dimensiones del warehouse (Etapa 5). Lo ejecuta catalogo.crear() vía Thrift en cada arranque (olap-init).
--
-- Plantilla: ${base} es la base Hive (wh o wh_perf) y ${ubicacion} su carpeta con el esquema file:.
-- Reglas del archivo:
--   - Una sentencia por bloque, terminada en ";" al final de la línea.
--   - Los comentarios van sin apóstrofos ni punto y coma.
--   - Cada columna lleva COMMENT. De aquí salen catalogo.columnas() y el diccionario del warehouse.
-- Todas son tablas EXTERNAL (LOCATION explícita) en Parquet: borrar la tabla no borra los datos.

CREATE TABLE IF NOT EXISTS ${base}.dim_clinica (
    clinica_sk      BIGINT  COMMENT 'Clave sustituta determinista: xxhash64 de clinica_id',
    clinica_id      INT     COMMENT 'Id de la clínica en el OLTP (admin.clinics.clinic_id)',
    codigo          STRING  COMMENT 'Código de negocio de la clínica, por ejemplo CR-SJ-001. Lo usan las reglas RLS de Superset',
    nombre          STRING  COMMENT 'Nombre comercial de la clínica',
    zona_horaria    STRING  COMMENT 'Zona horaria IANA de la clínica. Con ella se calcula la fecha local de cada cita',
    activa          BOOLEAN COMMENT 'Si la clínica está activa en el OLTP. Una clínica inactiva no se borra del warehouse',
    es_inferido     BOOLEAN COMMENT 'true si es un miembro inferido: una cita la referenció antes de que llegara su fila real'
)
USING parquet
COMMENT 'Dimensión clínica (SCD tipo 1): una fila por clínica'
LOCATION '${ubicacion}/dim_clinica';

CREATE TABLE IF NOT EXISTS ${base}.dim_servicio (
    servicio_sk     BIGINT  COMMENT 'Clave sustituta determinista: xxhash64 de servicio_id',
    servicio_id     INT     COMMENT 'Id del servicio en el OLTP (admin.services.service_id)',
    clinica_id      INT     COMMENT 'Clínica que ofrece el servicio',
    nombre          STRING  COMMENT 'Nombre del servicio',
    duracion_min    INT     COMMENT 'Duración del servicio en minutos',
    especialidad_id INT     COMMENT 'Id de la especialidad del servicio en el OLTP',
    especialidad    STRING  COMMENT 'Nombre de la especialidad del servicio',
    activo          BOOLEAN COMMENT 'Si el servicio está activo en el OLTP. Un servicio inactivo no se borra del warehouse',
    es_inferido     BOOLEAN COMMENT 'true si es un miembro inferido: una cita lo referenció antes de que llegara su fila real'
)
USING parquet
COMMENT 'Dimensión servicio (SCD tipo 1): una fila por servicio'
LOCATION '${ubicacion}/dim_servicio';

CREATE TABLE IF NOT EXISTS ${base}.dim_profesional (
    profesional_sk  BIGINT    COMMENT 'Clave sustituta determinista de la versión: xxhash64 de profesional_id y vigente_desde',
    profesional_id  INT       COMMENT 'Id del profesional en el OLTP (admin.professionals.user_id)',
    clinica_id      INT       COMMENT 'Clínica del profesional',
    nombre_mostrado STRING    COMMENT 'Nombre con que se muestra el profesional. No es un dato de paciente',
    especialidades  STRING    COMMENT 'Especialidades activas del profesional, ordenadas y separadas por coma (atributo tipo 2)',
    activo          BOOLEAN   COMMENT 'Si el profesional está activo en el OLTP (atributo tipo 2)',
    atributos_hash  BIGINT    COMMENT 'Hash de los atributos tipo 2. Solo se crea una versión nueva si cambia',
    vigente_desde   TIMESTAMP COMMENT 'Inicio de la vigencia de la versión, en UTC e inclusivo. La primera versión empieza en 1900-01-01',
    vigente_hasta   TIMESTAMP COMMENT 'Fin de la vigencia de la versión, en UTC y exclusivo. 9999-12-31 si es la versión actual',
    es_actual       BOOLEAN   COMMENT 'true solo en la versión vigente hoy. Hay exactamente una por profesional',
    es_inferido     BOOLEAN   COMMENT 'true si es un miembro inferido: una cita lo referenció antes de que llegara su fila real'
)
USING parquet
COMMENT 'Dimensión profesional (SCD tipo 2): una fila por versión de cada profesional'
LOCATION '${ubicacion}/dim_profesional';

CREATE TABLE IF NOT EXISTS ${base}.dim_fecha (
    fecha_sk         INT     COMMENT 'Clave determinista con formato yyyymmdd, por ejemplo 20250310',
    fecha            DATE    COMMENT 'Fecha del calendario',
    anio             INT     COMMENT 'Año',
    trimestre        INT     COMMENT 'Trimestre del año, de 1 a 4',
    mes              INT     COMMENT 'Mes del año, de 1 a 12',
    nombre_mes       STRING  COMMENT 'Nombre del mes en español, en minúscula',
    dia              INT     COMMENT 'Día del mes',
    dia_semana       INT     COMMENT 'Día de la semana ISO: 1 es lunes y 7 es domingo',
    nombre_dia       STRING  COMMENT 'Nombre del día en español, en minúscula',
    es_fin_de_semana BOOLEAN COMMENT 'true el sábado y el domingo'
)
USING parquet
COMMENT 'Dimensión fecha: una fila por día. El rango sale de los datos, en años completos, con un año de margen a cada lado. El hecho la usa en dos roles: fecha de atención y fecha de creación'
LOCATION '${ubicacion}/dim_fecha';

CREATE TABLE IF NOT EXISTS ${base}.dim_estado (
    estado_sk SMALLINT COMMENT 'Id del estado, igual a agenda.appointment_statuses.appointment_status_id del OLTP',
    estado    STRING   COMMENT 'Nombre del estado: reservada, atendida, ausente, cancelada o reprogramada',
    es_final  BOOLEAN  COMMENT 'true si la cita ya no puede cambiar de estado',
    orden     SMALLINT COMMENT 'Orden de presentación en los tableros'
)
USING parquet
COMMENT 'Dimensión estado de la cita: 5 filas fijas'
LOCATION '${ubicacion}/dim_estado';
