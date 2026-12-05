# Modelo dimensional del warehouse (Etapa 5)

> Estado: el catálogo existe. Las tablas de este documento están creadas en Hive Metastore, en las bases `wh` y
> `wh_perf`, y responden a consultas por Thrift. La Etapa 6 hace la carga, la Etapa 7 la lógica SCD2 de
> `dim_profesional` y la Etapa 8 las vistas `bi.*` (`v_citas`, `v_ultima_carga` y `v_calidad`), la compuerta y
> `meta_carga`/`meta_ejecucion`, particionadas por publicación (ver
> [`publicacion-recuperacion.md`](publicacion-recuperacion.md)).
>
> - El diccionario de columnas, generado desde el catálogo real, está en
>   [`diccionario-warehouse.md`](diccionario-warehouse.md).
> - Los diagramas se editan en [`diagramas/etapa2-modelo-dimensional.drawio`](../../diagramas/etapa2-modelo-dimensional.drawio).

## 1. Para qué sirve y quién lo lee

El warehouse responde preguntas sobre las citas: cuántas hay por estado, cuál es la tasa de ausentismo y de
cancelación, y con cuánta anticipación se reserva, por clínica, periodo, profesional y servicio. Para eso se usa una
**estrella**: un hecho en el centro (`fact_cita`) y alrededor las dimensiones por las que se filtra y se agrupa.

Hay dos capas:

| Capa | Qué tiene | Quién la lee |
|---|---|---|
| `wh` | Las tablas de este documento, en Parquet | Solo el ETL y las vistas `bi`. No tiene compuerta: es interna |
| `bi` | Vistas sobre `wh`, con la compuerta de publicación (Etapa 8) | Superset y los indicadores |

`wh_perf` tiene las mismas tablas y solo recibe los datos sintéticos del experimento de rendimiento (Etapa 12).

## 2. Diagramas

**Lógico:** el hecho, las dimensiones, cómo se relacionan y los dos roles de la fecha.

![Modelo dimensional lógico](../../diagramas/png/etapa2-modelo-dimensional-logico.png)

**Físico:** las tablas reales, con sus tipos, su partición y su carpeta en el volumen.

![Modelo dimensional físico](../../diagramas/png/etapa2-modelo-dimensional-fisico.png)

## 3. Grano

**Una fila de `fact_cita` es una cita, identificada por `(clinica_id, cita_id)`.** Es un *snapshot acumulativo*:
cuando la cita cambia en el OLTP (por ejemplo, pasa de reservada a atendida), la fila se **reemplaza** por la versión
nueva. Así el hecho siempre muestra el último estado confirmado de cada cita.

¿Por qué no un hecho por *evento* (una fila por cada cambio de estado)? Los cuatro indicadores preguntan por el estado
de las citas, no por la historia de los cambios, y con una fila por cita no hay que buscar "el último evento" en cada
consulta. La historia no se pierde: está en los lotes crudos.

Una cita reprogramada genera dos filas: la original queda en `reprogramada`, y la nueva lleva `cita_origen_id` con
`es_originada_por_reprogramacion = 1`.

## 4. El hecho: `fact_cita`

| Grupo | Columnas | Para qué |
|---|---|---|
| Grano | `clinica_id`, `cita_id` | Identifican la fila |
| Referencias | `clinica_sk`, `servicio_sk`, `profesional_sk`, `fecha_atencion_sk`, `fecha_creacion_sk`, `estado_sk` | Unen con cada dimensión |
| Ids de negocio | `profesional_id`, `servicio_id` | Desgloses estables, que no cambian con las versiones SCD2 |
| Banderas de estado | `es_reservada`, `es_atendida`, `es_ausente`, `es_cancelada`, `es_reprogramada` (0 o 1) | Se **suman**: `sum(es_ausente) / count(*)` da la tasa de ausentismo sin `CASE` |
| Tiempos | `atencion_inicio_utc`, `atencion_fin_utc`, `atencion_inicio_local`, `fecha_atencion`, `creada_en_utc`, `fecha_creacion`, `cancelada_en_utc` | UTC para calcular y local para mostrar |
| Medida | `anticipacion_horas` | Horas entre la reserva y la atención; se promedia |
| Reprogramación | `cita_origen_id`, `es_originada_por_reprogramacion` | Vincula la cita nueva con la original |
| Control | `version_aplicada`, `hash_contenido`, `lote_aplicado` | Deciden si una versión entrante reemplaza la fila (Etapa 6) |
| Partición | `mes_atencion` (`YYYY-MM` local) | Ver la sección 8 |

