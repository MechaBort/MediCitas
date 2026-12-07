# Publicación recuperable con compuerta (Etapa 8)

> **Estado:** la transformación deja cada publicación en staging, `validar_staging` la revisa y `publicar` la lleva
> al warehouse detrás de una compuerta en las vistas `bi`. Si el proceso muere a mitad, las vistas quedan bloqueadas
> (también después de reiniciar el metastore y Thrift) hasta que `recuperar` complete o revierta el cambio.
>
> **Quién la usa:**
> - El DAG ([`dag.md`](dag.md)) encadena la recuperación, la carga y la publicación. Sin Airflow, lo hace
>   `scripts/etapa2/carga-inicial.sh`.
> - Al abrir la compuerta, `superset_cache.invalidar()` borra la caché de Superset con la cuenta `svc_etl`
>   ([`seguridad.md`](seguridad.md)). Si `SUPERSET_URL` está vacío, no hace nada.
>
> **Dónde está:**
> - El código, en `olap/medicitas_olap/publicacion.py`, `recuperacion.py` y `superset_cache.py`. Las vistas, en
>   `olap/medicitas_olap/sql/bi/`.
> - Las pruebas, en `olap/tests/integracion/test_publicacion.py` y `scripts/etapa2/reinicio-ca1.sh`.

## 1. El problema

Publicar cambia muchas cosas a la vez: varias particiones del hecho, las cinco dimensiones y la cuarentena. Si un
lector consulta en el medio, puede ver el hecho nuevo con las dimensiones viejas, o un mes nuevo junto a otro viejo.
Si el proceso muere en el medio, el warehouse queda mezclado y nadie lo sabe.

**Sobrescribir los archivos no es atómico.** Escribir encima de `fact_cita/mes_atencion=2025-01/` borra los archivos
viejos y escribe los nuevos uno por uno. Una consulta que lista la carpeta en ese momento ve una parte de cada
versión, o ninguna. Y si el proceso muere, no queda ni la versión vieja ni la nueva.

La solución tiene tres piezas:

1. **Carpetas de versión inmutables.** Cada publicación escribe carpetas nuevas (`…/mes_atencion=2025-01/v000017`) y
   nunca toca las anteriores. Cambiar de versión es cambiar a qué carpeta apunta el metastore.
2. **Una compuerta.** Mientras se cambian los punteros, las vistas `bi`, que es lo único que leen Superset y los
   indicadores, responden un error claro: "publicación en curso; reintente".
3. **Una bitácora.** Cada paso queda anotado en `ctl` antes de seguir con el siguiente. Después de una caída se sabe
   exactamente qué se hizo y qué falta.

## 2. Los pasos

![Estados de la publicación](../../diagramas/png/etapa2-publicacion-logico-estados.png)

| # | Paso | Qué hace | Estado después |
|---|---|---|---|
| — | `transformar` (Etapa 6) | Escribe `staging/p000017/` y registra cada partición en PENDIENTE | PREPARANDO |
| 1 | `validar_staging` (Spark) | Revisa lo que **quedó escrito** (sección 3). Si falla, borra el staging | PREPARADA o FALLIDA |
| 2 | `cerrar_compuerta` | Bloquea las vistas `bi`, invalida la caché de Superset y espera el drenaje | PUBLICANDO |
| 3 | `aplicar_particiones` | Por partición: anota `ubicacion_anterior`, `os.rename` a la carpeta de versión (MOVIDA) y `ALTER TABLE … SET LOCATION` (APLICADA) | PUBLICANDO |
| 4 | `verificar_y_abrir` | Recuenta en una sesión **nueva** de Thrift (VERIFICADA), escribe `meta_carga` y `meta_ejecucion`, restaura las vistas, marca los lotes aplicados e invalida la caché | COMPLETADA |

![Carpetas, metastore y vistas](../../diagramas/png/etapa2-publicacion-fisico-carpetas-y-metastore.png)

El diagrama usa de ejemplo la publicación 17 sobre el mes 2025-01, y numera lo que pasa en el disco y en el metastore.

`os.rename` es atómico porque el staging y el warehouse están en el mismo volumen: la carpeta aparece entera en su
destino o sigue entera en el origen. Las dimensiones no tienen particiones: se mueven igual y cambian la ubicación de
la tabla.

## 3. Qué valida `validar_staging`

Valida los **archivos**, no el cálculo en memoria: una escritura cortada o una partición vacía por error se detecta
aquí. Arma en Spark el hecho que quedaría publicado (las particiones del staging más las vigentes que no se tocan) y
comprueba:

