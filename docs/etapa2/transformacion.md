# Transformación y carga inicial (Etapa 6)

> **Estado:** la transformación está completa y la carga inicial real está hecha.
>
> **Pendiente de otras etapas:**
> - La publicación de esta etapa es **mínima y temporal**: no tiene compuerta ni recuperación. La Etapa 8 la
>   reemplaza por el protocolo completo.
> - Desde la Etapa 7, `dim_profesional` es SCD tipo 2: ver [`scd2.md`](scd2.md).
> - El reproceso por meses llega en la Etapa 9, junto con el DAG.
>
> **Dónde está:**
> - El código, en `olap/medicitas_olap/transformacion/` (`validacion`, `hechos`, `fusion` y `ejecutar`).
> - El modelo que se carga, en [`modelo-dimensional.md`](modelo-dimensional.md); el flujo general, en
>   [`arquitectura.md`](arquitectura.md).

## 1. Qué hace

La transformación toma los lotes crudos que dejó la extracción (Etapa 4) y produce la estrella del warehouse
([`modelo-dimensional.md`](modelo-dimensional.md)):

- valida cada registro y manda los malos a **cuarentena**, con su motivo;
- normaliza cada cita a una fila del hecho;
- resuelve duplicados, versiones viejas y conflictos;
- reconstruye solo las particiones afectadas.

Todo corre en Spark. No se usan pandas, UDF ni bucles en Python que recorran filas, y `test_sin_pandas` lo revisa
en el código. Al driver solo llegan metadatos: la lista de meses afectados y los conteos.

El resultado se escribe en una carpeta de *staging* propia de la publicación, `staging/p000017/`. Nada de lo que se
consulta cambia hasta que esa publicación se publica.

## 2. Pasos de una corrida

`ejecutar.transformar(spark, control, run_id, entorno, lotes=None)`, o por CLI:
`python -m medicitas_olap transformar`.

1. **Tomar el bloqueo de exclusión.** Así no corren dos ETL a la vez.
2. **Elegir los lotes y crear la publicación.**
   - Los lotes son los LISTO que todavía no se aplicaron, o los que se indiquen.
   - El entorno principal toma los lotes `inicial`, `incremental` e `inyeccion`; `perf` toma solo los suyos.
   - La publicación se crea en PREPARANDO.
3. **Leer el crudo** con el esquema explícito de la Etapa 4 (todo como texto, más `_registro_corrupto`) y agregar la
   columna `lote`. También se lee lo ya publicado en `wh`. Si una tabla no existe o está vacía, el estado previo está
   vacío: **la carga inicial es este mismo camino**, no un caso aparte.
4. **`aplicar`:** toda la transformación, sin leer ni escribir archivos. Por eso las pruebas unitarias la recorren
   entera con Spark local. Hace lo que explican las secciones 3 a 7.
5. **Escribir el staging:**
   - `fact_cita/mes_atencion=X`, solo para los meses afectados;
   - las 5 dimensiones completas;
   - `cuarentena/lote=N`, una por cada lote de la corrida.
6. **Registrar en `ctl.publicacion_particion`** cada partición y cada dimensión, en PENDIENTE, con sus filas y la
   carpeta donde quedará al publicar (`…/<tabla>/[<partición>/]v000017`).
7. **Anotar la métrica `transformar`** (los conteos de la sección 7) y pasar la publicación a PREPARADA.

**Si algo falla** en los pasos 3 a 7:
- se borra el staging;
- la publicación queda FALLIDA y la métrica también;
- los lotes siguen pendientes, y la próxima corrida los vuelve a tomar.

No hay efectos visibles. Lo prueba `test_falla_en_transformacion_sin_efectos`, con la falla inyectada
`transformacion.staging_parcial`.

## 3. Validación y cuarentena

Cada campo se convierte a su tipo con `try_cast`, que devuelve NULL en lugar de fallar. Después se evalúan las
reglas en orden, y el registro se queda con el motivo de la **primera** que se cumple.

| Motivo | Cuándo | Clase |
|---|---|---|
| `REGISTRO_MALFORMADO` | La línea no es JSON, o un id (`clinica_id`, `cita_id`, `profesional_id`, …) no es un número | `INVALIDO` |
| `CAMPO_OBLIGATORIO:<campo>` | Falta un campo obligatorio: los cuatro ids, `estado`, `atencion_inicio`, `atencion_fin`, `creada_en` o `version` | `INVALIDO` |
| `ESTADO_INVALIDO` | El estado no es uno de los 5 del OLTP | `INVALIDO` |
| `FECHA_INVALIDA` | Una marca de tiempo trae un valor que no se puede leer | `INVALIDO` |
| `PERIODO_INVALIDO` | El fin de la atención es anterior o igual al inicio | `INVALIDO` |
| `VERSION_INVALIDA` | La versión no es un número, o es menor que 1 | `INVALIDO` |
| `CLINICA_INCONSISTENTE` | El profesional o el servicio es conocido, pero de otra clínica | `CONFLICTO` |
| `CONFLICTO_VERSION` | La misma cita y versión llegó con otro contenido y perdió (sección 5) | `CONFLICTO` |

