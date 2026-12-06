# Experimento de rendimiento y optimización medida (Etapa 12)

Este documento presenta el generador sintético reproducible y la comparación controlada **antes/después** sobre el warehouse `wh_perf` (**E2-12**, **§4**, **CA8**, **R6**).

## 1. Conjunto de datos sintético y justificación del volumen

Se generó mediante [olap/generador/generar.py](../../olap/generador/generar.py) con `random.Random(semilla)` y se inyectó en el entorno aislado `perf` (`wh_perf` / `bi_perf`, sin contaminar el OLTP ni el tablero de `bi`) pasando por el **mismo** pipeline de transformación, validación y publicación que el warehouse principal:

- **Parámetros reproducibles:** `--semilla 42 --clinicas 5 --profesionales-por-clinica 12 --meses 36 --citas-por-dia-profesional 10 --dias-por-mes 20`.
- **Estructura:** 1 lote inicial (`lote_0_inicial`, 432 000 citas base + 5 clínicas, 60 profesionales, 20 servicios) + 3 lotes incrementales (`lote_1_inc`, `lote_2_inc`, `lote_3_inc`) con cambios de estado, reprogramaciones (`cita_origen_id`) y duplicados exactos, 100 % sintéticos y sin PII.
- **Volumen publicado en `wh_perf.fact_cita`:** **432 500 citas únicas** distribuidas en **36 particiones mensuales** (`2023-01` a `2025-12`), ocupando **35 MiB** en disco (`35 696 405` bytes de Parquet en `fact_cita`, ≈ 1 MiB por partición mensual).
- **Justificación del tamaño:** evita particiones diminutas (≈ 12 014 filas y ≈ 1 MiB por mes), permite transformar y publicar el warehouse completo en ~2 min dentro de los 4 GiB del contenedor `airflow-scheduler` y hace medible el costo de escaneo en Spark local (segundos, no milisegundos dominados por ruido).

## 2. Condiciones controladas del experimento

Evidencia de hardware en [evidencias/rendimiento/entorno.txt](evidencias/rendimiento/entorno.txt):

- **Entorno:** contenedor `airflow-scheduler` (Spark 3.5.7 en modo local, Java 17, `12` núcleos visibles, `~8 GiB` RAM en Docker Desktop / WSL2, `mem_limit: 4g` en el servicio).
- **Aislamiento entre variantes:** cada variante corre en su **propia JVM y sesión Spark** (`sesion.crear_sesion`) para evitar contaminación por JIT o metadatos en memoria entre A y B.
- **Limpieza entre corridas:** `CLEAR CACHE` antes de cada ejecución.
- **Repeticiones:** 1 corrida de calentamiento (`es_calentamiento=true`, excluida de media y desviación) + **5 corridas medidas** por variante (el enunciado exige al menos 3).
- **Entorno perf limpio:** antes de generar, el script reinicia el entorno perf (`python -m medicitas_olap reiniciar --entorno perf --confirmar`): borra `wh_perf`, `bi_perf`, su crudo, su staging y sus filas en `ctl`, sin tocar el warehouse principal. Sin este paso, una corrida anterior con otros parámetros (por ejemplo, la rápida de `probar.sh`) dejaba datos que se mezclaban con los nuevos; ver la sección 6.
- **Comando reproducible:** `scripts/etapa2/rendimiento.sh` (`ORDEN=BA` invierte el orden de las variantes; `GENERAR=0` repite la medición sin regenerar los datos).

## 3. Cuello de botella identificado y variantes comparadas

Se midió el **indicador a)** (*cantidad de citas por estado y mes local*) para la clínica `PERF-01` en el trimestre `2024-01` a `2024-03` sobre `bi_perf.v_citas`:

- **Variante A (inicial, sin poda de particiones):** filtra únicamente por `fecha_atencion BETWEEN DATE '2024-01-01' AND DATE '2024-03-31'`. Aunque `mes_atencion` es una derivación directa de `fecha_atencion`, Spark no infiere un predicado sobre la columna de partición: en [plan_A.txt](evidencias/rendimiento/plan_A.txt) el nodo `Scan parquet spark_catalog.wh_perf.fact_cita` no muestra `PartitionFilters` y lee **los 36 archivos Parquet (35 696 405 bytes)**.
- **Variante B (optimizada, con poda explícita):** añade `AND mes_atencion BETWEEN '2024-01' AND '2024-03'`. En [plan_B.txt](evidencias/rendimiento/plan_B.txt) aparece:
  ```text
  Location: InMemoryFileIndex [file:/data/medicitas/warehouse/wh_perf.db/fact_cita/mes_atencion=2024-01/v000016, ... 2 entries]
  PartitionFilters: [isnotnull(mes_atencion#62), (mes_atencion#62 >= 2024-01), (mes_atencion#62 <= 2024-03)]
  ```
  Spark poda 33 de las 36 particiones y lee únicamente **3 archivos Parquet (2 954 962 bytes)** — una reducción del **91.7 %** en archivos y volumen escaneado.