| Regla | Ejemplo de lo que rechaza |
|---|---|
| Conteos por partición iguales a los de `ctl` | Un archivo que no terminó de escribirse |
| `(clinica_id, cita_id)` único en el hecho completo | Una cita que quedó en dos meses |
| Campos obligatorios sin nulos | Una cita sin `profesional_sk` |
| Toda SK del hecho existe en su dimensión | Un `servicio_sk` que no está en `dim_servicio` |
| SK únicas (`claves.validar_unicidad`) | Una colisión de xxhash64 |
| Reglas SCD2 (`scd2.validar_vigencias`) y la versión cubre `creada_en_utc` | Dos versiones actuales de un profesional |
| **Conservación:** toda cita publicada en un mes que se reemplaza sigue presente, sin retroceder de versión | Una partición reconstruida que perdió una cita ajena al lote |

Si alguna falla, la publicación queda FALLIDA, se borra su staging y el mensaje trae el primer ejemplo de cada regla.
Nada visible cambió.

Hasta la Etapa 7, `ejecutar.aplicar` hacía las validaciones de SK y SCD2 en memoria. Ahora viven solo aquí, sobre lo
escrito, y la transformación quedó más liviana.

## 4. La compuerta

Cerrar la compuerta reemplaza cada vista `bi` con una definición **bloqueada**:

```sql
CREATE OR REPLACE VIEW bi.v_citas (clinica_codigo COMMENT '…', …) AS
SELECT CAST(raise_error('MediCitas: publicación en curso (pub 17); …') AS string) AS clinica_codigo, …
FROM (SELECT 1) t WHERE raise_error('…') IS NULL
```

- **Cada columna y el filtro dependen del error.** El filtro hace fallar `count(*)`, que no lee ninguna columna. Las
  columnas hacen fallar un `SELECT` aunque el optimizador quite el filtro. Como no lee ninguna tabla, falla igual
  con el hecho vacío.
- **Mismo esquema:** columnas, tipos y comentarios salen de `catalogo.columnas_bi`, que le pregunta a Spark
  (`DESCRIBE QUERY`) qué produce el `SELECT` de `sql/bi/`. Superset no ve un dataset distinto mientras está bloqueado.
- **Vive en el metastore,** así que sobrevive a un reinicio de Thrift o del metastore (`reinicio-ca1.sh`). Por eso
  `catalogo.crear()`, que corre en cada `docker compose up`, crea las vistas con `IF NOT EXISTS`: si las reemplazara,
  un reinicio abriría una compuerta que quedó cerrada por una caída.

**Drenaje.** Antes de mover particiones se espera, con un máximo de 60 s, a que Thrift no tenga consultas `RUNNING`
(API REST de su UI, `:4040/api/v1/applications/<id>/sql`). No es indispensable para la corrección: como las
versiones viejas no se borran al publicar, una consulta que ya estaba corriendo termina de leer la suya. Sirve para
que nadie arranque una lectura justo mientras cambian los punteros.

**Caché de relaciones.** Thrift corre con `spark.sql.filesourceTableRelationCacheSize=0`: no recuerda el listado de
archivos de una tabla. Así, la consulta siguiente al cambio de ubicación ya lee la carpeta nueva.

**Caché de Superset.** Se invalida al cerrar (nadie recibe un resultado viejo de la caché durante el cambio) y al
abrir (la primera consulta lee lo nuevo). Si la invalidación al abrir falla, la tarea falla: los tableros seguirían
mostrando datos viejos y eso tiene que verse.

## 5. Recuperación (`recuperacion.recuperar`)

Es la primera tarea de cada corrida. Mira la publicación en curso (como mucho hay una) y decide:

| Situación | Decisión | Resultado |
|---|---|---|
| Ninguna en curso | Nada | NADA |
| PREPARANDO o PREPARADA | No tocó el warehouse: borrar el staging | DESCARTADA (FALLIDA). Los lotes siguen pendientes |
| PUBLICANDO y cada partición está donde dice su estado (en staging si PENDIENTE, en su versión si ya se movió) | **Roll-forward:** bloquear de nuevo, aplicar lo que falta, verificar y abrir | COMPLETADA |
| PUBLICANDO con algo faltante | **Revertir:** cada partición APLICADA vuelve a su `ubicacion_anterior` (o se borra si era nueva), se borra lo movido y el staging, se abre | REVERTIDA. Los lotes siguen pendientes |

**¿Por qué preferir terminar antes que revertir?** Porque el staging ya pasó la validación: es una publicación
correcta a medio aplicar. Completarla deja el warehouse al día, y revertirla obligaría a transformar otra vez lo
mismo. Solo se revierte cuando completar es imposible.

Cada paso es idempotente. `aplicar_particiones` salta lo ya APLICADO y entiende una carpeta que se movió pero no
alcanzó a anotarse. `verificar_y_abrir` reescribe la misma partición de `meta_carga`. Por eso repetir la
recuperación, o caerse durante ella, no cambia el resultado.

## 6. `meta_carga` y `meta_ejecucion`

Thrift monta el volumen de solo lectura y no puede hacer `INSERT`. Por eso las dos tablas se particionan por
`publicacion_id`: cada publicación escribe su propia carpeta (`meta_carga/publicacion_id=17/`) con `pyarrow`, sin
arrancar Spark, y la registra con `ADD PARTITION`. Nunca se reescriben las filas anteriores.