- **`INVALIDO`:** el registro está mal por sí mismo.
- **`CONFLICTO`:** el registro está bien, pero choca con otro dato.

**Qué se guarda en `wh.cuarentena`:**
- la entidad, el motivo y la clase;
- la clínica y la cita, si se pudieron leer;
- el registro completo tal como llegó (`registro_json`);
- el momento del rechazo y el lote.

El crudo no tiene datos personales, así que guardarlo completo no expone nada. Nunca se descarta un registro sin
rastro.

**En el OLTP real** estas reglas casi nunca se cumplen, porque la base ya las garantiza. Existen para los lotes
inyectados (sección 9) y para defender el warehouse de un lote dañado.

Las dimensiones también se validan: una fila de dimensión mal formada o sin clave va a cuarentena con su entidad
(`clinicas`, `profesionales` o `servicios`).

## 4. Dimensiones y miembros inferidos

- **Instantánea más reciente.** Cada lote trae la instantánea completa de clínicas, profesionales y servicios. De
  cada clave se usa la fila del lote más reciente.
- **SCD tipo 1** sobre lo publicado (`construir_scd1`): sobrescribe los atributos sin cambiar la SK, y nunca borra
  una fila.
- **Miembro inferido.** Si una cita referencia un profesional, un servicio o una clínica que la dimensión todavía no
  tiene, la cita **no se rechaza**. Se crea un miembro inferido: `es_inferido = true`, atributos "Pendiente" y la
  **misma SK** que tendrá la fila real. Cuando la fila real llega, lo reemplaza en su lugar y el hecho no se toca.
  Lo prueba `test_referencia_desconocida_crea_inferido_sin_perder_cita`.
- **`dim_profesional`** es SCD tipo 2 desde la Etapa 7 (`scd2.fusionar`): una versión por cada cambio de
  especialidades, nombre o actividad, y cada cita apunta a la versión vigente cuando se creó. Una versión nueva
  puede obligar a reconstruir meses ya publicados (reasociación). Todo está en [`scd2.md`](scd2.md).
- **`dim_fecha`** se recalcula en cada corrida. Su rango sale del hecho completo, en años completos y con uno de
  margen a cada lado.
- **`dim_estado`** tiene 5 filas fijas.
- **Unicidad.** Antes de escribir se comprueba que ninguna SK cubra dos claves (`validar_unicidad_sk`).

## 5. El orden total `(version, hash_contenido)`

- **`version`** la asigna el OLTP: 1 al crear la cita y +1 en cada cambio.
- **`hash_contenido`** es el SHA-256 de los campos de la cita **ya convertidos a su tipo**, sin `change_seq`. Así el
  formato del texto crudo (`Z` o `+00:00`) no cambia el hash.

De cada cita queda siempre la fila con el **máximo** `(version, hash)`. El máximo no depende del orden en que se
miran los valores. Por eso aplicar los lotes A→B, B→A o los dos juntos deja el mismo hecho
(`test_conflicto_version_determinista`), y repetir un lote no cambia nada (`test_reaplicar_mismo_lote_es_identico`).

**Dentro de los lotes de la corrida** (`fusion.deduplicar`), la fila con el máximo es la única. Las demás se
clasifican así:

| Frente a la única | Destino |
|---|---|
| Misma versión y mismo hash (copia exacta) | duplicado; entre copias queda la del primer lote |
| Misma versión, otro hash | conflicto: va a cuarentena con `CONFLICTO_VERSION` |
| Versión menor | obsoleta |

**Frente a lo publicado** (`fusion.resolver`):

| Entrante frente a la publicada | Destino |
|---|---|
| La cita no existe | ganadora |
| Versión mayor | ganadora |
| Misma versión y mismo hash | sin cambio (no es obsoleta) |
| Misma versión y hash mayor | ganadora; la publicada queda **desplazada** y va a cuarentena con su contenido |
| Misma versión y hash menor | conflicto: va a cuarentena |
| Versión menor | obsoleta: una versión vieja nunca revierte el hecho |

## 6. Reconstrucción por partición

`fact_cita` está particionado por `mes_atencion`, el mes **local** de la atención. Una cita de Bogotá a las 23:30 del
31 de enero cuenta en enero, aunque en UTC ya sea febrero (`test_fecha_local_distinta_de_utc`).

