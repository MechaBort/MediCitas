# Estado de la Etapa 2 y traspaso de trabajo

Este documento es el punto de partida para quien retome el trabajo, sea una persona o su asistente de IA. Dice qué está
hecho de verdad, en qué se apartó lo construido del plan, qué quedó pendiente y cómo trabaja el equipo. Se actualiza al
cerrar cada etapa (regla 7 del protocolo de `PLAN-ETAPA2.md`).

**Última actualización:** 2026-12-04, al cerrar la Etapa 5.

## Si eres un asistente de IA, empieza aquí

Lee en este orden antes de proponer o escribir nada:

1. `CLAUDE.md`, en la raíz: el protocolo, el mapa del repo, los comandos y las convenciones de documentación.
   Claude Code lo carga solo.
2. Este archivo completo.
3. `PLAN-ETAPA2.md`: el protocolo de ejecución (al inicio), las decisiones de arquitectura, las restricciones globales
   y, después, la etapa que toca. Las etapas terminadas tienen un bloque *Resultado* con lo que cambió respecto al texto
   original.
4. `docs/etapa2/guia-estudio-etapas-0-4.md`: la explicación en lenguaje sencillo de lo construido.
5. `docs/etapa2/modelo-dimensional.md`: la estrella del warehouse, que la Etapa 6 carga.
6. `docs/etapa2/cambios-oltp.md` y `docs/etapa2/extraccion.md`: el contrato del OLTP y la extracción, que la Etapa 5
   consume.
7. El código de `olap/medicitas_olap/` y sus pruebas en `olap/tests/`. Los docstrings explican el porqué de cada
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
| 5 | Catálogo y modelo dimensional | Emmanuel | Hecha (falta el PR) | |
| 6 | Transformación y carga inicial al warehouse | Emmanuel | **Siguiente** | |
| 7 | SCD tipo 2 en `dim_profesional` | Emmanuel | Pendiente | |
| 8 | Publicación recuperable con compuerta | Sebastián | Pendiente | |
| 9 | DAG de Airflow | Emmanuel | Pendiente | |
| 10 | Indicadores y conjunto de control | Emmanuel | Pendiente | |
| 11 | Superset | Fabricio | Pendiente | |
| 12 | Rendimiento | Emmanuel | Pendiente | |
| 13 | Suite de aceptación | Fabricio | Pendiente | |
| 14 | Documentación, video y entrega | Todos | Pendiente | |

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
| `config` | Rutas y bases | `ENTORNOS["principal" \| "perf"]` → `Entorno(nombre, base_hive, raiz)` con `.raw`, `.staging` y `.dir_base`; `BASE_BI = "bi"`; `uri(ruta)` antepone `file:` |
| `sesion` | Sesión Spark de los jobs | `crear_sesion(app) -> SparkSession`: modo local, Hive habilitado y configuración de `olap/conf/spark/` (UTC, sin caché de relaciones) |
| `thrift` | SQL contra el Spark Thrift Server (PyHive) | `ejecutar(sql, base="default") -> None` para DDL y ALTER; `consultar(sql, base="default") -> list[tuple]`. Cada llamada abre una sesión **nueva** |
| `catalogo` | Catálogo Hive y lectura del DDL (`sql/ddl/*.sql`, dentro del paquete) | `crear(entorno=None)` crea las bases y las 8 tablas en `wh` y `wh_perf`, idempotente: primero la carpeta, después el DDL por Thrift. `tablas()`, `columnas(tabla) -> [(nombre, TIPO)]` y `particion(tabla)` leen el DDL, sin servicios. `describir(tabla, base) -> Descripcion(columnas, particion, detalle)` lee el metastore. `diccionario(entorno) -> str`. Las vistas `bi` (y `columnas_bi`) llegan en la Etapa 8 |
| `transformacion.claves` | Claves sustitutas deterministas | `sk(*cols) -> Column` = `xxhash64(concat_ws('\|', …))`, con un marcador para los nulos; `validar_unicidad_sk(df, sk, clave)` lanza `ColisionSK` |
| `transformacion.dimensiones` | Dimensiones (Spark) | `DIMENSIONES["clinica" \| "servicio" \| "profesional"]` → `Dimension(tabla, clave, sk, pendientes, scd2)`; `alinear(df, tabla)` (columnas y tipos del DDL); `construir_scd1(instantanea, previa, clave_natural, sk)`; `miembros_inferidos(claves_faltantes, dim)`; `rango_fechas(df, columnas)`; `dim_fecha(spark, desde, hasta)`; `dim_estado(spark)`; `ESTADOS` |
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
- **Consultas sobre lotes:** `lotes_pendientes() -> [lote_id]` (LISTO, sin aplicar, en orden), `lotes_en_extraccion()`,
  `ultimo_lote_escrito()` y `lote(lote_id) -> dict`.
- **Métricas:** `registrar_metrica(run_id, tarea, conteos, inicio, fin, estado, intento=1, detalle=None)`.

Las tablas de control son `checkpoint`, `lote`, `publicacion`, `publicacion_particion`, `ejecucion`, `metrica_tarea` y
`migracion` (`olap/medicitas_olap/migraciones/V001__ctl.sql`).