- `meta_carga`: una fila por publicación, con los lotes, el corte del OLTP (`corte_hasta_seq`, `corte_en`), el
  momento en que se abrió la compuerta y los conteos de la transformación. `bi.v_ultima_carga` muestra la última.
- `meta_ejecucion`: las métricas de cada tarea de la corrida, copiadas de `ctl.metrica_tarea`. La usa el tablero de
  operación (Etapa 11).

## 7. Retención de versiones (`limpiar_versiones`)

Las carpetas viejas no se borran al publicar: sirven para los lectores en curso y para revertir. `limpiar_versiones`
deja las `conservar` (3 por defecto) más nuevas de cada tabla o partición y **siempre** la que el metastore tiene
vigente, aunque sea vieja (un mes que no se toca desde hace meses). Le pregunta al metastore, no a `ctl`, porque
es lo que de verdad leen las consultas.

## 8. Alternativa descartada

**Una tabla instantánea por publicación** (`fact_cita_p17`) y cambiar de golpe la vista que apunta a ella. El
cambio sería un solo `CREATE OR REPLACE VIEW`, sin compuerta ni bitácora por partición. Se descartó por dos motivos:

- **CA4 pide explícitamente que las consultas queden bloqueadas** durante una publicación interrumpida, no que sigan
  viendo la versión anterior.
- Cada publicación copiaría el hecho entero (todos los meses), cuando hoy solo se reescriben los meses afectados.
  Además, los nombres de tabla dejarían de ser estables para el diccionario y el rastreo.

## 9. Límites (se aceptan y se documentan)

- **El drenaje es de mejor esfuerzo:** pasados 60 s se sigue igual, y si la UI de Thrift no responde se sigue sin
  drenaje. Una consulta larga lee su versión vieja hasta terminar.
- **Aplicar una partición son dos sentencias** (`ADD IF NOT EXISTS PARTITION` y `SET LOCATION`), porque el `ADD` no
  cambia una partición que ya existe. Si el proceso muere entre ambas, la partición sigue MOVIDA en la bitácora y el
  roll-forward repite las dos.
- **La compuerta bloquea toda la base `bi`,** no solo los meses que cambian. Una publicación típica dura segundos.
- **La invalidación de Superset todavía no se probó contra un Superset real:** llega en la Etapa 11.

## 10. Comandos

```bash
docker compose exec airflow-scheduler python -m medicitas_olap recuperar          # NADA / COMPLETADA / REVERTIDA / DESCARTADA
docker compose exec airflow-scheduler python -m medicitas_olap validar-staging    # PREPARANDO -> PREPARADA (Spark)
docker compose exec airflow-scheduler python -m medicitas_olap publicar           # compuerta, particiones, verificación
docker compose exec airflow-scheduler python -m medicitas_olap limpiar-versiones --conservar 3
scripts/etapa2/reinicio-ca1.sh                                                    # CA1: el bloqueo sobrevive a reiniciar
```

## 11. Pruebas

Corren contra el metastore y el Thrift reales, con bases Hive propias de cada prueba (`wh_p<id>`, `bi_p<id>`). El
staging lo arma la prueba (lo que haría la transformación), así cada una ejercita solo el protocolo.

| Prueba | Qué demuestra |
|---|---|
| `test_publicacion_normal_actualiza_y_abre` | Dos publicaciones: versiones nuevas solo en los meses tocados, `ubicacion_anterior` anotada, staging borrado, `meta_carga` y `v_ultima_carga` al día |
| `test_vista_bloqueada_falla_en_toda_forma_de_consulta` | `SELECT *`, `count(*)`, `WHERE clinica_codigo`, `DISTINCT` y las otras dos vistas fallan con "publicación en curso", con el hecho vacío; `DESCRIBE` idéntico |
| `test_falla_tras_primera_particion_bloquea_consultas` | Una caída tras la primera partición deja `bi` bloqueada; `recuperar` da COMPLETADA y ninguna cita ajena al lote desaparece |
| `test_reversion_si_staging_danado` | Con una carpeta del staging borrada, `recuperar` da REVERTIDA y los lectores ven exactamente lo de antes |
| `test_validacion_rechaza_staging_que_pierde_citas` | Una partición que perdió una cita publicada no pasa la validación; FALLIDA sin efectos |
| `test_falla_en_transformacion_sin_efectos_visibles` | Si la transformación falla, `bi` sigue abierta con lo de antes y el lote sigue pendiente |
| `test_lote_vacio_publica_solo_meta` | Una publicación sin meses afectados no mueve el hecho y agrega su fila a `meta_carga` |
| `test_limpieza_no_borra_ubicaciones_vigentes` | Borra las versiones viejas y conserva la vigente aunque sea la más antigua |
| `test_bloqueo_persiste_tras_reinicio` | Con `reinicio-ca1.sh`: tras reiniciar metastore y Thrift, `bi` sigue bloqueada y `recuperar` completa |