- **Particiones afectadas:** el mes de cada ganadora y el mes donde estaba antes, si se movió.
- **Contenido nuevo de cada una:** las filas publicadas que el lote no trae, unidas con las ganadoras
  (`reconstruir_particiones`). Las citas ajenas al lote se conservan tal cual
  (`test_reconstruccion_conserva_citas_ajenas`), y una cita que cambió de mes sale del anterior y entra en el nuevo
  (`test_cambio_de_particion_considera_ambas`).
- **Escritura:** se ordena con `sortWithinPartitions("clinica_id", "cita_id")`, para que las estadísticas de Parquet
  ayuden a filtrar por clínica. Una partición que queda vacía se escribe igual, como carpeta vacía.
- **Particiones no afectadas:** no se leen ni se reescriben.

## 7. Conteos de la corrida

Cada cita leída termina en **un solo** destino, y la suma tiene que cuadrar (`metricas.Conteos.verificar`):

```text
leidos = aplicados + sin_cambio + duplicados + obsoletos + conflictos + cuarentena
```

- **`inferidos`** cuenta los miembros creados. No es un destino: esas citas se aplican igual.
- **Una fila desplazada** va a cuarentena, pero no suma en `leidos`: no es un registro entrante, sino lo que ya
  estaba publicado.

Los conteos se calculan en una sola consulta de Spark. Quedan en `ctl.metrica_tarea` (tarea `transformar`), y la
Etapa 8 los copia a `wh.meta_carga`. Lo prueba `test_invariante_de_conteos_por_corrida`.

## 8. Publicación mínima (temporal)

`python -m medicitas_olap publicar` (`publicacion.publicar_minimo`) toma la publicación PREPARADA. Por cada
partición y cada dimensión:

1. Renombra la carpeta de staging a una carpeta de versión nueva:
   `warehouse/wh.db/<tabla>/[<partición>/]v000017`. Es `os.rename` dentro del mismo volumen, así que es atómico.
2. Hace que el metastore apunte a esa carpeta, vía Thrift:
   - en una tabla particionada, `ALTER TABLE … ADD IF NOT EXISTS PARTITION … LOCATION` y `… SET LOCATION`;
   - en una tabla sin particiones, `ALTER TABLE … SET LOCATION`.

Al final marca la publicación COMPLETADA y los lotes como aplicados.

**Lo que le falta,** y llega con la Etapa 8:
- la compuerta en las vistas `bi`;
- invalidar la caché de Superset y esperar el drenaje;
- la recuperación si falla a mitad de camino;
- `wh.meta_carga`.

Ya usa las mismas carpetas que usará la Etapa 8, así que esa etapa cambia el protocolo y no las rutas.

## 9. Lotes inyectados

`python -m medicitas_olap inyectar <directorio>` (`inyeccion.inyectar_lote`):

1. Toma un directorio con `citas.jsonl` y, opcionalmente, `clinicas.jsonl`, `profesionales.jsonl` y
   `servicios.jsonl`.
2. Crea un lote igual a uno extraído, con su manifiesto. Las líneas se copian sin interpretarlas: una línea rota llega
   rota y termina en cuarentena (`test_lote_inyectado_con_malformado_va_a_cuarentena`).
3. Valida el lote y lo marca LISTO.

Los modos `inyeccion` y `perf` no son una ventana del OLTP: **no mueven el punto de control**.

**Lo usan:**
- el conjunto de control (Etapa 10);
- el generador de rendimiento (Etapa 12);
- las demostraciones de la defensa: repetir un lote, inyectar una versión vieja o un conflicto.

## 10. Límites conocidos

- **Reprocesar un lote ya aplicado** (con `--lotes`) recalcula su cuarentena contra el hecho vigente. Un conflicto que
  ese lote ganó la primera vez ya no se detecta (ahora es "sin cambio"), así que la partición de cuarentena de ese
  lote pierde la fila desplazada. El hecho no cambia.
- **Una clínica que solo existe como miembro inferido** tiene zona UTC, y las fechas locales de sus citas se calculan
  con esa zona. No pasa con el OLTP, porque cada lote trae la instantánea completa de clínicas.
- **La publicación de esta etapa no tiene compuerta.** Mientras renombra y cambia ubicaciones, una consulta podría
  ver un estado intermedio. Por eso solo se usa para la carga inicial; la Etapa 8 lo resuelve.

## 11. Cómo comprobarlo

```bash
scripts/etapa2/carga-inicial.sh       # extraer → validar → transformar → publicar, y compara el conteo
scripts/etapa2/beeline.sh -e "SELECT mes_atencion, count(*) FROM wh.fact_cita GROUP BY 1 ORDER BY 1"
scripts/etapa2/beeline.sh -e "SELECT estado, count(*) FROM wh.fact_cita GROUP BY 1"
scripts/etapa2/beeline.sh -e "SELECT count(*) FROM wh.cuarentena"
```