El hecho no tiene datos personales: no hay paciente, motivo de cancelación ni notas, porque el contrato de
extracción no los expone.

## 5. Dimensiones

| Dimensión | Clave de negocio | Clave sustituta | Historia | De dónde sale |
|---|---|---|---|---|
| `dim_clinica` | `clinica_id` | `clinica_sk = xxhash64(clinica_id)` | Tipo 1: se sobrescribe | `olap.v_clinicas` |
| `dim_servicio` | `servicio_id` | `servicio_sk = xxhash64(servicio_id)` | Tipo 1 | `olap.v_servicios` |
| `dim_profesional` | `profesional_id` | `profesional_sk = xxhash64(profesional_id, vigente_desde)` | **Tipo 2:** una fila por versión (Etapa 7) | `olap.v_profesionales` |
| `dim_fecha` | `fecha` | `fecha_sk = yyyymmdd` | Fija | Se genera en Spark |
| `dim_estado` | `estado` | `estado_sk` = id del OLTP (1 a 5) | Fija | Se genera en Spark, con los ids de `appointment_statuses` |

**Tipo 1** (`dimensiones.construir_scd1`):
- Los atributos de la fuente sobrescriben a los anteriores y la SK no cambia.
- Una fila que ya no viene en la instantánea **no se borra**. Las vistas del contrato no filtran por `is_active`, así
  que una clínica o un servicio desactivado llega con `activa`/`activo = false` y sus citas históricas siguen teniendo
  dimensión.

**Tipo 2** (`dim_profesional`): esta etapa define la estructura:
- `vigente_desde` y `vigente_hasta` en un intervalo `[desde, hasta)`;
- `es_actual`;
- `atributos_hash`, que solo crea versión si cambian `especialidades`, `nombre_mostrado` o `activo`.

La lógica (cuándo se abre una versión, sus vigencias y a qué versión apunta cada cita) es de la Etapa 7 y está en
[`scd2.md`](scd2.md).

## 6. Roles de la fecha

Una sola `dim_fecha` cumple dos roles, con dos referencias desde el hecho:

- `fecha_atencion_sk`: el día **local** en que se atiende la cita. Lo usan los filtros por periodo y la partición.
- `fecha_creacion_sk`: el día **local** en que se reservó.

Las dos fechas son locales de la clínica. Se calculan con `from_utc_timestamp(ts, zona_horaria)`, porque una cita a
las 23:30 del 31 de enero en Bogotá ya es 1 de febrero en UTC y debe contar en enero.

El **rango** de `dim_fecha` sale de los datos:
- `rango_fechas` toma el mínimo y el máximo de las dos fechas;
- se amplía a años completos, con un año de margen a cada lado;
- la clave `yyyymmdd` es determinista, así que ampliar el rango no cambia ninguna clave existente.

## 7. Claves sustitutas deterministas

`claves.sk(*columnas) = xxhash64(concat_ws('|', columnas))`, de tipo BIGINT. Un nulo se reemplaza por un marcador fijo
antes de concatenar, así `(1, nulo)` y `(nulo, 1)` no producen la misma clave.

