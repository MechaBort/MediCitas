# Estado de la Etapa 2 y traspaso de trabajo

Este documento es el punto de partida para quien retome el trabajo, sea una persona o su asistente de IA. Dice qué está
hecho de verdad, en qué se apartó lo construido del plan, qué quedó pendiente y cómo trabaja el equipo. Se actualiza al
cerrar cada etapa (regla 7 del protocolo de `PLAN-ETAPA2.md`).

**Última actualización:** 2026-12-05, al cerrar la Etapa 7.

## Si eres un asistente de IA, empieza aquí

Lee en este orden antes de proponer o escribir nada:

1. `CLAUDE.md`, en la raíz: el protocolo, el mapa del repo, los comandos y las convenciones de documentación.
   Claude Code lo carga solo.
2. Este archivo completo.
3. `PLAN-ETAPA2.md`: el protocolo de ejecución (al inicio), las decisiones de arquitectura, las restricciones globales
   y, después, la etapa que toca. Las etapas terminadas tienen un bloque *Resultado* con lo que cambió respecto al texto
   original.
4. `docs/etapa2/guia-estudio-etapas-0-4.md`: la explicación en lenguaje sencillo de lo construido.
5. `docs/etapa2/modelo-dimensional.md`: la estrella del warehouse.
6. `docs/etapa2/transformacion.md`: cómo se valida, se fusiona y se carga cada lote; y `docs/etapa2/scd2.md`: las
   versiones de `dim_profesional` (Etapa 7).
7. `docs/etapa2/cambios-oltp.md` y `docs/etapa2/extraccion.md`: el contrato del OLTP y la extracción.
8. El código de `olap/medicitas_olap/` y sus pruebas en `olap/tests/`. Los docstrings explican el porqué de cada
   decisión.

Si este archivo, el plan y el código no coinciden sobre algo ya construido, manda el código y después este archivo. El
enunciado oficial es `PY-Etapa2-OLAP-1.pdf`, en la raíz del repo (ignorado por git; pedirlo al equipo si falta).

`CLAUDE.md` se versiona desde la corrección de la documentación de la Etapa 1. `.gitignore` sigue excluyendo
`AGENTS.md` y `.claude/`: si tu herramienta usa `AGENTS.md`, créalo localmente con una línea: *"Lee primero `CLAUDE.md`
y `docs/etapa2/ESTADO.md`"*.

## Estado por etapa

| Etapa | Qué es | Responsable | Estado | PR |
|---|---|---|---|---|
| 0 | Andamiaje, tag `etapa1` | Sebastián | Hecha | #1 |
| 1 | Infraestructura (Spark, Hive, Thrift, Airflow, Superset) | Sebastián | Hecha | #3 |
| 2 | Contrato de extracción en el OLTP | Sebastián | Hecha | #4 |
| 3 | Base de control `ctl` y utilidades | Sebastián | Hecha | #5 |
| 4 | Extracción por lotes recuperable | Sebastián | Hecha | #6 |
| 5 | Catálogo y modelo dimensional | Emmanuel | Hecha | #9 |
| 6 | Transformación y carga inicial al warehouse | Emmanuel | Hecha | #10 |
| 7 | SCD tipo 2 en `dim_profesional` | Sebastián (continuó la de Emmanuel) | Hecha (falta el PR) | |
| 8 | Publicación recuperable con compuerta | Sebastián | **Siguiente** | |
| 9 | DAG de Airflow | Emmanuel | Pendiente | |
| 10 | Indicadores y conjunto de control | Emmanuel | Pendiente | |
| 11 | Superset | Fabricio | Pendiente | |
| 12 | Rendimiento | Emmanuel | Pendiente | |
| 13 | Suite de aceptación | Fabricio | Pendiente | |
| 14 | Documentación, video y entrega | Todos | Pendiente | |

**Verificación al cerrar la Etapa 7:**
- **Pruebas pytest:** 97/97 en 23 min 45 s, en el proyecto aislado `mc-scd2` (`tests/unit` y `tests/integracion`,
  sin `test_catalogo.py`, que necesita Thrift y no se tocó). Son las 88 anteriores sin el catálogo más 9 nuevas: 8
  unitarias en `test_scd2.py` y 1 E2E en `test_scd2_e2e.py`, contra el OLTP real.
- **E2E:** cita A, nueva especialidad en el OLTP, cita B: A queda en la versión 1900, B en la versión nueva;
  cancelar A no la mueve y repetir el cambio no crea una tercera versión.
- **No hizo falta** la regresión de la Etapa 1, porque no se tocó el OLTP.
- **Pendiente:** regenerar `matriz-trazabilidad.md` y `evidencias/junit-olap.xml` con `scripts/etapa2/pruebas.sh`
  sobre la pila completa (incluye `test_catalogo.py`).