Comandos del CLI (`python -m medicitas_olap ...`): `inicializar` (lo usa `olap-init`), `ctl --migrar`,
`catalogo --crear`, `diccionario [--entorno]`, `extraer --modo inicial|incremental [--run-id]`,
`validar-crudo [--lote N] [--run-id]` y `humo ...`.

El warehouse (Etapa 5) es la estrella de [`modelo-dimensional.md`](modelo-dimensional.md):
- **las tablas:** `fact_cita`, que está particionada por `mes_atencion`; `dim_clinica`, `dim_servicio`,
  `dim_profesional`, `dim_fecha` y `dim_estado`; `cuarentena`, particionada por `lote`; y `meta_carga`;
- **su estado:** están creadas y vacías.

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

## Pendientes heredados (no hechos en su etapa)

| Pendiente | Dónde se resuelve |
|---|---|
| `olap/medicitas_olap/inyeccion.py` (`inyectar_lote`): crear un lote con manifiesto a partir de archivos JSONL. Lo necesitan las anomalías del conjunto de control, el generador de rendimiento y las demostraciones de la defensa | **Etapa 6** (está en el plan) |
| Fixture `instantanea_hechos(base)` en `olap/tests/conftest.py` | Etapa 6 |
| Métodos de publicación de `Control` (`crear_publicacion`, `registrar_particion`, `marcar_particion`, `publicacion_en_curso`, `estado_publicacion`). Sus tablas ya existen | Etapas 6 (preparación) y 8 (protocolo) |
| Fabricio (`MechaBort`) tiene pendiente aceptar la invitación de colaborador al fork | Fabricio, antes de la Etapa 11 |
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

## Convenciones del equipo

- **Protocolo:** el de `PLAN-ETAPA2.md`. Una etapa por vez y solo con la orden del responsable. Al terminar, detenerse
  y entregar un cierre con cinco partes: qué se hizo (con los resultados reales de las pruebas), qué aprender para la
  defensa, las decisiones tomadas y las pendientes, qué sigue, y el mensaje de commit.
- **Commits:** los hace el responsable de la etapa desde su cuenta (autoría, R9). La IA propone el mensaje y no
  ejecuta `git commit`, `git push` ni `git tag`. Formato convencional en español: `feat(olap): …`, `docs(etapa2): …`.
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

## Próximo paso: Etapa 6 (transformación de hechos y carga histórica inicial)

Está detallada en `PLAN-ETAPA2.md`. Lo que conviene saber antes de empezar:

- **Qué produce:**
  - la validación con cuarentena;
  - `hechos.normalizar`, con las columnas exactas de `wh.fact_cita`;
  - la deduplicación y la fusión por `(version, hash_contenido)`;
  - la reconstrucción por partición;
  - `ejecutar.transformar`, que escribe en `staging/pNNNNNN/`;
  - la carga inicial, con una publicación mínima temporal;
  - `inyeccion.py`, el pendiente heredado de la Etapa 4.
- **Qué hay listo de la Etapa 5:**
  - `catalogo.columnas(tabla)`: las columnas y tipos exactos de cada tabla;
  - `dimensiones.alinear(df, tabla)`: deja cualquier DataFrame con esas columnas antes de escribirlo;
  - `claves.sk`: las SK del hecho se calculan con la misma expresión que la dimensión, así siempre coinciden;
  - `dimensiones.construir_scd1`, `miembros_inferidos`, `dim_fecha` (con `rango_fechas` sobre
    `fecha_atencion` y `fecha_creacion`) y `dim_estado`;
  - `DIMENSIONES[...]`, que dice la clave y la SK de cada dimensión.
- **`dim_profesional` antes de la Etapa 7:** mientras no exista la lógica SCD2, cada profesional tiene una sola
  versión. Es la inicial, `vigente_desde = 1900-01-01`, y su SK es `claves.sk(profesional_id, vigente_desde)`, la
  misma que usa el miembro inferido.
- **La partición** es `mes_atencion` = `date_format(from_utc_timestamp(atencion_inicio_utc, zona_horaria),
  'yyyy-MM')`. Escribir con `sortWithinPartitions("clinica_id", "cita_id")`.
- **Nombre de la rama:** `etapa2/06-transformacion`. La responsabilidad es de Emmanuel y la revisión de Sebastián.

## Prompt sugerido para empezar con una IA

> Estoy en el repo MediCitas-OLAP, Etapa 2 del proyecto. Lee `docs/etapa2/ESTADO.md` completo y después
> `PLAN-ETAPA2.md` (protocolo, decisiones, restricciones globales y la Etapa 6). Sigue exactamente el protocolo: crea
> la rama `etapa2/06-transformacion` desde `main` actualizado, escribe primero las pruebas y velas fallar,
> implementa, corre `scripts/etapa2/pruebas.sh`, actualiza la documentación de la etapa, `ESTADO.md` y el bloque
> *Resultado* del plan, y al terminar detente con el cierre de cinco partes y el mensaje de commit. No hagas commits
> ni pushes. Escribe siempre en español.
