# Diccionario de datos del warehouse

> Generado desde el catálogo real (Hive Metastore, leído por Thrift con `DESCRIBE TABLE EXTENDED`). No se edita a mano:
> se regenera con
> `docker compose exec -T airflow-scheduler python -m medicitas_olap diccionario > docs/etapa2/diccionario-warehouse.md`.
> Base `wh`. La base `wh_perf` tiene las mismas tablas. El modelo se explica en [`modelo-dimensional.md`](modelo-dimensional.md).

| Tabla | Descripción | Partición |
|---|---|---|
| [`dim_clinica`](#dim_clinica) | Dimensión clínica (SCD tipo 1): una fila por clínica | — |
| [`dim_servicio`](#dim_servicio) | Dimensión servicio (SCD tipo 1): una fila por servicio | — |
| [`dim_profesional`](#dim_profesional) | Dimensión profesional (SCD tipo 2): una fila por versión de cada profesional | — |
| [`dim_fecha`](#dim_fecha) | Dimensión fecha: una fila por día. El rango sale de los datos, en años completos, con un año de margen a cada lado. El hecho la usa en dos roles: fecha de atención y fecha de creación | — |
| [`dim_estado`](#dim_estado) | Dimensión estado de la cita: 5 filas fijas | — |
| [`fact_cita`](#fact_cita) | Hecho cita: una fila por cita y clínica, con su último estado (snapshot acumulativo) | mes_atencion |
| [`cuarentena`](#cuarentena) | Registros rechazados por la transformación, con su motivo. Nunca entran al hecho | lote |
| [`meta_carga`](#meta_carga) | Una fila por publicación: qué se cargó, hasta qué corte y con qué conteos | publicacion_id |
| [`meta_ejecucion`](#meta_ejecucion) | Métricas de las tareas de cada corrida publicada (copia de ctl.metrica_tarea). Alimenta el tablero de operación | publicacion_id |

## dim_clinica

Dimensión clínica (SCD tipo 1): una fila por clínica

- **Tipo:** EXTERNAL · **Formato:** parquet · **Partición:** ninguna
- **Ubicación:** `file:/data/medicitas/warehouse/wh.db/dim_clinica/v000013`

| Columna | Tipo | Descripción |
|---|---|---|
| `clinica_sk` | bigint | Clave sustituta determinista: xxhash64 de clinica_id |
| `clinica_id` | int | Id de la clínica en el OLTP (admin.clinics.clinic_id) |
| `codigo` | string | Código de negocio de la clínica, por ejemplo CR-SJ-001. Lo usan las reglas RLS de Superset |
| `nombre` | string | Nombre comercial de la clínica |
| `zona_horaria` | string | Zona horaria IANA de la clínica. Con ella se calcula la fecha local de cada cita |
| `activa` | boolean | Si la clínica está activa en el OLTP. Una clínica inactiva no se borra del warehouse |
| `es_inferido` | boolean | true si es un miembro inferido: una cita la referenció antes de que llegara su fila real |

## dim_servicio

Dimensión servicio (SCD tipo 1): una fila por servicio

- **Tipo:** EXTERNAL · **Formato:** parquet · **Partición:** ninguna
- **Ubicación:** `file:/data/medicitas/warehouse/wh.db/dim_servicio/v000013`

| Columna | Tipo | Descripción |
|---|---|---|
| `servicio_sk` | bigint | Clave sustituta determinista: xxhash64 de servicio_id |
| `servicio_id` | int | Id del servicio en el OLTP (admin.services.service_id) |
| `clinica_id` | int | Clínica que ofrece el servicio |
| `nombre` | string | Nombre del servicio |
| `duracion_min` | int | Duración del servicio en minutos |
| `especialidad_id` | int | Id de la especialidad del servicio en el OLTP |
| `especialidad` | string | Nombre de la especialidad del servicio |
| `activo` | boolean | Si el servicio está activo en el OLTP. Un servicio inactivo no se borra del warehouse |
| `es_inferido` | boolean | true si es un miembro inferido: una cita lo referenció antes de que llegara su fila real |

## dim_profesional

Dimensión profesional (SCD tipo 2): una fila por versión de cada profesional

- **Tipo:** EXTERNAL · **Formato:** parquet · **Partición:** ninguna
- **Ubicación:** `file:/data/medicitas/warehouse/wh.db/dim_profesional/v000013`

| Columna | Tipo | Descripción |
|---|---|---|
| `profesional_sk` | bigint | Clave sustituta determinista de la versión: xxhash64 de profesional_id y vigente_desde |
| `profesional_id` | int | Id del profesional en el OLTP (admin.professionals.user_id) |
| `clinica_id` | int | Clínica del profesional |
| `nombre_mostrado` | string | Nombre con que se muestra el profesional. No es un dato de paciente |
| `especialidades` | string | Especialidades activas del profesional, ordenadas y separadas por coma (atributo tipo 2) |
| `activo` | boolean | Si el profesional está activo en el OLTP (atributo tipo 2) |
| `atributos_hash` | bigint | Hash de los atributos tipo 2. Solo se crea una versión nueva si cambia |
| `vigente_desde` | timestamp | Inicio de la vigencia de la versión, en UTC e inclusivo. La primera versión empieza en 1900-01-01 |
| `vigente_hasta` | timestamp | Fin de la vigencia de la versión, en UTC y exclusivo. 9999-12-31 si es la versión actual |
| `es_actual` | boolean | true solo en la versión vigente hoy. Hay exactamente una por profesional |
| `es_inferido` | boolean | true si es un miembro inferido: una cita lo referenció antes de que llegara su fila real |

## dim_fecha

Dimensión fecha: una fila por día. El rango sale de los datos, en años completos, con un año de margen a cada lado. El hecho la usa en dos roles: fecha de atención y fecha de creación

- **Tipo:** EXTERNAL · **Formato:** parquet · **Partición:** ninguna
- **Ubicación:** `file:/data/medicitas/warehouse/wh.db/dim_fecha/v000013`

| Columna | Tipo | Descripción |
|---|---|---|
| `fecha_sk` | int | Clave determinista con formato yyyymmdd, por ejemplo 20250310 |
| `fecha` | date | Fecha del calendario |
| `anio` | int | Año |
| `trimestre` | int | Trimestre del año, de 1 a 4 |
| `mes` | int | Mes del año, de 1 a 12 |
| `nombre_mes` | string | Nombre del mes en español, en minúscula |
| `dia` | int | Día del mes |
| `dia_semana` | int | Día de la semana ISO: 1 es lunes y 7 es domingo |
| `nombre_dia` | string | Nombre del día en español, en minúscula |
| `es_fin_de_semana` | boolean | true el sábado y el domingo |

## dim_estado

Dimensión estado de la cita: 5 filas fijas

- **Tipo:** EXTERNAL · **Formato:** parquet · **Partición:** ninguna
- **Ubicación:** `file:/data/medicitas/warehouse/wh.db/dim_estado/v000013`

| Columna | Tipo | Descripción |
|---|---|---|
| `estado_sk` | smallint | Id del estado, igual a agenda.appointment_statuses.appointment_status_id del OLTP |
| `estado` | string | Nombre del estado: reservada, atendida, ausente, cancelada o reprogramada |
| `es_final` | boolean | true si la cita ya no puede cambiar de estado |
| `orden` | smallint | Orden de presentación en los tableros |

## fact_cita

Hecho cita: una fila por cita y clínica, con su último estado (snapshot acumulativo)

- **Tipo:** EXTERNAL · **Formato:** parquet · **Partición:** `mes_atencion`
- **Ubicación:** `file:/data/medicitas/warehouse/wh.db/fact_cita`

| Columna | Tipo | Descripción |
|---|---|---|
| `clinica_id` | int | Id de la clínica en el OLTP. Junto con cita_id forma el grano del hecho |
| `cita_id` | bigint | Id de la cita en el OLTP (agenda.appointments.appointment_id) |
| `profesional_id` | int | Id del profesional en el OLTP |
| `servicio_id` | int | Id del servicio en el OLTP |
| `clinica_sk` | bigint | Referencia a dim_clinica |
| `servicio_sk` | bigint | Referencia a dim_servicio |
| `profesional_sk` | bigint | Referencia a dim_profesional: la versión vigente cuando se creó la cita |
| `fecha_atencion_sk` | int | Referencia a dim_fecha en el rol de fecha de atención (local, yyyymmdd) |
| `fecha_creacion_sk` | int | Referencia a dim_fecha en el rol de fecha de creación (local, yyyymmdd) |
| `estado_sk` | smallint | Referencia a dim_estado |
| `estado` | string | Último estado confirmado de la cita |
| `es_reservada` | tinyint | 1 si el estado es reservada, si no 0. Sumable |
| `es_atendida` | tinyint | 1 si el estado es atendida, si no 0. Sumable |
| `es_ausente` | tinyint | 1 si el paciente no se presentó, si no 0. Sumable |
| `es_cancelada` | tinyint | 1 si la cita se canceló, si no 0. Sumable |
| `es_reprogramada` | tinyint | 1 si la cita se reprogramó (la nueva es otra fila), si no 0. Sumable |
| `atencion_inicio_utc` | timestamp | Inicio de la atención, en UTC |
| `atencion_fin_utc` | timestamp | Fin de la atención, en UTC |
| `atencion_inicio_local` | timestamp | Inicio de la atención en la hora local de la clínica |
| `fecha_atencion` | date | Fecha local de la atención |
| `creada_en_utc` | timestamp | Momento en que se reservó la cita, en UTC. Es el instante de negocio del SCD2 |
| `fecha_creacion` | date | Fecha local de la reserva |
| `cancelada_en_utc` | timestamp | Momento de la cancelación, en UTC. Nulo si no se canceló |
| `cita_origen_id` | bigint | Cita que se reprogramó para crear esta. Nulo si no viene de una reprogramación |
| `es_originada_por_reprogramacion` | tinyint | 1 si la cita nació de una reprogramación, si no 0 |
| `anticipacion_horas` | double | Medida: horas entre la reserva y el inicio de la atención |
| `version_aplicada` | bigint | Versión de la cita en el OLTP que produjo esta fila. Solo la reemplaza una versión mayor |
| `hash_contenido` | string | Hash del contenido de la versión. Desempata dos lotes con la misma versión |
| `lote_aplicado` | bigint | Lote crudo del que salió esta fila (ctl.lote) |
| `mes_atencion` | string | Partición: mes local de la atención, con formato YYYY-MM |

## cuarentena

Registros rechazados por la transformación, con su motivo. Nunca entran al hecho

- **Tipo:** EXTERNAL · **Formato:** parquet · **Partición:** `lote`
- **Ubicación:** `file:/data/medicitas/warehouse/wh.db/cuarentena`

| Columna | Tipo | Descripción |
|---|---|---|
| `entidad` | string | Entidad del lote crudo: citas, clinicas, profesionales o servicios |
| `motivo` | string | Motivo del rechazo, por ejemplo CAMPO_OBLIGATORIO:estado o CONFLICTO_VERSION |
| `clase` | string | INVALIDO si el registro está mal formado, CONFLICTO si choca con otra versión |
| `clinica_id` | int | Clínica del registro, si se pudo leer. Permite filtrar la calidad por clínica |
| `cita_id` | bigint | Cita del registro, si se pudo leer |
| `registro_json` | string | Registro crudo completo, tal como llegó. El crudo no tiene datos personales |
| `detectado_en` | timestamp | Momento en que la transformación lo rechazó, en UTC |
| `lote` | bigint | Partición: lote crudo de origen (ctl.lote). Se reescribe completa al reprocesar el lote |

## meta_carga

Una fila por publicación: qué se cargó, hasta qué corte y con qué conteos

- **Tipo:** EXTERNAL · **Formato:** parquet · **Partición:** `publicacion_id`
- **Ubicación:** `file:/data/medicitas/warehouse/wh.db/meta_carga`

| Columna | Tipo | Descripción |
|---|---|---|
| `lotes` | string | Lotes crudos aplicados en la publicación, separados por coma |
| `corte_hasta_seq` | bigint | change_seq del corte: todo cambio hasta este valor ya está en el warehouse |
| `corte_en` | timestamp | Momento del corte en el OLTP, en UTC |
| `completada_en` | timestamp | Momento en que se abrió la compuerta, en UTC |
| `leidos` | bigint | Registros de citas leídos de los lotes |
| `aplicados` | bigint | Registros que crearon o reemplazaron una fila del hecho |
| `sin_cambio` | bigint | Registros con la misma versión y el mismo contenido que ya había |
| `duplicados` | bigint | Copias exactas dentro de los lotes |
| `obsoletos` | bigint | Versiones menores que la ya aplicada |
| `conflictos` | bigint | Misma versión con contenido distinto: el perdedor va a cuarentena |
| `cuarentena` | bigint | Registros inválidos enviados a cuarentena |
| `inferidos` | bigint | Miembros inferidos creados en las dimensiones |
| `publicacion_id` | bigint | Partición: publicación que dejó visibles los datos (ctl.publicacion) |

## meta_ejecucion

Métricas de las tareas de cada corrida publicada (copia de ctl.metrica_tarea). Alimenta el tablero de operación

- **Tipo:** EXTERNAL · **Formato:** parquet · **Partición:** `publicacion_id`
- **Ubicación:** `file:/data/medicitas/warehouse/wh.db/meta_ejecucion`

| Columna | Tipo | Descripción |
|---|---|---|
| `run_id` | string | Corrida que hizo la publicación (run_id de Airflow o de la prueba) |
| `tarea` | string | Tarea de la corrida: extraer, transformar, publicar, ... |
| `intento` | int | Intento de la tarea (los reintentos de Airflow suman uno) |
| `inicio` | timestamp | Inicio de la tarea, en UTC |
| `fin` | timestamp | Fin de la tarea, en UTC |
| `duracion_s` | double | Duración de la tarea en segundos |
| `leidos` | bigint | Registros leídos por la tarea |
| `aplicados` | bigint | Registros que la tarea dejó aplicados |
| `cuarentena` | bigint | Registros que la tarea envió a cuarentena |
| `estado` | string | EXITOSA o FALLIDA |
| `publicacion_id` | bigint | Partición: publicación de la corrida (ctl.publicacion) |