**Verificación al cerrar la Etapa 6:**
- **Pruebas pytest:** 90/90 (`scripts/etapa2/pruebas.sh`, 6 min 39 s): las 63 anteriores y 27 nuevas, 24 unitarias y
  3 de integración.
- **Carga inicial real** (`scripts/etapa2/carga-inicial.sh`, después de `docker compose up --build -d`):
  - el lote 1 tiene la ventana `(0, 4078]` y 4060 citas;
  - la publicación 1 cubre 13 meses locales, de `2026-10` a `2028-11`, sin cuarentena ni inferidos.
- **Comprobación por Thrift, en una sesión nueva:**
  - `count(*)` de `wh.fact_cita` = 4060, igual que el lote;
  - todas las dimensiones tienen filas y ningún hecho queda sin la suya;
  - 29 citas tienen fecha local distinta de la fecha UTC;
  - las ubicaciones son `…/vNNNNNN`.
- **No hizo falta** la regresión de la Etapa 1, porque no se tocó el OLTP.

**Verificación al cerrar la Etapa 5:**
- **Pruebas pytest:** 63/63 (`scripts/etapa2/pruebas.sh`): las 53 anteriores y 10 nuevas, 8 unitarias y 2 de
  integración.
- **Arranque:** con `docker compose up --build -d` desde cero, `olap-init` crea las 8 tablas en `wh` y en `wh_perf`.
- **Catálogo:** `DESCRIBE TABLE EXTENDED wh.fact_cita`, en una sesión nueva de Thrift, muestra `Type EXTERNAL`,
  `Provider parquet`, la partición `mes_atencion` y la ubicación `file:/data/medicitas/warehouse/wh.db/fact_cita`.
- **No hizo falta** la regresión de la Etapa 1, porque no se tocó el OLTP.

**Verificación al cerrar la Etapa 4:**
- **Pruebas pytest:** 53/53 (`scripts/etapa2/pruebas.sh`).
- **Regresión de la Etapa 1:** 167/167 en el proyecto aislado (`scripts/etapa2/regresion-etapa1.sh`).
- **Prueba de humo:** completa (`scripts/etapa2/humo.sh`).
- **Carga inicial real:** lote 1, ventana `(0, 4046]`, 4030 citas.

La matriz requisito–prueba está en `docs/etapa2/matriz-trazabilidad.md`.

## Cómo levantar y comprobar que todo está bien

```bash
cp .env.example .env                       # si no existe
docker compose up --build -d               # OLTP + capa analítica; ~2 min con las imágenes ya descargadas
docker compose ps                          # todo "healthy"; db-migrate, volume-init, olap-init, airflow-init y superset-init en "Exited (0)"
scripts/etapa2/humo.sh                     # Parquet → metastore → sesión nueva de Thrift → reinicio
scripts/etapa2/pruebas.sh                  # pytest completo; actualiza la matriz y evidencias/junit-olap.xml
scripts/etapa2/carga-inicial.sh            # carga inicial real (falla si ya se hizo: usar "incremental")
```

- **Interfaces:** Airflow en http://localhost:8081 y Superset en http://localhost:8088. En ambos el usuario es `admin`
  con contraseña `admin_dev` (valores de `.env.example`).
- **Recursos:** la pila completa usa ~3 GiB de RAM en reposo y ~5–6 GiB durante un job.
- **Empezar de cero:** `scripts/etapa2/limpiar.sh`, que borra todos los volúmenes.

## Qué existe hoy (interfaces reales)

Todo el código Python está en el paquete `olap/medicitas_olap/`. Se instala en la imagen de Airflow, así que los jobs
corren con `docker compose exec airflow-scheduler python -m medicitas_olap <comando>`, y en la imagen de pruebas.