## 4. Resultados medidos y verificación de equivalencia

Datos crudos en [evidencias/rendimiento/mediciones.csv](evidencias/rendimiento/mediciones.csv) y resumen en [evidencias/rendimiento/resumen.json](evidencias/rendimiento/resumen.json).

| Variante | Archivos leídos (`numFiles`) | Bytes escaneados (`filesSize`) | Calentamiento (s) | Corridas medidas (s) | Media (s) | Desv. estándar (s) | Mín / Máx (s) | Hash SHA-256 resultado |
|---|---|---|---|---|---|---|---|---|
| **A (sin poda)** | 36 | 35 696 405 (34.04 MiB) | 5.7457 | 1.5325, 1.4154, 1.3543, 1.1588, 1.0165 | **1.2955** | 0.2065 | 1.0165 / 1.5325 | `e8e9a5b17d62…` |
| **B (con poda)** | 3 | 2 954 962 (2.82 MiB) | 3.2444 | 0.9858, 0.8246, 0.7923, 0.8018, 0.6136 | **0.8036** | 0.1322 | 0.6136 / 0.9858 | `e8e9a5b17d62…` |

- **Equivalencia de resultados:** `hash_A == hash_B` (`resultados_equivalentes: true`). Ambas variantes devuelven exactamente las mismas filas y conteos.
- **Ganancia medida:** **1.61× más rápida** (**37.97 % menos tiempo** en promedio sobre las 5 corridas medidas; y **1.77×** en la corrida fría de calentamiento, de `5.75 s` a `3.24 s`).

## 5. Análisis: calentamiento, cachés, dispersión y limitaciones

1. **Calentamiento (por qué se descarta la primera ejecución):** la corrida 1 (`5.75 s` en A, `3.24 s` en B) incluye la resolución inicial del catálogo contra Hive Metastore, la compilación JIT de la JVM, la inicialización de los ejecutores locales y la primera lectura desde disco. Incluirla sesgaría artificialmente la media y dispararía la desviación estándar.
2. **Efecto de las cachés:** `CLEAR CACHE` vacía las cachés internas de Spark entre corridas, pero **no** vacía la *page cache* del sistema operativo ni la compilación JIT de la JVM. Por eso los tiempos tienden a descender ligeramente de la corrida 2 a la corrida 6 (`1.53 s → 1.02 s` en A; `0.99 s → 0.61 s` en B), y por eso el ahorro en tiempo (38 %) es menor que el ahorro en bytes leídos (91.7 %): una parte fija del tiempo en Spark local corresponde a planificación de Catalyst, lectura de las 4 dimensiones pequeñas (broadcast joins) y overhead de tareas. Con volúmenes mayores que excedan la *page cache* o en almacenamiento remoto, la ganancia se acercaría a la proporción 12:1 de bytes leídos.
3. **Dispersión:** la desviación estándar (`±0.21 s` en A y `±0.13 s` en B) refleja la variabilidad propia de una máquina compartida con otros contenedores de la pila (PostgreSQL, Airflow, Superset, Thrift) y recolecciones de basura de la JVM. Aun así, incluso la peor corrida medida de B (`0.9858 s`) es más rápida que la mejor corrida medida de A (`1.0165 s`), sin solapamiento entre distribuciones.
4. **Limitaciones declaradas:**
   - **Una sola máquina y Spark local:** no modela latencia de red ni paralelismo distribuido de un clúster.
   - **Filtro en el tablero Superset:** el filtro nativo de tiempo en Superset filtra por `fecha_atencion` (sin generar automáticamente el predicado redundante sobre `mes_atencion`). No se creó un dataset virtual con plantillas Jinja para inyectar `mes_atencion` porque la decisión de seguridad de la Etapa 11 (`ENABLE_TEMPLATE_PROCESSING=False`, ver [seguridad.md](seguridad.md)) prioriza minimizar la superficie de evasión de RLS sobre un dataset físico; en cambio, las consultas Spark SQL de los indicadores (`olap/medicitas_olap/sql/indicadores/*.sql`) sí filtran directamente por `mes_atencion BETWEEN :desde AND :hasta` y aprovechan la poda en todo momento.

