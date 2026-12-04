-- Tablas de soporte del warehouse (Etapa 5): registros rechazados y metadata de cada carga.
-- Mismas reglas que 10_dimensiones.sql.

CREATE TABLE IF NOT EXISTS ${base}.cuarentena (
    entidad        STRING    COMMENT 'Entidad del lote crudo: citas, clinicas, profesionales o servicios',
    motivo         STRING    COMMENT 'Motivo del rechazo, por ejemplo CAMPO_OBLIGATORIO:estado o CONFLICTO_VERSION',
    clase          STRING    COMMENT 'INVALIDO si el registro está mal formado, CONFLICTO si choca con otra versión',
    clinica_id     INT       COMMENT 'Clínica del registro, si se pudo leer. Permite filtrar la calidad por clínica',
    cita_id        BIGINT    COMMENT 'Cita del registro, si se pudo leer',
    registro_json  STRING    COMMENT 'Registro crudo completo, tal como llegó. El crudo no tiene datos personales',
    detectado_en   TIMESTAMP COMMENT 'Momento en que la transformación lo rechazó, en UTC',
    lote           BIGINT    COMMENT 'Partición: lote crudo de origen (ctl.lote). Se reescribe completa al reprocesar el lote'
)
USING parquet
PARTITIONED BY (lote)
COMMENT 'Registros rechazados por la transformación, con su motivo. Nunca entran al hecho'
LOCATION '${ubicacion}/cuarentena';

CREATE TABLE IF NOT EXISTS ${base}.meta_carga (
    publicacion_id  BIGINT    COMMENT 'Publicación que dejó visibles los datos (ctl.publicacion)',
    lotes           STRING    COMMENT 'Lotes crudos aplicados en la publicación, separados por coma',
    corte_hasta_seq BIGINT    COMMENT 'change_seq del corte: todo cambio hasta este valor ya está en el warehouse',
    corte_en        TIMESTAMP COMMENT 'Momento del corte en el OLTP, en UTC',
    completada_en   TIMESTAMP COMMENT 'Momento en que se abrió la compuerta, en UTC',
    leidos          BIGINT    COMMENT 'Registros de citas leídos de los lotes',
    aplicados       BIGINT    COMMENT 'Registros que crearon o reemplazaron una fila del hecho',
    sin_cambio      BIGINT    COMMENT 'Registros con la misma versión y el mismo contenido que ya había',
    duplicados      BIGINT    COMMENT 'Copias exactas dentro de los lotes',
    obsoletos       BIGINT    COMMENT 'Versiones menores que la ya aplicada',
    conflictos      BIGINT    COMMENT 'Misma versión con contenido distinto: el perdedor va a cuarentena',
    cuarentena      BIGINT    COMMENT 'Registros inválidos enviados a cuarentena',
    inferidos       BIGINT    COMMENT 'Miembros inferidos creados en las dimensiones'
)
USING parquet
COMMENT 'Una fila por publicación: qué se cargó, hasta qué corte y con qué conteos'
LOCATION '${ubicacion}/meta_carga';