| Módulo | Para qué sirve | Interfaz pública |
|---|---|---|
| `config` | Rutas y bases | `ENTORNOS["principal" \| "perf"]` → `Entorno(nombre, base_hive, raiz)` con `.raw`, `.staging` y `.dir_base`; `.ruta_staging(pub, tabla, particion="")` → `staging/p000017/tabla[/particion]` y `.ruta_publicada(pub, tabla, particion="")` → `<dir_base>/tabla[/particion]/v000017`; `nombre_publicacion(17) -> "p000017"` y `nombre_version(17) -> "v000017"`; `BASE_BI = "bi"`; `uri(ruta)` antepone `file:` |
| `sesion` | Sesión Spark de los jobs | `crear_sesion(app) -> SparkSession`: modo local, Hive habilitado y configuración de `olap/conf/spark/` (UTC, sin caché de relaciones) |
| `thrift` | SQL contra el Spark Thrift Server (PyHive) | `ejecutar(sql, base="default") -> None` para DDL y ALTER; `consultar(sql, base="default") -> list[tuple]`. Cada llamada abre una sesión **nueva** |
| `catalogo` | Catálogo Hive y lectura del DDL (`sql/ddl/*.sql`, dentro del paquete) | `crear(entorno=None)` crea las bases y las 8 tablas en `wh` y `wh_perf`, idempotente: primero la carpeta, después el DDL por Thrift. `tablas()`, `columnas(tabla) -> [(nombre, TIPO)]` y `particion(tabla)` leen el DDL, sin servicios. `describir(tabla, base) -> Descripcion(columnas, particion, detalle)` lee el metastore. `diccionario(entorno) -> str`. Las vistas `bi` (y `columnas_bi`) llegan en la Etapa 8 |
| `transformacion.claves` | Claves sustitutas deterministas | `sk(*cols) -> Column` = `xxhash64(concat_ws('\|', …))`, con un marcador para los nulos; `validar_unicidad_sk(df, sk, clave)` lanza `ColisionSK`; `validar_unicidad([(nombre, df, sk, clave), …])` hace lo mismo con varias tablas en una sola consulta |
| `transformacion.dimensiones` | Dimensiones (Spark) | `DIMENSIONES["clinica" \| "servicio" \| "profesional"]` → `Dimension(tabla, clave, sk, pendientes, scd2)`; `alinear(df, tabla)` (columnas y tipos del DDL); `construir_scd1(instantanea, previa, clave_natural, sk, expresion=None)` (SCD tipo 1 de clínica y servicio; `expresion` es una SK que no sale solo de la clave, y desde la Etapa 7 nadie la pasa); `miembros_inferidos(claves_faltantes, dim)`; `rango_fechas(df, columnas)`; `dim_fecha(spark, desde, hasta)`; `clave_fecha(fecha) -> yyyymmdd`; `dim_estado(spark)`; `ESTADOS` |
| `transformacion.validacion` | Validación y cuarentena | `validar_citas(crudas, dims) -> (validas, rechazadas)`: tipa con `try_cast` y pone el primer motivo que falla (tabla en [`transformacion.md`](transformacion.md#3-validación-y-cuarentena)); `validar_dimension(crudas, entidad, tabla, clave, marcas_de_tiempo=()) -> (validas, rechazadas)` (`marcas_de_tiempo`: campos que la tabla no guarda pero hacen falta, obligatorios y TIMESTAMP; profesionales pasa `cambio_en`); `a_cuarentena(...)` deja cualquier rechazo con las columnas de `wh.cuarentena`; clases `INVALIDO` y `CONFLICTO` |
| `transformacion.hechos` | Normalización al hecho | `normalizar(validas, dim_clinica) -> DataFrame` con las columnas de `fact_cita` (fechas locales por clínica, SK de las dimensiones, banderas de estado, `hash_contenido`); `profesional_sk` sale vacía; `asignar_profesional_sk(hechos, dim_profesional)` la llena con la versión vigente al crear la cita (`vigente_desde ≤ creada_en_utc < vigente_hasta`); `hash_contenido()` |
| `transformacion.scd2` | SCD tipo 2 de `dim_profesional` (Etapa 7) | `instantaneas(validas)` (una fila por profesional y lote, con `atributos_hash`); `fusionar(previa, instantaneas) -> ResultadoSCD2(dim, nuevas_versiones[profesional_id, vigente_desde])`; `validar_vigencias(dim)` y `validar_asociacion(hechos)` lanzan `VigenciaInvalida`. Detalle en [`scd2.md`](scd2.md) |
| `transformacion.fusion` | Orden total por `(version, hash_contenido)` | `deduplicar(entrantes) -> Deduplicacion(unicas, duplicados, obsoletos, conflictos)`; `resolver(unicas, existentes) -> Resolucion(ganadoras, sin_cambio, obsoletas, conflictos, desplazadas, particiones)`; `reconstruir_particiones(existentes, ganadoras, particiones)`; `reemplazar_particiones(fact, nuevas, particiones)`; `particiones_reasociadas(existentes, nuevas_versiones) -> [mes]` (meses publicados con citas que una versión nueva del profesional obliga a reasociar) |
| `transformacion.ejecutar` | La corrida completa | `aplicar(spark, citas_crudas, dims_crudas, previo: Estado) -> Resultado(fact, particiones, dimensiones, cuarentena, conteos)`, sin E/S (las particiones son las de las citas ganadoras más las reasociadas por el SCD2); `transformar(spark, control, run_id, entorno, lotes=None) -> publicacion_id \| None`: lee los lotes pendientes y el estado publicado, escribe `staging/pNNNNNN/` y deja la publicación PREPARADA. `Estado.vacio(spark)` y `Estado.leer(spark, base)`; `publicado(previo, resultado)` (estado después de publicar, para las pruebas) |
| `inyeccion` | Lotes armados a mano | `inyectar_lote(dir_jsonl, control, run_id, raiz_raw, modo="inyeccion") -> lote_id`: copia `<entidad>.jsonl` sin interpretarlo, escribe el manifiesto y deja el lote LISTO sin mover el punto de control. `citas.jsonl` es obligatorio |
| `publicacion` | Publicación **mínima y temporal** | `publicar_minimo(control, entorno, publicacion=None) -> publicacion_id`: mueve cada carpeta de staging a su versión y cambia la ubicación en el metastore. Sin compuerta ni recuperación: la Etapa 8 la reemplaza |
| `ctl` | Base de control (`olap-db`, base `medicitas_ctl`, esquema `ctl`) | `migrar(dsn, esquema)`; clase `Control(dsn, esquema)`, detallada debajo |
| `bloqueo` | Una sola corrida a la vez | `with exclusion_etl(control):` lanza `EjecucionSolapada` si otra corrida tiene el bloqueo |
| `fallas` | Fallas inyectadas para las pruebas | `punto_de_falla(nombre)`: falla solo con `MEDICITAS_PERMITIR_FALLAS=1` y `MEDICITAS_FALLA=nombre` |
| `metricas` | Conteos por tarea | `Conteos(leidos, aplicados, sin_cambio, duplicados, obsoletos, conflictos, cuarentena, inferidos).verificar()` comprueba que la suma de destinos sea igual a `leidos` |
| `esquemas` | Contrato del crudo | `ENTIDADES` (entidad → vista y columnas); `CRUDO[entidad]` es el esquema de lectura (todo STRING más `_registro_corrupto`); `FORMATO_TIMESTAMP` |
| `manifiesto` | Manifiesto de cada lote | `escribir_atomico`, `leer`, `validar(dir) -> ResultadoValidacion(errores, filas, valido)`, `archivos_de_datos`, `describir_archivo` |
| `extraccion` | Extracción por lotes | `extraer(spark, control, run_id, modo, raiz_raw, oltp_dsn, al_cortar=None) -> lote_id`; `validar_lote_crudo(control, run_id, lote_id)`; `nombre_lote(id) -> "lote000042"` |
| `humo` | Prueba de humo | Lo usa `scripts/etapa2/humo.sh` |

Métodos de `Control`:
- **Punto de control:** `checkpoint()`.
- **Ciclo de vida del lote:** `crear_lote(modo, run_id) -> (lote_id, desde)`,
  `cerrar_lote(lote_id, hasta, corte_en, filas, ruta)`, `marcar_lote_listo_y_avanzar(lote_id)` y
  `descartar_lote(lote_id, motivo)`.
- **Consultas sobre lotes:** `lotes_pendientes(modos=None) -> [lote_id]` (LISTO, sin aplicar, en orden; `modos` filtra
  por modo, y `transformar` separa así los lotes `perf` de los demás), `lotes_en_extraccion()`,
  `ultimo_lote_escrito()` y `lote(lote_id) -> dict`.
- **Publicación (Etapa 6):** `crear_publicacion(run_id, lotes) -> id` (PREPARANDO; lanza `PublicacionEnCurso` si ya
  hay otra abierta), `publicacion(id)`, `publicacion_en_curso()`, `estado_publicacion(id, estado)`,
  `registrar_particion(pub, tabla, particion, anterior, nueva, filas)` (PENDIENTE), `marcar_particion(pub, tabla,
  particion, estado)`, `particiones(pub)` y `marcar_lotes_aplicados(pub)`.
- **Métricas:** `registrar_metrica(run_id, tarea, conteos, inicio, fin, estado, intento=1, detalle=None)`.

Las tablas de control son `checkpoint`, `lote`, `publicacion`, `publicacion_particion`, `ejecucion`, `metrica_tarea` y
`migracion` (`olap/medicitas_olap/migraciones/V001__ctl.sql`).

Comandos del CLI (`python -m medicitas_olap ...`): `inicializar` (lo usa `olap-init`), `ctl --migrar`,
`catalogo --crear`, `diccionario [--entorno]`, `extraer --modo inicial|incremental [--run-id]`,
`validar-crudo [--lote N] [--run-id]`, `transformar [--entorno] [--lotes 1,2] [--run-id]`,
`publicar [--entorno] [--publicacion N]`, `inyectar DIRECTORIO [--modo inyeccion|perf] [--entorno] [--run-id]` y
`humo ...`.

El warehouse (Etapa 5) es la estrella de [`modelo-dimensional.md`](modelo-dimensional.md):
- **las tablas:** `fact_cita`, que está particionada por `mes_atencion`; `dim_clinica`, `dim_servicio`,
  `dim_profesional`, `dim_fecha` y `dim_estado`; `cuarentena`, particionada por `lote`; y `meta_carga`;
- **su estado:** desde la Etapa 6 están cargadas con el lote inicial, salvo `meta_carga`, que llena la Etapa 8. Cada
  partición y cada dimensión vive en una carpeta de versión, `…/wh.db/fact_cita/mes_atencion=2025-03/v000001`, y el
  metastore apunta a ella.

El diccionario está en [`diccionario-warehouse.md`](diccionario-warehouse.md). Se genera desde el catálogo con
`docker compose exec -T airflow-scheduler python -m medicitas_olap diccionario > docs/etapa2/diccionario-warehouse.md`.

Cómo es un lote crudo real, por ejemplo `/data/medicitas/raw/lote000001/`:
- Una carpeta por entidad (`citas`, `clinicas`, `profesionales`, `servicios`) con archivos `part-*.json.gz`
  (JSON Lines). Las marcas de tiempo están en UTC con microsegundos y los nulos se escriben explícitos.
- Un `_MANIFIESTO.json` con la ventana, el esquema, las filas y el SHA-256 de cada archivo.
- Las citas traen el último estado confirmado (`reservada`, `atendida`, `ausente`, `cancelada` o `reprogramada`),
  `version` y `change_seq`. Las dimensiones son una instantánea completa.

## Desviaciones respecto al plan

| Lo que decía el plan | Lo que se hizo | Por qué |
|---|---|---|
| Conexiones `AIRFLOW_CONN_*` y conexión `spark_local` (Etapa 1) | No existen. Los jobs leen `MEDICITAS_OLTP_DSN`, `OLAP_CTL_DSN` y `THRIFT_HOST` del entorno del contenedor | Más simple, y el CLI ya crea su sesión Spark. La Etapa 9 lanza los jobs con `BashOperator` (`append_env=True`) y `python -m medicitas_olap ...` |
| `volume-init` con alpine | Usa la imagen de Airflow como root | Evita descargar otra imagen |
| `olap-tests` y el marcador `req` en la Etapa 3 | Se crearon en la Etapa 2 | Las pruebas del contrato los necesitaban |
| Migraciones en `olap/ctl/migraciones/` | `olap/medicitas_olap/migraciones/` | Viajan dentro del paquete instalado |
| `olap-init` ejecuta `catalogo --crear` | Ejecuta `inicializar` (migra `ctl` y luego crea el catálogo) | Un solo comando de arranque |
| `thrift.ejecutar(sql) -> list[tuple]` | `ejecutar()` sin resultado y `consultar()` con filas | PyHive falla si se le piden filas a un DDL de Spark |
| Base `medicitas_ctl_test` para las pruebas | Fixture `control`: un esquema temporal por prueba, que se borra al terminar | No requiere permiso para crear bases |
| `extraer(run_id, modo)` | `extraer(spark, control, run_id, modo, raiz_raw, oltp_dsn, al_cortar=None)` | Inyectar dependencias permite probarlo con una base y una carpeta temporales |
| DDL en `olap/sql/ddl/{00_bases,10_dimensiones,20_hechos,30_meta}.sql` | `olap/medicitas_olap/sql/ddl/{10_dimensiones,20_hechos,30_meta}.sql`; las bases siguen en `catalogo.BASES` | La imagen solo instala el paquete (misma razón que las migraciones de `ctl`) |
| `catalogo.columnas_bi(vista)` en la Etapa 5 | Pasa a la Etapa 8. En la 5 está `catalogo.columnas(tabla)`, que lee el DDL; `columnas_bi` seguirá el mismo patrón | Las vistas `bi` se crean en la Etapa 8 |
| `fact_cita` con `fecha_atencion` y `fecha_creacion` | Además `fecha_atencion_sk` y `fecha_creacion_sk` (yyyymmdd) | Los dos roles de `dim_fecha` se unen por clave |
| `dim_fecha` y `dim_estado` "con datos" | Se **construyen** con `dimensiones.dim_fecha` y `dim_estado`, pero se escriben en la Etapa 6, junto con las demás dimensiones | Esta etapa no escribe datos: la escritura pasa por staging y publicación |
| Reproceso por `meses` en la Etapa 6 | Pasa a la Etapa 9, junto con el parámetro del DAG | Decisión del responsable: la Etapa 6 ya era grande, y el reproceso solo tiene sentido con el DAG |
| `ejecutar.transformar(run_id, lotes)` | `aplicar(spark, citas, dims, previo) -> Resultado` sin E/S, y `transformar(spark, control, run_id, entorno, lotes=None)` alrededor | `aplicar` se prueba unitario; las dependencias se inyectan, como en `extraer` |
| `fusion.deduplicar -> (unicas, conflictos)` | Devuelve 4 conjuntos: únicas, duplicados, obsoletos y conflictos. `resolver` agrega las filas *desplazadas* | Los conteos necesitan cada destino por separado |
| `fusion.reconstruir_particion` (una) | `reconstruir_particiones` (todas las afectadas juntas) | Una sola escritura con `partitionBy` |
| Punto de falla `transformacion.tras_primera_particion` | `transformacion.staging_parcial`, después de escribir el hecho y antes de las dimensiones | El hecho se escribe con una sola escritura, no partición por partición |
| `publicacion_particion.ubicacion_anterior` al preparar | Se registra vacía; `ubicacion_nueva` ya es la ruta final `…/vNNNNNN` | La anota la Etapa 8, que es la que mueve con bitácora |
| Diagrama del flujo de transformación | No se hizo | Decisión del responsable: no hacía falta para esta etapa |
| Etapa 7 a cargo de Emmanuel | La hizo Sebastián, sobre el código de Emmanuel (Emmanuel va como coautor del commit) | Decisión del equipo para avanzar |
| Validaciones SCD2 en `publicacion.validar_staging` | Viven en `scd2.py` (`validar_vigencias`, `validar_asociacion`) y las llama `ejecutar.aplicar` | `validar_staging` es de la Etapa 8, que solo tiene que llamarlas |
| `bi.v_citas` con `profesional_nombre` (actual) y `especialidades_al_crear` (histórica) en la Etapa 7 | Pasa a la Etapa 8 | Las vistas `bi` se crean en la Etapa 8 |
| Prueba E2E del SCD2 "ejecutando el pipeline" | Cada corrida extrae del OLTP real, valida el lote y transforma; lo publicado se encadena en memoria con `ejecutar.publicado` | La publicación con compuerta es de la Etapa 8; lo que prueba la E2E son las fechas reales del OLTP |
| `scd2.fusionar(previa, instantanea)` con la instantánea más reciente | Recibe una fila por profesional **y lote**, y abre versiones en orden de lote | Si una corrida aplica varios lotes, mirar solo el último perdería cambios intermedios, y reconstruir desde todo el crudo no daría lo mismo |

## Pendientes heredados (no hechos en su etapa)

| Pendiente | Dónde se resuelve |
|---|---|
| Reproceso por `meses` (`transformar` con un rango de meses en lugar de lotes) | Etapa 9 |
| Reemplazar `publicacion.publicar_minimo` por el protocolo con compuerta, bitácora y recuperación, y llenar `meta_carga` | Etapa 8 |
| Acelerar la suite: cada `aplicar` en Spark local tarda ~8–9 s por la latencia de cada job (hasta ~90 s en una máquina lenta), y las unitarias de las Etapas 6 y 7 suman muchos minutos | Futuro (optimización; no bloquea) |
| `bi.v_citas` expone `profesional_id` y `profesional_nombre` de la versión actual (`es_actual`) y `especialidades_al_crear` de la versión del hecho | Etapa 8 |
| `publicacion.validar_staging` llama `scd2.validar_vigencias` y `scd2.validar_asociacion` sobre lo que va a publicar | Etapa 8 |
| `catalogo.columnas_bi(vista)` | Etapa 8 |
| Tarea `asegurar_catalogo` del DAG, que llama a `catalogo.crear()` | Etapa 9 |

## Problemas conocidos y cómo se resolvieron

| Problema | Solución, para no repetirlo |
|---|---|
| **El volumen es de solo lectura** para el Thrift Server y el metastore. Un `CREATE TABLE … LOCATION` o un `ADD PARTITION … LOCATION` sobre una carpeta que no existe falla, porque el metastore no puede crearla. El error dice `MetaException(message:file:/data/medicitas/… is not a directory or unable to create one)` (verificado) | Crear la carpeta antes del DDL, desde el contenedor de Airflow o desde el job (UID 50000). `volume-init` crea las carpetas de las bases; las de cada tabla y partición las crea quien escribe |
| Hive Metastore 4.x no funciona con Spark 3.5 | Se usa 3.1.3. No actualizarlo |
| `ADD --chmod`/`COPY --chmod` de Docker aplica el modo también a las carpetas que crea, y quedan sin permiso de ejecución | `install -d -m 755` antes del `ADD` |
| PyHive falla al pedir filas de un DDL de Spark | `thrift.ejecutar()` para DDL y `thrift.consultar()` para consultas |
| `beeline -e` se queda esperando si la entrada estándar está abierta | `</dev/null`; ver `consulta_thrift` en `scripts/etapa2/lib.sh` |
| Spark escribe JSON sin los campos nulos y con milisegundos | `ignoreNullFields=false` y `FORMATO_TIMESTAMP` con microsegundos |
| Spark exige `cache()` antes de filtrar por la columna del registro corrupto | Hacerlo al leer el crudo en la Etapa 6 |
| La suite de la Etapa 1 crea citas a ~100 años y clínicas aleatorias | Se corre aislada (`regresion-etapa1.sh`, proyecto `mc-ca8`). Las pruebas propias crean citas entre 2 y 24 meses adelante (`crear_cita` en `conftest.py`) |
| `git push` con `!` desde Claude Code falla si la llave SSH tiene contraseña | Hacer el push en una terminal propia, o cargar la llave antes con `ssh-agent` |
| GitHub propone el repo del grupo de la Etapa 1 como destino del PR, porque el repo OLAP es un fork | Crear siempre los PR con `-R Sebas0718/MediCitas-OLAP` |
| En Git Bash (Windows), MSYS convierte los argumentos que empiezan con `/` en rutas de Windows: `docker compose exec spark-thrift /opt/spark/bin/beeline` buscaba `C:/Program Files/Git/opt/…` y `pruebas.sh` no recibía resultados | `lib.sh` y `beeline.sh` exportan `MSYS_NO_PATHCONV=1`; `pruebas.sh` le pasa a Docker la ruta de Windows de su carpeta temporal (`pwd -W`) |
| La máquina no tiene `python3` (Windows), y la matriz de trazabilidad no se generaba | `pruebas.sh` corre `matriz.py` dentro de `olap-tests` si `python3` no funciona |
| `CREATE TABLE IF NOT EXISTS` no altera una tabla que ya existe: si cambia el DDL, el metastore queda con la versión vieja | `test_catalogo_coincide_con_ddl_y_tiene_comentarios` lo detecta. Agregar columnas con `ALTER TABLE … ADD COLUMNS` o, en desarrollo, empezar de cero con `limpiar.sh` |
| Al integrar dos PR apilados con `--delete-branch`, GitHub cerró el segundo | Integrar cada etapa antes de crear la rama de la siguiente |
| Encadenar estados en memoria (inicial → incremental → reaplicar) hacía crecer el plan de Spark sin límite: cada prueba de fusión tardaba ~45 s | `ejecutar.publicado` corta el linaje con `localCheckpoint()`. Los conteos salen de una sola consulta y las colisiones de SK de otra (`claves.validar_unicidad`) |
| `F.col(...)` a nivel de módulo falla al importar (`SparkContext._active_spark_context is not None`) | Construir las columnas dentro de funciones (`fusion._version()`, `fusion._hash()`) |
| Spark local tiene ~0.5 s de latencia por job: la suite unitaria de la Etapa 6 tarda minutos | El fixture `spark` usa 1 partición de shuffle, sin AQE ni *codegen*. Optimizar más queda pendiente |
| La suite completa se volvía cada vez más lenta y, pasada la media hora, una prueba cualquiera fallaba con `SparkOutOfMemoryError` (las mismas pruebas pasaban solas). Causa: las pruebas llaman `aplicar`, que deja tablas en caché (en producción las libera `transformar`), y `publicado` congela estados con `localCheckpoint`, que Spark solo suelta cuando Java recolecta basura, cada 30 min por defecto. Además, Spark guarda el plan de las últimas 1000 consultas aunque la UI esté apagada. Todo eso se acumulaba en la sesión compartida de 1 GB, y al final el recolector de basura de Java ocupaba el 97 % de la CPU (2026-12-05) | En `olap/tests/conftest.py`: el fixture automático `_liberar_memoria_spark` hace `clearCache()`, `gc.collect()` y `System.gc()` después de cada prueba que usa Spark, y la sesión de pruebas usa 2 GB e historial corto (`spark.sql.ui.retainedExecutions=20`). La suite pasó de no terminar en una hora a 23 min 45 s. Además, no correr la suite con otros programas pesados abiertos: con la CPU ocupada cada `aplicar` pasó de ~25 s a ~90 s |

## Convenciones del equipo

- **Protocolo:** el de `PLAN-ETAPA2.md`. Una etapa por vez y solo con la orden del responsable. Al terminar, detenerse
  y entregar un cierre con cinco partes: qué se hizo (con los resultados reales de las pruebas), qué aprender para la
  defensa, las decisiones tomadas y las pendientes, qué sigue, y el mensaje de commit.
- **Commits:** los hace el responsable de la etapa desde su cuenta (autoría, R9). La IA propone el mensaje y no
  ejecuta `git commit`, `git push` ni `git tag`. Formato convencional en español: `feat(olap): …`, `docs(etapa2): …`.
  **Nunca** se pone a la IA como coautora (`Co-Authored-By`); sí a otro integrante que trabajó en la pieza.
- **Ramas y PR:** una rama por etapa, `etapa2/NN-nombre-corto`, que sale de `main` actualizado. Un PR por etapa hacia
  `main` del fork, integrado con `--merge` (no *squash*) y revisado por el integrante que indica el plan:

  ```bash
  git push -u origin etapa2/05-modelo-dimensional
  gh pr create -R Sebas0718/MediCitas-OLAP --base main --head etapa2/05-modelo-dimensional -t "Etapa 5: …" -b "…"
  gh pr merge etapa2/05-modelo-dimensional -R Sebas0718/MediCitas-OLAP --merge --delete-branch
  git switch main && git pull --ff-only
  ```

- **Pruebas:**
  - Se escriben primero y se ven fallar. Cada una lleva `@pytest.mark.req("E2-x", "CAx", "SCD2")` y un docstring de
    una línea.
  - Las unitarias van en `olap/tests/unit/` (Spark local con el fixture `spark`, sin servicios); las de integración en
    `olap/tests/integracion/`.
  - Se ejecutan con `scripts/etapa2/pruebas.sh`. Si la etapa toca el OLTP, también con `regresion-etapa1.sh`.
- **Documentación:** cada etapa escribe su documento en `docs/etapa2/` (ver el índice) y actualiza este archivo, el
  bloque *Resultado* del plan y el índice. Todo en español y en lenguaje claro. Además, desde la corrección de la
  Etapa 1 (detalle en `CLAUDE.md`):
  - **Diagramas solo en draw.io,** sin Mermaid ni ASCII. Las fuentes `.drawio` y sus PNG viven en `diagramas/`, y las
    PNG se regeneran con `diagramas/exportar.sh`.
  - **Cada diagrama se separa en lógico** (qué hay y cómo se relaciona) **y físico** (contenedores, redes, puertos y
    volúmenes, o tablas con tipos, llaves e índices).
  - **El README es un índice corto.** El detalle va en `docs/`; el diseño de la base, en `docs/diseno-base-datos.md`.
  - **Las cifras se regeneran,** no se escriben a mano (conteos de pruebas, matrices, diccionario).
- **Reglas que no se rompen** (restricciones globales del plan):
  - **Nada de PII.**
  - **Transformaciones en Spark:** nada de pandas ni de bucles Python por fila.
  - **Zona horaria:** UTC en las sesiones y fecha local por clínica con `from_utc_timestamp`.
  - **Rutas:** las mismas en todos los contenedores, con `file:` explícito. Los directorios de versión no llevan `=`.
  - **Nunca** usar `MSCK REPAIR`.
  - **Archivos protegidos:** no tocar `k8s/` ni `db/init/00-init.sh`.
  - **Versiones:** fijadas por tag exacto.

## Próximo paso: Etapa 8 (publicación recuperable con compuerta)

Está detallada en `PLAN-ETAPA2.md`. Lo que conviene saber antes de empezar:

- **Qué produce:** `publicacion.validar_staging`, `cerrar_compuerta`, `aplicar_particiones`, `verificar_y_abrir` y
  `limpiar_versiones`; `recuperacion.recuperar()`; `superset_cache.invalidar()`; las vistas `bi.*` con
  `catalogo.columnas_bi`; `wh.meta_carga`; y `docs/etapa2/publicacion-recuperacion.md`.
- **Dónde se engancha en lo que ya existe:**
  - `publicacion.publicar_minimo` (Etapa 6) ya usa las rutas definitivas: mueve `staging/p000017/...` a
    `.../v000017` con `os.rename` y cambia la ubicación en el metastore. La Etapa 8 cambia el **protocolo** alrededor
    (compuerta, bitácora, recuperación), no las rutas.
  - `ctl` ya tiene la bitácora por partición: `registrar_particion` (PENDIENTE), `marcar_particion` (MOVIDA,
    APLICADA) y los estados de la publicación (PREPARANDO, PREPARADA, PUBLICANDO, COMPLETADA, FALLIDA).
    `ubicacion_anterior` se registra vacía: la anota la Etapa 8 al mover.
  - `validar_staging` debe llamar `claves.validar_unicidad`, `scd2.validar_vigencias` y `scd2.validar_asociacion`,
    que ya existen.
  - `bi.v_citas` debe exponer las dos vistas del profesional (ver [`scd2.md`](scd2.md)): `profesional_id` y
    `profesional_nombre` de la versión actual (`es_actual`) y `especialidades_al_crear` de la versión a la que
    apunta el hecho (`profesional_sk`).
  - `scripts/etapa2/carga-inicial.sh` llama `olap publicar`: hay que apuntarlo al protocolo nuevo.
- **Qué todavía no existe:** el DAG (Etapa 9) y Superset con datasets (Etapa 11). `superset_cache.invalidar()` no hace
  nada si `SUPERSET_URL` está vacío.
- **Para probar:** la compuerta y la recuperación necesitan la pila completa (Thrift, metastore y la base de control).
  Correr las pruebas en un proyecto aislado (`docker compose -p <nombre> ...`) y bajarlo con `down -v` al terminar.
- **Nombre de la rama:** `etapa2/08-publicacion`. La responsabilidad es de Sebastián.

## Prompt sugerido para empezar con una IA

> Estoy en el repo MediCitas-OLAP, Etapa 2 del proyecto. Lee `docs/etapa2/ESTADO.md` completo y después
> `PLAN-ETAPA2.md` (protocolo, decisiones, restricciones globales y la Etapa 8). Sigue exactamente el protocolo: crea
> la rama `etapa2/08-publicacion` desde `main` actualizado, escribe primero las pruebas y velas fallar, implementa, corre
> `scripts/etapa2/pruebas.sh`, actualiza la documentación de la etapa, `ESTADO.md` y el bloque *Resultado* del plan,
> y al terminar detente con el cierre de cinco partes y el mensaje de commit. No hagas commits ni pushes. Escribe
> siempre en español.