## 6. Repetición en una segunda máquina y control del orden (revisión de la entrega)

Las secciones 1 a 5 son la corrida de Fabricio. El experimento se repitió el 2026-12-06 en la máquina de Sebastián
(Linux nativo, 8 núcleos, 15 GiB de RAM, Docker 29.10.1, sin WSL2), en los dos órdenes, para comprobar que se
reproduce y para separar el efecto del orden del de la poda:

```bash
EVIDENCIAS=docs/etapa2/evidencias/rendimiento/maquina2-AB scripts/etapa2/rendimiento.sh
ORDEN=BA GENERAR=0 EVIDENCIAS=docs/etapa2/evidencias/rendimiento/maquina2-BA scripts/etapa2/rendimiento.sh
```

Evidencias en [maquina2-AB/](evidencias/rendimiento/maquina2-AB/) y [maquina2-BA/](evidencias/rendimiento/maquina2-BA/)
(la segunda no regenera los datos, por eso no tiene `volumen.txt`).

**Los datos y el resultado se reproducen exactamente.** La transformación aplicó las mismas 432 500 citas, sin
cuarentena ni conflictos (`leidos=434300, aplicados=432500, duplicados=300, obsoletos=1500`), y los dos órdenes dan el
mismo hash que la primera máquina (`e8e9a5b17d62…`), con los mismos archivos y bytes: A lee 36 archivos
(35 696 405 bytes) y B lee 3 (2 954 962 bytes), con el mismo `PartitionFilters` en el plan.

| Orden | Variante | Calentamiento (s) | Corridas medidas (s) | Media (s) | Desv. (s) | Ganancia |
|---|---|---|---|---|---|---|
| AB | A | 4.1369 | 1.5280, 1.2548, 1.0266, 0.9986, 0.8907 | 1.1398 | 0.2543 | 1.18× (15.0 % menos) |
| AB | B | 3.5479 | 1.1097, 1.0216, 1.0479, 0.9569, 0.7105 | 0.9693 | 0.1547 | |
| BA | B | 3.3529 | 1.0445, 0.8738, 0.7202, 0.6809, 0.7071 | 0.8053 | 0.1535 | 1.71× (41.4 % menos) |
| BA | A | 4.5152 | 1.7407, 1.6900, 1.2312, 1.0410, 1.1718 | 1.3749 | 0.3188 | |

Con las 10 corridas medidas de cada variante juntas: A promedia **1.2573 s** (±0.2988) y B **0.8873 s** (±0.1691), es
decir **1.42× (29.4 % menos tiempo)**; con medianas, 1.2015 s contra 0.9154 s (1.31×).

Qué muestra la repetición:

1. **La reducción de lectura es exacta y no depende de la máquina:** 91.7 % menos bytes en las dos máquinas y en los
   dos órdenes. Es la parte del resultado que se puede afirmar sin reservas.
2. **La ganancia en tiempo es real, pero su tamaño depende del orden y del ruido.** En las dos máquinas B gana en
   promedio, entre 1.18× y 1.71×. Con 5 repeticiones, la dispersión (±0.25 a ±0.32 s en A) es del mismo orden que la
   diferencia. En esta máquina las distribuciones se solapan: la peor corrida de B en el orden AB (1.11 s) es más lenta
   que la mejor de A (0.89 s). Por eso la observación 3 de la sección 5, que no se solapaban, vale para la primera
   máquina y no en general.
3. **El orden no explica la diferencia en el sentido esperado.** Si calentar la caché del sistema operativo favoreciera
   a la segunda variante, B debería ganar más en AB, y pasó lo contrario. La variación entre corridas pesa más que el
   orden. Para afirmar una cifra de tiempo más estable habría que subir las repeticiones (`REPETICIONES=20`) o alternar
   A y B dentro de una misma corrida; queda como mejora posible.
4. **Un error de la primera repetición:** la primera vez, el resultado no coincidió con el de la primera máquina
   (hash `26629fad…`, 31 390 966 bytes). `wh_perf` conservaba los profesionales de la corrida rápida de `probar.sh`
   (3 clínicas × 4 profesionales, mismos ids) con otra clínica, y la regla `CLINICA_INCONSISTENTE` mandó a cuarentena
   58 061 citas: PERF-01 mostraba un tercio de las suyas. A y B leían los mismos datos incompletos, así que el hash de
   las dos coincidía y nada avisaba. Desde entonces el script reinicia perf antes de generar (sección 2), y las cifras
   de esta sección son las de la corrida ya corregida.