**Por qué deterministas:** la misma clave de negocio produce siempre la misma SK, en cualquier corrida, orden o
máquina.
- No hace falta guardar un mapa clave → SK.
- Reconstruir el warehouse desde todos los lotes crudos produce las mismas SK. En eso se apoya CA3 ("repetir un lote
  produce las mismas filas").
- Un hecho se puede unir con su dimensión aunque las dos se escriban en corridas distintas.

**El riesgo** es una colisión del hash: dos claves distintas con la misma SK. Con 64 bits y miles de filas es
improbable, pero no imposible. Por eso `claves.validar_unicidad_sk` revisa cada dimensión antes de publicarla y
detiene la corrida si encuentra una colisión.

*Alternativa descartada:* SK con `max + 1` (un contador). Depende del orden en que se detectan las filas: reconstruir
desde cero puede numerarlas distinto, y habría que guardar y versionar un mapa de claves.

## 8. Miembros inferidos

Puede llegar una cita que referencia un profesional o servicio que la dimensión todavía no tiene. Pasa, por ejemplo,
si se creó después de leer la instantánea de dimensiones del lote, o con un lote inyectado de prueba.

En ese caso `dimensiones.miembros_inferidos` crea una fila con:
- `es_inferido = true`;
- atributos "Pendiente";
- la **misma SK que tendrá la fila real**, porque la SK solo depende de la clave de negocio. En `dim_profesional`,
  el inferido es la versión inicial: `vigente_desde = 1900-01-01` y `vigente_hasta = 9999-12-31`.

Cuando llega el dato real, `construir_scd1` lo **sobrescribe en su lugar**, con `es_inferido = false` y la misma SK.
Los hechos que ya apuntaban al inferido no se tocan y ninguna cita se pierde. En la clínica inferida, la zona horaria
es `UTC`, para que el cálculo de la fecha local no falle. En la práctica no ocurre, porque cada lote trae la
instantánea completa de clínicas.

*Alternativa descartada:* mandar la cita a cuarentena hasta que llegue su dimensión. Es una pérdida silenciosa: la cita
no aparece en los indicadores hasta que alguien reprocese a mano.

## 9. Particionamiento

`fact_cita` se particiona por **`mes_atencion`**, el mes local de la atención (`YYYY-MM`).

- **Sigue los filtros:** los tableros y los indicadores filtran por periodo de atención, así que Spark lee solo los
  meses pedidos (*partition pruning*).
- **Sin particiones diminutas:** hay unas 4 000 citas en total. Por día serían decenas de archivos de pocas filas, y
  el costo de abrirlos superaría el de leerlos. Por mes, cada partición tiene cientos de filas.
- **Unidad de reconstrucción:** la Etapa 6 reescribe solo los meses que toca un lote, y la Etapa 8 publica cada mes
  como una carpeta de versión nueva (`mes_atencion=2025-03/v000017`).
- **Orden dentro de la partición:** se escribe con `sortWithinPartitions("clinica_id", "cita_id")`. Parquet guarda el
  mínimo y el máximo de cada columna por grupo de filas. Con los datos ordenados por clínica, un filtro
  `clinica_id = X` (o la regla RLS de Superset) salta los grupos de otras clínicas sin leerlos.

Las dimensiones no se particionan: son pequeñas (decenas de filas) y se leen completas.

`cuarentena` se particiona por **`lote`**: al reprocesar un lote, su partición se reescribe completa. Así la
cuarentena no duplica rechazos (es idempotente).

## 10. Cómo se crea el catálogo

- **El DDL** está en [`olap/medicitas_olap/sql/ddl/`](../../olap/medicitas_olap/sql/ddl/), en tres archivos:
  dimensiones, hechos y metadata.
  - Va dentro del paquete Python para que viaje en la imagen.
  - Es una plantilla: el mismo texto crea las tablas en `wh` y en `wh_perf`.
- **Al arrancar,** `catalogo.crear()` lo ejecuta en cada `docker compose up`, desde `olap-init` (comando
  `inicializar`).
  - Crea primero la carpeta de cada tabla: el metastore monta el volumen de solo lectura y no puede crearla.
  - Después ejecuta `CREATE TABLE IF NOT EXISTS` por Thrift. La operación es idempotente.
- **Cada tabla es EXTERNAL,** con `LOCATION 'file:/data/medicitas/warehouse/wh.db/<tabla>'`. La ruta es la misma en
  todos los contenedores. Borrar la tabla del catálogo no borra los archivos.
- **`catalogo.columnas(tabla)`** lee las columnas y los tipos del DDL. Es la **única fuente** para Spark:
  `dimensiones.alinear(df, tabla)` deja cualquier DataFrame con las columnas y los tipos de su tabla. Una prueba
  comprueba que lo que construye Spark coincide con el DDL, y otra que el metastore coincide con el DDL.
- **Si cambia el DDL de una tabla que ya existe,** `IF NOT EXISTS` no la altera. Hay que agregar las columnas con
  `ALTER TABLE … ADD COLUMNS` o, en desarrollo, empezar de cero con `scripts/etapa2/limpiar.sh`. La prueba
  `test_catalogo_coincide_con_ddl_y_tiene_comentarios` detecta la diferencia.

## 11. Cómo comprobarlo

```bash
scripts/etapa2/beeline.sh -e "SHOW TABLES IN wh"
scripts/etapa2/beeline.sh -e "DESCRIBE TABLE EXTENDED wh.fact_cita"   # Provider parquet, Type EXTERNAL, Location file:…
scripts/etapa2/pruebas.sh tests/unit/test_dimensiones.py tests/integracion/test_catalogo.py
```
