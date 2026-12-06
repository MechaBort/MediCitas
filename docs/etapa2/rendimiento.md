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
- **Comando reproducible:** `scripts/etapa2/rendimiento.sh`.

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
