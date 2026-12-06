# Plan de implementación — Etapa 2: Plataforma analítica OLAP de MediCitas

> **Para agentes ejecutores:** SUB-SKILL REQUERIDA: usar superpowers:subagent-driven-development (recomendado) o superpowers:executing-plans para implementar este plan etapa por etapa. Los pasos usan casillas (`- [ ]`).

**Objetivo:** añadir al repositorio de la Etapa 1 una capa analítica por lotes reproducible:
- Spark extrae del OLTP de forma incremental y Airflow orquesta.
- Las tablas Parquet se catalogan en Hive Metastore y se consultan por Spark Thrift Server.
- Superset muestra cuatro indicadores con aislamiento por clínica.
- Hay pruebas automáticas de CA1–CA8.
- Incluye el módulo SCD tipo 2, porque el grupo es de 3 (Sebastián, Emmanuel y Fabricio, según `git log`).

**Arquitectura:**
- El OLTP expone un **contrato de extracción**: el esquema `olap`, con vistas sin PII, una versión por cita y un `change_seq` global.
- Un **corte consistente** se toma con un bloqueo SHARE de milisegundos.
- Spark escribe **lotes crudos inmutables con manifiesto**. Con ellos reconstruye **solo las particiones afectadas** en una zona de preparación separada.
- La publicación cambia ubicaciones de partición en el metastore detrás de una **compuerta**: vistas `bi.*` que fallan mientras se publica. Una bitácora permite completar o revertir el cambio tras una falla.

**Stack:**
- Datos: PostgreSQL 18 (el OLTP existente) y Hive Metastore 3.1.3 standalone.
- Procesamiento: PySpark/Spark 3.5.x en modo local, Spark Thrift Server y Apache Airflow 3.x con LocalExecutor.
- Presentación: Apache Superset 6.1.x con PyHive y Redis como caché de Superset.
- pytest y Docker Compose.

> **Estado actual (actualizar al cerrar cada etapa):** Etapas 0 a 14 implementadas (0–10 en `main`; 11–13 commiteadas en
> sus ramas; 14 en `etapa2/14-entrega`, pendiente commit/PR). Quedan únicamente los pasos manuales de cierre grupal:
> integrar PRs, correr `pruebas.sh` completo en `main`, firma de revisión de `datos-control.md` (R5), grabar el video
> siguiendo `docs/etapa2/guion-video.md` y actualizar `LINK_VIDEO.md`. Antes de continuar, leer
> [`docs/etapa2/ESTADO.md`](docs/etapa2/ESTADO.md).

**Especificación:** `PY-Etapa2-OLAP-1.pdf`, en la raíz del repo. Está ignorado por git, así que se lee localmente. Cubre los códigos E2-1…E2-12, CA1…CA8, el módulo SCD2 (§5) y la rúbrica R1–R9.

---

## Protocolo de ejecución (acordado con el usuario; prevalece sobre cualquier otra instrucción de este plan)

0. **Al aprobar el plan:** copiar este documento a `PLAN-ETAPA2.md` en la raíz del repositorio. Es la única acción permitida antes de la orden de inicio.
1. **No ejecutar ninguna etapa hasta que el usuario dé la orden explícita.** Se trabaja una etapa por vez, en el orden del plan, en esta misma sesión (modo *inline*).
2. **Al terminar cada etapa, detenerse** y entregar un cierre con:
   - **Qué se hizo:** archivos creados o modificados y pruebas con su resultado real.
   - **Qué aprender:** conceptos clave de la etapa, para la defensa.
   - **Decisiones tomadas** y **decisiones pendientes del usuario**.
   - **Qué sigue:** la próxima etapa y lo que necesita.
   - **Mensaje de commit corto** sugerido.
3. **El usuario hace los commits**, para que la autoría sea atribuible (R9). Los pasos "commit" de este plan significan *proponer el mensaje*; Claude no ejecuta `git commit`, `git tag` ni `git push`.
4. **No avanzar a la siguiente etapa sin confirmación explícita del usuario.**
5. En cada etapa se pueden dejar 1–2 piezas clave (5–10 líneas de lógica de negocio) marcadas con `TODO(usuario)` para que el usuario las escriba. Cada una lleva su explicación y sus alternativas.
6. **Una rama por etapa.** El nombre sigue el formato `etapa2/NN-nombre-corto` (`etapa2/00-andamiaje`, `etapa2/01-infraestructura`, …) y se integra a `main` con un pull request por etapa.
   - Cada rama sale de `main` cuando la etapa anterior ya está integrada.
   - Si la anterior aún espera revisión, la rama sale de la rama anterior y se rebasa sobre `main` al integrarla.
   - Claude crea la rama al empezar la etapa y le indica al usuario cuál es la base.
7. **Al cerrar cada etapa se actualizan** `docs/etapa2/ESTADO.md` (tabla de estado, desviaciones, pendientes), el
   bloque *Resultado* de la etapa en este plan, sus casillas y el índice `docs/etapa2/README.md`. Así cualquiera de los
   tres integrantes, o su IA, puede retomar sin depender de una conversación anterior.

---

## Contexto

La Etapa 1 entregó el núcleo transaccional:
- Servicios Node 24 `admin`, `agenda` y `clinical`, con un gateway nginx.
- Keycloak 26.7, Redis 8.2 y PostgreSQL 18.
- 166 pruebas `node:test` con una matriz de cobertura generada.

La Etapa 2 exige una capa analítica por lotes **sin romper** reservas, identidad, aislamiento ni caché: la regresión forma parte de la evaluación. En el repo no existe nada de OLAP, y **no se tiene el entorno base del docente**. Por eso este plan fija versiones propias y aísla el stack analítico en `olap/compose.olap.yaml`, de modo que pueda reemplazarse sin tocar los jobs.

Hechos verificados del OLTP que condicionan el diseño:

| Hecho | Consecuencia |
|---|---|
| `agenda.appointments` no tiene versión. `updated_at = now()` toma el **inicio** de la transacción y no tiene índice | Una marca de agua por tiempo pierde confirmaciones tardías. Se añaden `version` y `change_seq` (E2-1/E2-2) |
| `period` es inmutable (MC004). Los estados 2–5 son finales y quedan congelados (MC002) | En la práctica una cita no cambia de partición. Aun así, la fusión contempla el cambio (E2-8) y se prueba con un lote inyectado |
| Reprogramar = UPDATE de la original a 5 + INSERT de una nueva con `rescheduled_from_id`, en una sola transacción | El hecho original queda en `reprogramada` y el nuevo lleva `cita_origen_id` |
| No hay RLS: el aislamiento se hace con filtros `clinic_id = $1` y FK compuestas. Las funciones son ejecutables por PUBLIC salvo que se revoque, como hace `02-grants.sql` | La cuenta de extracción solo ve vistas de un esquema propio, y hay que revocar EXECUTE en todo lo nuevo |
| `db/init/00-init.sh` solo corre con el volumen vacío (`medicitas_db-data`) y ejecuta `db/sql/*.sql`. `k8s/11-db-init-job.yaml` lo reutiliza | La migración debe ser **idempotente** y aplicarse en cada `up` mediante un servicio one-shot. No se toca `00-init.sh` ni `k8s/` |
| Los perfiles (`mc_reception`, …) no tienen permisos sobre secuencias | `nextval` solo se llama desde un trigger SECURITY DEFINER |
| La especialidad vive en `services.specialty_id`. Un profesional tiene N especialidades en `specialties_per_professionals`, con `created_at/updated_at/is_active`. `mc_clinic_admin` tiene DELETE sobre esa tabla | SCD2 sobre `dim_profesional` con el atributo `especialidades`. Un DELETE se detecta con un trigger que actualiza `professionals.updated_at` |
| El seed atrasa `created_at` de las citas 1–21 días, pero los profesionales nacen en `now()` | La primera versión SCD2 es válida desde 1900-01-01, y queda declarado como límite |
| Zonas horarias: `America/Costa_Rica` y `America/Bogota` (`admin.clinics.time_zone`) | El periodo de atención es la fecha **local** de la clínica |
| La suite de la Etapa 1 (`tests/integration/db.js`) reserva en días aleatorios hasta unos 100 años en el futuro y 11 en el pasado, y crea clínicas con códigos aleatorios | CA8 corre en un **proyecto Compose aislado** para no contaminar el OLTP que alimenta el warehouse |
| Usuarios de prueba (`recepcion.sanjose`, … con contraseña `medicitas`). Las pruebas se nombran "`CÓDIGOS: descripción`" | Las pruebas nuevas llevan etiquetas E2/CA y generan su propia matriz |

---

## Decisiones de arquitectura (con las alternativas descartadas; sirven de material para la defensa, R8)

1. **Corte de extracción: secuencia global + bloqueo SHARE breve.**
   - `olap.registrar_corte()` es VOLATILE, SECURITY DEFINER, con `SET lock_timeout='5s'` como cláusula de la función. Se invoca en READ COMMITTED y ejecuta `LOCK TABLE agenda.appointments IN SHARE MODE`.
   - Ese bloqueo espera a que confirmen o aborten todos los escritores en curso, que tienen ROW EXCLUSIVE. Después lee `max(change_seq)` con una instantánea nueva.
   - Resultado: todo `change_seq ≤ corte` ya está confirmado, y todo cambio posterior recibe un valor mayor que el corte (la secuencia usa `CACHE 1`). No hay empates, porque los valores son únicos, ni huecos por confirmaciones tardías. La pausa es de milisegundos, como permite E2-2.
   - `idle_in_transaction_session_timeout=10s` para el rol: un extractor caído no puede trabar las reservas.
   - *Descartadas:*
     - Marca de agua por `updated_at` con solape: depende de la duración de las transacciones.
     - Instantánea por `xid8` (`pg_visible_in_snapshot`): es correcta, pero cuesta más sustentarla.
     - CDC: está fuera de alcance.
2. **Lote crudo: JSON Lines gz con marcas en microsegundos + `_MANIFIESTO.json`**, escrito al final con renombre atómico.
   - Un lote sin manifiesto no existe para la transformación.
   - El punto de control avanza **después** de validar el manifiesto, en una única transacción de control.
3. **Estado de control en PostgreSQL propio** (`olap-db`, base `medicitas_ctl`).
   - Guarda punto de control, lotes, publicaciones, particiones pendientes y completadas, y métricas.
   - Los hechos y dimensiones viven **solo** en Parquet.
4. **El warehouse es una función determinista de los lotes crudos.**
   - Orden total por cita: `(version, hash_contenido)`.
   - Una fila solo se reemplaza si `version_entrante > version_aplicada`. Una versión igual con el mismo hash cuenta como "sin cambio".
   - Una versión igual con hash distinto es `CONFLICTO_VERSION`: gana el hash mayor (independiente del orden de llegada) y el perdedor va a cuarentena.
   - Repetir un lote produce filas idénticas (CA3).
5. **Claves sustitutas deterministas: `xxhash64(clave de negocio[, vigente_desde])`**, de tipo BIGINT, con una validación de unicidad.
   - Son estables por construcción, sin mapa de claves.
   - Permiten probar que reconstruir la dimensión desde todos los lotes crudos produce la dimensión vigente.
   - **Miembro inferido** para dimensiones aún no disponibles: se crea una fila `es_inferido=true` con atributos "Pendiente" y la **misma** SK que tendrá la real. Cuando llega el dato se sobrescribe en el lugar (Kimball), sin mover hechos ni perder citas.
   - *Descartadas:* SK con `max+1` (depende del orden de detección) y cuarentena por referencia faltante (pérdida silenciosa hasta un reproceso manual).
6. **Reconstrucción por partición.** La partición es `mes_atencion`, la fecha local en formato `YYYY-MM`.
   - Las particiones afectadas son: el destino de las filas ganadoras, la ubicación anterior de esas citas y las particiones con hechos que una nueva versión SCD2 obliga a reasociar.
   - Partición nueva = (filas previas no tocadas) ∪ (ganadoras).
7. **Publicación con compuerta + directorios versionados inmutables.**
   - Pasos:
     1. Escribir en `staging/p000017/…` y validar.
     2. Cerrar la compuerta: las vistas `bi.*` pasan a una definición con el **mismo esquema**, donde cada columna y el `WHERE` dependen de `raise_error`.
     3. Invalidar la caché de Superset y esperar a que no haya SQL en curso en Thrift.
     4. Por cada partición: renombrar a `warehouse/wh.db/fact_cita/mes_atencion=X/v000017` y ejecutar `ALTER TABLE … PARTITION … SET LOCATION 'file:…'`, registrando cada paso.
     5. Verificar, abrir la compuerta e invalidar de nuevo.
   - Una falla deja la compuerta cerrada. La recuperación, primera tarea de cada corrida, **completa** el cambio (roll-forward idempotente) o **revierte** a `ubicacion_anterior`.
   - Las rutas nuevas por publicación, junto con `spark.sql.filesourceTableRelationCacheSize=0` en Thrift, evitan listados y ubicaciones obsoletas.
   - *Descartada:* una tabla instantánea por publicación con cambio atómico del puntero de una vista. CA4 exige explícitamente "consultas bloqueadas" y nombres de tabla estables.
8. **Separación de responsabilidades.**
   - Spark (`spark-submit`, modo local) se usa para extraer, transformar y validar.
   - Las sentencias de catálogo y compuerta (DDL, `ALTER … SET LOCATION`, vistas, verificación) van por **PyHive hacia Thrift**, con PythonOperator. Así se evita arrancar una JVM por tarea, y la verificación usa una sesión nueva real.
9. **Redes y volumen.**
   - Redes:
     - `default` (OLTP).
     - `olap` (metastore, Thrift, `olap-db`).
     - `bi` (Superset, `superset-db`, `superset-cache`, Thrift).
   - Solo Airflow y el contenedor de pruebas (servicios de confianza) cruzan redes. Superset **no resuelve** `db` ni `hive-metastore`.
   - Solo Airflow (UID 50000, GID 0) escribe en `olap-data`. Thrift y el metastore lo montan **solo lectura** en la misma ruta.
   - Solo se publican puertos en `127.0.0.1`: Superset 8088 y Airflow 8081. El 8080 es de Keycloak.
10. **Superset deniega por defecto.**
    - El rol `Clinica_Lector` solo lee y tiene `datasource_access` a los datasets `bi`.
    - Hay un rol por clínica con RLS *Regular* `clinica_codigo = '<código>'`. Los códigos salen de `olap/superset/clinicas.yaml`, versionado; no se usan IDs.
    - Una regla RLS *Base* `1 = 0` excluye solo a Admin y a los roles de clínica: un usuario sin clínica no ve nada.
    - Se activan `DASHBOARD_RBAC` y `ALLOW_ADHOC_SUBQUERY=False`. No hay datasets virtuales (`ENABLE_TEMPLATE_PROCESSING=False`), lo que reduce la superficie de RLS.
11. **Datos de rendimiento como lotes crudos sintéticos** (con semilla), procesados por el **mismo** job de transformación hacia la base `wh_perf`. No contaminan el OLTP ni los tableros, ni obligan a desactivar triggers.
12. **Pruebas en pytest** con el marcador `@pytest.mark.req("E2-8","CA3")`. Un plugin de `conftest` genera la **matriz requisito–prueba–evidencia**. La regresión de la Etapa 1 reutiliza la suite Node en un proyecto aislado.

---

## Restricciones globales (aplican a todas las etapas)

- **Arranque único:** `cp .env.example .env && docker compose up --build -d` levanta **todo**, incluida la migración OLTP, el catálogo, Superset y Airflow, sin clics (E2-11). El DAG **no** corre al iniciar (`is_paused_upon_creation=True`).
- **Secretos solo por entorno.**
  - Cada variable nueva va a `.env.example` con un valor de desarrollo y se usa con `${VAR:?Falta VAR en .env}`, como el patrón actual.
  - Cada base de `olap-db` tiene un usuario propio, y se revoca `CONNECT` a PUBLIC.
- **Sin PII en crudo, warehouse ni logs.**
  - Nunca se extraen `patient_id`, `appointment_description`, `cancel_reason`, `cancelled_by`, `license_number` ni nada de `clinical.*`.
  - Los logs solo llevan conteos e IDs técnicos.
  - Las vistas de extracción **no** filtran por `is_active`: exponen la columna `activo`.
- **Las transformaciones van en Spark.**
  - Prohibido `toPandas`, `import pandas` y bucles Python por fila en `medicitas_olap/transformacion/`.
  - `.collect()` se permite solo para metadatos pequeños (E2-5).
- **Zona horaria:** `spark.sql.session.timeZone=UTC` en Thrift y en los jobs. La fecha local se calcula con `from_utc_timestamp(ts, zona_clinica)`.
- **Rutas:**
  - Volumen `olap-data` montado en `/data/medicitas` en todos los contenedores, con `LOCATION 'file:/data/medicitas/…'` explícito.
  - Los directorios de versión no llevan `=` ni empiezan con `_` o `.` (`v000017`, `p000017`).
  - **Nunca** se ejecuta `MSCK REPAIR` ni `RECOVER PARTITIONS`.
- **Capas:** consumidores, indicadores y Superset leen solo de `bi.*`. `wh.*` es interno y no tiene compuerta; queda documentado.
- **Versiones:** fijadas por tag exacto (nunca `latest`) y registradas en `docs/etapa2/operacion.md`.
- **Fuera de alcance:** no se toca `k8s/`. La Etapa 2 corre solo en Compose.
- **Convenciones del repo:**
  - Español en documentación y mensajes, commits convencionales (`feat(olap): …`) y `.sh` con LF.
  - No crear carpetas llamadas `build/`, porque `.gitignore` las ignora.
  - Los commits **nunca** llevan a la IA como coautora. Si otro integrante trabajó en la pieza, puede ir como
    `Co-Authored-By` (decisión del equipo, 2026-12-04).
  - Commits hechos por cada integrante, para que la autoría sea atribuible (R9).

## Review Focus (modos de falla que el enunciado implica; cada uno tiene una prueba en la etapa dueña)

1. **Escritor con una transacción larga durante el corte.** `registrar_corte` agota su `lock_timeout`, la tarea falla y se reintenta, el checkpoint no avanza y las reservas siguen funcionando. Prueba en la Etapa 2.
2. **Misma cita y versión con contenido distinto** (lote corrupto). Gana la de hash mayor sin importar el orden de llegada, la otra va a cuarentena `CONFLICTO_VERSION`, y aplicar en orden A→B o B→A da el mismo hecho. Prueba en la Etapa 6.
3. **Cita a las 23:30 hora local del último día del mes en Bogotá**, que en UTC ya es el mes siguiente. Debe contar en el mes **local**. Prueba en la Etapa 6.
4. **Consulta de Superset con la compuerta cerrada**, incluidos `count(*)`, filtro RLS y `DISTINCT`. Debe devolver error y no quedar en caché; al abrir, los datos vuelven frescos. Pruebas en las Etapas 8 y 11.
5. **Lote vacío (sin cambios).** La corrida tiene éxito, publica solo `meta_carga` con 0 filas y los hechos quedan idénticos. Prueba en la Etapa 8.

---

## Mapa de archivos

```
docker-compose.yml                 MODIFICAR: include de olap/compose.olap.yaml; perfil test olap-tests
.env.example                       MODIFICAR: variables OLAP
db/sql/06-etapa2-olap.sql          CREAR (idempotente): version/change_seq, triggers, esquema olap, registrar_corte()
db/migrate/etapa2.sh               CREAR: rol mc_olap_extract (idempotente) + aplica 06 como mc_owner (servicio db-migrate)
olap/
  compose.olap.yaml                db-migrate, volume-init, olap-db, hive-metastore, olap-init, spark-thrift,
                                   airflow-{init,apiserver,scheduler,dag-processor}, superset-{db,cache,init}, superset, olap-tests
  olap-db/init/00-olap-db.sh       hive_metastore/hive, airflow/airflow, medicitas_ctl/olap_ctl; REVOKE CONNECT FROM PUBLIC
  imagenes/hive-metastore/{Dockerfile,entrypoint.sh,hive-site.xml}
  imagenes/spark/{Dockerfile,spark-defaults.conf,hive-site.xml}           (Thrift Server)
  imagenes/airflow/Dockerfile      targets: airflow (Java17+pyspark+JDBC+PyHive+paquete) y pruebas (+pytest)
  imagenes/superset/{Dockerfile,superset_config.py,init.sh}
  pyproject.toml
  medicitas_olap/
    __main__.py                    CLI: python -m medicitas_olap <comando> [--run-id …] [--entorno principal|perf]
    config.py sesion.py thrift.py ctl.py bloqueo.py fallas.py metricas.py
    esquemas.py manifiesto.py extraccion.py inyeccion.py
    transformacion/{validacion.py, claves.py, dimensiones.py, scd2.py, hechos.py, fusion.py, ejecutar.py}
    catalogo.py publicacion.py recuperacion.py superset_cache.py indicadores.py rastreo.py
  medicitas_olap/migraciones/V001__ctl.sql   (dentro del paquete; el plan original decía olap/ctl/migraciones)
  sql/ddl/{00_bases.sql,10_dimensiones.sql,20_hechos.sql,30_meta.sql}
  sql/bi/{v_citas.sql,v_ultima_carga.sql,v_calidad.sql}
  sql/indicadores/{a_citas_por_estado.sql,b_tasa_ausentismo.sql,c_tasa_cancelacion.sql,d_anticipacion_promedio.sql}
  dags/medicitas_etl.py
  superset/{assets/…, clinicas.yaml, bootstrap_seguridad.py}
  datos/control/{fase1.sql,fase2.sql,lote-anomalias/,lote-dimension-tardia/,esperados.yaml,README.md}
  generador/generar.py
  bench/experimento.py
  tests/{conftest.py, unit/…, integracion/…, herramientas/matriz.py}
scripts/etapa2/{humo.sh,carga-inicial.sh,ejecutar-dag.sh,control.sh,probar.sh,reinicio-ca1.sh,regresion-etapa1.sh,
                rendimiento.sh,limpiar.sh,beeline.sh,recursos.sh,rastrear.sh}
diagramas/etapa2-arquitectura.drawio
docs/etapa2/{README.md,arquitectura.md,cambios-oltp.md,extraccion.md,modelo-dimensional.md,diccionario-warehouse.md,
             dag.md,indicadores.md,publicacion-recuperacion.md,seguridad.md,scd2.md,pruebas.md,matriz-trazabilidad.md,
             rendimiento.md,datos-control.md,operacion.md,guion-video.md,evidencias/…}
README.md, Uso_de_IA.md, LINK_VIDEO.md, docs/diagramas.md   MODIFICAR
```

## Versiones (sin el entorno del docente; se confirman en la Etapa 1 con una prueba de humo)

| Componente | Imagen / paquete | Por qué |
|---|---|---|
| Spark (Thrift) | `apache/spark:3.5.x-scala2.12-java17-python3-ubuntu` | Rama estable |
| PySpark (jobs) | `pyspark==3.5.x`, **idéntica** a Thrift, con Java 17 en la imagen de Airflow | Catálogo y formato compartidos |
| Hive Metastore | `apache/hive:3.1.3` en modo `metastore` (`SERVICE_NAME=metastore`, `DB_DRIVER=postgres`) | Hive 4 retiró llamadas Thrift heredadas (`get_table`, `get_table_objects_by_name`) que usa el cliente Hive 2.3.9 de Spark 3.5: se listan bases pero fallan los SELECT. **No usar HMS 4.x** |
| JDBC PostgreSQL | `postgresql-42.7.x.jar` | Metastore y extracción |
| Airflow | `apache/airflow:3.4.x-python3.11` (verificar el tag; si no existe, el 3.3.x-python3.11 más reciente), proveedor Spark y proveedor FAB | Airflow 2 quedó sin soporte en abril de 2026. Python 3.11 por PySpark 3.5 |
| Superset | `apache/superset:6.1.x`, con `pyhive[hive_pure_sasl]`, `thrift`, `psycopg2-binary` y `redis` instalados con `uv` en `/app/.venv` | Última estable (6.1.0, mayo de 2026); no usar la 7.0 RC |
| Bases auxiliares | `postgres:18-alpine` (olap-db, superset-db) y `redis:8.2-alpine` (superset-cache) | Las mismas imágenes de la Etapa 1 |

---

# Semana 1 — Diseño e ingesta (Etapas 0–6)

## Etapa 0: Línea base, andamiaje y documentación esqueleto

> **Resultado (hecho, PR #1).** Rama real `etapa2/00-andamiaje` (no `etapa2/base`). Tag `etapa1` creado sobre
> `4117bf9`. Se dejó un README por carpeta en vez de crear carpetas vacías.

**Requisitos:** §1 (identificar la versión de la Etapa 1), §7.1, R9.

- [x] **Paso 1:** confirmar con el equipo que `4117bf9` es el commit entregado. El usuario ejecuta `git tag -a etapa1 4117bf9 -m "Entrega Etapa 1"` y `git push origin etapa1`.
- [x] **Paso 2:** crear la rama `etapa2/base` y la estructura de carpetas del mapa.
- [x] **Paso 3:** crear `docs/etapa2/README.md` como índice. Cada documento se llena **en su etapa**, no al final.
- [x] **Paso 4:** añadir a `.gitignore`: `olap/**/salida/` y `docs/etapa2/evidencias/tmp/`.
- [x] **Paso 5:** commit `chore(etapa2): andamiaje y tag de la Etapa 1`.

## Etapa 1: Infraestructura OLAP mínima ("esqueleto caminante")

> **Resultado (hecho, PR #3; el #2 se cerró al borrarse su rama base).** Versiones fijadas: Spark 3.5.7, Hive
> Metastore 3.1.3, Airflow 3.4.0-python3.11 (Java 17 copiado de `eclipse-temurin:17-jre`, porque Debian 13 solo trae
> 21/25), Superset 6.1.0. Desviaciones: no se crearon conexiones `AIRFLOW_CONN_*` ni la conexión `spark_local`; los
> jobs reciben sus cadenas de conexión por variables de entorno (`MEDICITAS_OLTP_DSN`, `OLAP_CTL_DSN`, `THRIFT_HOST`).
> Sí existe el pool `spark` de 1 cupo. `volume-init` usa la imagen de Airflow como root, no alpine. Detalle en
> `docs/etapa2/ESTADO.md`.

**Requisitos:** E2-11, CA1 (se adelanta para reducir riesgo) y la arquitectura de §2.

**Archivos:**
- Crear `olap/compose.olap.yaml`, `olap/olap-db/init/00-olap-db.sh` y `olap/imagenes/*`.
- Modificar `docker-compose.yml` y `.env.example`.

**Interfaces producidas:**
- Volúmenes `olap-data` (montado en `/data/medicitas`), `olap-db-data` y `superset-db-data`. Redes `olap` y `bi`.
- Puntos de acceso: `hive-metastore:9083`, `spark-thrift:10000` (UI en 4040 dentro de la red), `127.0.0.1:${SUPERSET_PORT:-8088}` y `127.0.0.1:${AIRFLOW_PORT:-8081}`.
- Variables nuevas:
  - Bases auxiliares: `OLAP_DB_ROOT_PASSWORD`, `HIVE_METASTORE_DB_PASSWORD`, `AIRFLOW_DB_PASSWORD` y `OLAP_CTL_DB_PASSWORD`.
  - Airflow: `AIRFLOW_ADMIN_USER`, `AIRFLOW_ADMIN_PASSWORD`, `AIRFLOW_FERNET_KEY` y `AIRFLOW_JWT_SECRET`.
  - Superset: `SUPERSET_SECRET_KEY`, `SUPERSET_DB_PASSWORD`, `SUPERSET_ADMIN_USER`, `SUPERSET_ADMIN_PASSWORD`, `SUPERSET_CACHE_PASSWORD`, `SUPERSET_CLINICA_PASSWORD` y `SUPERSET_SVC_ETL_PASSWORD`.
  - Extracción y fallas: `DB_OLAP_EXTRACT_PASSWORD` y `MEDICITAS_PERMITIR_FALLAS` (valor `1` en desarrollo).

**Pasos:**
- [x] **Paso 1:** en `docker-compose.yml` añadir `include: [{path: olap/compose.olap.yaml, project_directory: ., env_file: .env}]`.
  - `docker compose config --quiet` no debe imprimir nada.
  - `docker compose config --services` debe listar los 7 servicios de la Etapa 1 más los nuevos.
- [x] **Paso 2: `volume-init`** (one-shot, alpine): `chown -R 50000:0` y `chmod 2775` sobre `/data/medicitas`. Crea `raw`, `staging`, `warehouse/wh.db`, `warehouse/wh_perf.db` y `bench`.
- [x] **Paso 3: `olap-db`.** Un usuario por base, sin privilegios cruzados, con `REVOKE CONNECT … FROM PUBLIC`.
- [x] **Paso 4: `hive-metastore`.**
  - El `entrypoint.sh` ejecuta `schematool -dbType postgres -info` y, **solo si falla**, `-initSchema`. Así un reinicio no reinicializa el esquema (CA1).
  - Monta `olap-data` en `/data/medicitas:ro` y limita el heap con `HADOOP_HEAPSIZE`.
  - Healthcheck TCP al puerto 9083.
- [x] **Paso 5: `spark-thrift`.** Se arranca con `SPARK_NO_DAEMONIZE=true start-thriftserver.sh --master local[2] --driver-memory 1g` y esta configuración:
  - `hive.metastore.uris=thrift://hive-metastore:9083`
  - `spark.sql.warehouse.dir=file:/data/medicitas/warehouse`
  - `spark.sql.session.timeZone=UTC`
  - `spark.sql.filesourceTableRelationCacheSize=0`
  - `hive.server2.enable.doAs=false`
  - `hive.server2.authentication=NONE`

  Monta el volumen en solo lectura y se conecta a las redes `olap` y `bi`. Healthcheck: `beeline -u jdbc:hive2://localhost:10000 -e 'SELECT 1'`.
- [x] **Paso 6: imagen `olap/imagenes/airflow/Dockerfile`, target `airflow`.**
  - Java 17, `pyspark==<la misma>`, proveedor Spark, proveedor FAB, `psycopg[binary]` y `pyhive`.
  - Copiar el JDBC a `pyspark/jars/`.
  - `SPARK_CONF_DIR=/opt/medicitas/spark-conf`, con los mismos archivos que Thrift.
  - `pip install` del paquete `olap/` y copiar los DAGs.
- [x] **Paso 7: servicios de Airflow 3.**
  - Servicios:
    - `airflow-init`, one-shot: `db migrate`, usuario admin con FAB desde el entorno y pool `spark` con 1 slot. (No se creó la conexión `spark_local`; ver el Resultado de la etapa.)
    - `airflow-apiserver`, `airflow-scheduler` y `airflow-dag-processor`, este último obligatorio.
  - Comparten `AIRFLOW__API_AUTH__JWT_SECRET` y `AIRFLOW__CORE__EXECUTION_API_SERVER_URL=http://airflow-apiserver:8080/execution/`.
  - `AIRFLOW__CORE__AUTH_MANAGER` apunta a FAB. Ejecutor LocalExecutor y `LOAD_EXAMPLES=false`.
  - Conexiones `AIRFLOW_CONN_*`: OLTP (`mc_olap_extract`), control, Thrift y Superset.
  - Redes `default`, `olap` y `bi`. El scheduler tiene `mem_limit: 4g` y el driver de los jobs usa 2 GB.
- [x] **Paso 8: Superset.**
  - `superset-db` y `superset-cache`, este con contraseña.
  - Imagen propia con el driver.
  - `superset-init`, one-shot: `db upgrade`, admin, `superset init`.
  - `superset` con 2 workers y **solo** la red `bi`.
- [x] **Paso 9: `olap-init`** (one-shot con la imagen de Airflow; depende del metastore sano y de `volume-init`). Por ahora ejecuta `python -m medicitas_olap catalogo --crear`, que crea `wh`, `wh_perf` y `bi` vía Thrift con `LOCATION 'file:/data/medicitas/warehouse/…'`. Las migraciones de control se añaden en la Etapa 3.
- [x] **Paso 10: prueba de humo `scripts/etapa2/humo.sh`**, que se reutiliza para CA1. Valida desde el primer día la combinación de versiones:
  1. Un job Spark en el contenedor de Airflow escribe Parquet en `…/wh.db/humo/mes=2025-01/v000001`.
  2. Vía PyHive: crear la tabla EXTERNAL particionada, `ADD PARTITION … LOCATION 'file:…/v000001'`, y luego `SET LOCATION` hacia `v000002`, también escrita por el job.
  3. `beeline` en una sesión **nueva** ejecuta `SELECT count(*)` y devuelve los conteos de `v000002`.
  4. `docker compose restart spark-thrift hive-metastore` y repetir la consulta: el resultado es el mismo.
  5. `superset /health` responde OK.
  6. Borrar la tabla `humo`.
- [x] **Paso 11:** guardar `docker stats --no-stream` en `docs/etapa2/evidencias/recursos-esqueleto.txt`. Documentar versiones exactas, puertos, servicios y memoria en `docs/etapa2/operacion.md`.
- [x] **Paso 12:** commit `feat(olap): pila base Spark/Hive/Thrift/Airflow/Superset en Compose`.

**Verificación:** ejecutar `docker compose down -v && docker compose up --build -d` y luego `scripts/etapa2/humo.sh`. Los servicios deben quedar en `healthy` y los one-shot en `exited (0)`.

## Etapa 2: Cambios al OLTP y contrato de extracción

> **Resultado (hecho, PR #4).** Tal como el plan, más: `olap.registrar_corte()` exige READ COMMITTED (falla en
> otro nivel); el servicio `olap-tests` y el marcador `req` se crearon aquí (el plan los ponía en la Etapa 3). 20
> pruebas en `olap/tests/integracion/test_contrato_oltp.py`; regresión aislada de la Etapa 1: 167/167.

**Requisitos:** E2-1, E2-2 (corte), E2-10 (cuenta mínima), CA4 (empates y concurrencia), CA8.

**Archivos:**
- Crear `db/sql/06-etapa2-olap.sql` y `db/migrate/etapa2.sh`.
- Añadir el servicio `db-migrate` en `olap/compose.olap.yaml`.
- Pruebas: `olap/tests/integracion/test_contrato_oltp.py`.

**Interfaces producidas:**
- **Columnas nuevas en `agenda.appointments`:** `version BIGINT NOT NULL` y `change_seq BIGINT NOT NULL UNIQUE`, sobre la secuencia `agenda.appointments_change_seq CACHE 1`.
- **Trigger `trg_appointments_40_olap_version`.** Es BEFORE INSERT OR UPDATE y dispara después de `30_check_status`. Su función `agenda.appointments_olap_version()` es SECURITY DEFINER, con `search_path` fijo y EXECUTE revocado a PUBLIC.
  - En INSERT pone `version := 1`; en UPDATE pone `version := OLD.version + 1`.
  - Siempre asigna `change_seq := nextval(…)` y **sobrescribe** lo que envíe el cliente.
- **Trigger `trg_spp_40_touch_professional`.** Es AFTER DELETE sobre `admin.specialties_per_professionals`, SECURITY DEFINER, y actualiza `professionals.updated_at`. Así un borrado físico también mueve `cambio_en`.
- **Esquema `olap`, dueño `mc_owner`.** Sus vistas usan nombres de contrato y **no filtran por `activo`**:
  - `olap.v_citas(clinica_id, cita_id, profesional_id, servicio_id, estado, atencion_inicio, atencion_fin, creada_en, cancelada_en, cita_origen_id, actualizada_en, version, change_seq)`
  - `olap.v_clinicas(clinica_id, codigo, nombre, zona_horaria, activa, actualizada_en)`
  - `olap.v_profesionales(profesional_id, clinica_id, nombre_mostrado, especialidades, activo, cambio_en)`
    - `especialidades` = `string_agg` ordenado de las especialidades activas.
    - `cambio_en` = `greatest(users.updated_at, professionals.updated_at, max(spp.created_at), max(spp.updated_at))`.
  - `olap.v_servicios(servicio_id, clinica_id, nombre, duracion_min, especialidad_id, especialidad, activo, actualizada_en)`
- **`olap.registrar_corte() RETURNS TABLE(hasta_change_seq bigint, corte_en timestamptz)`.** VOLATILE, SECURITY DEFINER, `SET lock_timeout='5s'`. Ejecuta `LOCK TABLE agenda.appointments IN SHARE MODE` y devuelve `coalesce(max(change_seq),0), clock_timestamp()`. EXECUTE revocado a PUBLIC.
- **Rol `mc_olap_extract`.** LOGIN NOINHERIT, CONNECTION LIMIT 5, `statement_timeout 15min`, `idle_in_transaction_session_timeout 10s`. Solo tiene `CONNECT`, `USAGE` sobre `olap`, `SELECT` sobre las vistas y `EXECUTE` sobre `registrar_corte`.
- **Servicio `db-migrate`**, one-shot con imagen postgres que depende de `db` sano.
  1. Como superusuario crea o actualiza el rol, de forma idempotente con `\gexec` y la contraseña por variable psql, y concede `CONNECT`.
  2. Después aplica `06` como `mc_owner`.
  - En una instalación limpia, `06` ya corrió dentro de `00-init.sh` sin el rol: los grants se omiten con un `DO … IF EXISTS` y `db-migrate` los completa. En un volumen de la Etapa 1, `db-migrate` aplica todo.
  - **No** se modifica `00-init.sh` ni `k8s/`.

**Pasos:**
- [x] **Paso 1: escribir las pruebas, que deben fallar.** Se conectan como `mc_owner` y como `mc_olap_extract`.
  - `test_version_incrementa_y_change_seq_crece` `req("E2-1")`
  - `test_cliente_no_puede_falsificar_version` `req("E2-1")`: un INSERT con `version=99` y `change_seq=1` queda con `version=1` y un `change_seq` nuevo.
  - `test_reprogramacion_genera_dos_cambios` `req("E2-1","E2-8")`
  - `test_corte_espera_escritor_en_curso` `req("E2-2","CA4")`:
    1. La conexión A hace UPDATE sin confirmar.
    2. El corte, en otro hilo, queda bloqueado.
    3. A confirma.
    4. El corte devuelve un valor mayor o igual al `change_seq` de A.
  - `test_cambio_tras_corte_supera_el_corte` `req("E2-2","CA4")`
  - `test_actualizacion_de_cita_antigua_es_capturada` `req("E2-2","CA4")`: un UPDATE a una cita de `appointment_id` bajo recibe un `change_seq` mayor que el último corte.
  - `test_corte_agota_lock_timeout_sin_efectos` `req("E2-2","CA4")`: con A abierta más de 5 s, el corte lanza `55P03` y no deja bloqueos. Corresponde al Review Focus 1.
  - `test_cuenta_extraccion_minima` `req("E2-10")`: `SELECT` sobre las tablas de `agenda`, `admin` y `clinical` da `42501`; las vistas `olap.*` sí responden.
  - `test_servicios_no_pueden_ejecutar_corte` `req("E2-10")`: `mc_agenda_svc` recibe `42501` al ejecutar `registrar_corte`.
  - `test_vistas_sin_pii` `req("E2-10")`: las columnas coinciden exactamente con el contrato.
  - `test_borrado_de_especialidad_mueve_cambio_en` `req("SCD2")`
  - `test_migracion_idempotente` `req("E2-11")`: ejecutar `db-migrate` dos veces no produce errores ni cambios.
- [x] **Paso 2: implementar `06` y `etapa2.sh`.**
  - `ADD COLUMN IF NOT EXISTS change_seq … DEFAULT nextval(…)`: el default volátil rellena cada fila **sin disparar triggers**. Los estados finales lanzarían MC002 si se usara un UPDATE.
  - Luego `ALTER COLUMN … DROP DEFAULT`, `CREATE UNIQUE INDEX IF NOT EXISTS`, `CREATE OR REPLACE` para funciones, vistas y triggers, y `COMMENT ON` siguiendo `05-comments.sql`.
- [x] **Paso 3:** `docker compose down -v && docker compose up --build -d`. Las pruebas deben **PASAR**. Repetir con un volumen de la Etapa 1 creado desde el tag `etapa1`, seguido de `up`: también deben pasar.
- [x] **Paso 4:** crear aquí `scripts/etapa2/regresion-etapa1.sh` (proyecto aislado `-p mc-ca8`, ver el detalle en la Etapa 13, paso 5). Debe dar la suite completa en verde. Guardar la salida en `docs/etapa2/evidencias/regresion-etapa1-tras-oltp.txt`.
- [x] **Paso 5:** regenerar `docs/diccionario-datos.md` (`db/tools/generar-diccionario.sh`). Documentar los cambios en `docs/etapa2/cambios-oltp.md`.
- [x] **Paso 6:** commit `feat(oltp): versión y change_seq por cita, contrato de extracción y corte consistente`.

## Etapa 3: Paquete `medicitas_olap`, base de control y utilidades transversales

> **Resultado (hecho, PR #5).** Desviaciones: migraciones en `olap/medicitas_olap/migraciones/` (viajan en el
> paquete); `olap-init` ejecuta `python -m medicitas_olap inicializar` (migra `ctl` y crea el catálogo); las pruebas
> de control quedaron en `tests/integracion/test_control.py` con un esquema temporal por prueba (no una base
> `medicitas_ctl_test`); los resultados de pytest van a un archivo temporal que `scripts/etapa2/pruebas.sh` convierte
> en la matriz y en `evidencias/junit-olap.xml`. **Pendientes heredados:** los métodos de publicación de `Control`
> (`crear_publicacion`, `registrar_particion`, …) no existen todavía, solo sus tablas; se crean en las Etapas 6 y 8.
> El fixture `instantanea_hechos` se crea en la Etapa 6. `thrift` tiene dos funciones: `ejecutar(sql)` (sin
> resultado) y `consultar(sql) -> list[tuple]`.

**Requisitos:** E2-3, E2-6 (métricas) y la base de las pruebas.

**Archivos:**
- Crear:
  - `olap/pyproject.toml`
  - `olap/medicitas_olap/{__main__,config,sesion,thrift,ctl,bloqueo,fallas,metricas}.py`
  - `olap/ctl/migraciones/V001__ctl.sql`
  - `olap/tests/conftest.py`, `olap/tests/unit/test_ctl.py` y `olap/tests/herramientas/matriz.py`
- Añadir el servicio `olap-tests` (perfil `test`, target `pruebas`, redes `default`, `olap` y `bi`, mismo volumen y mismo UID).

**Interfaces producidas:**
- `config.Entorno` (dataclass) para `principal` y `perf`, con:
  - las rutas `raw`, `staging` y `warehouse`;
  - la base Hive, `wh` o `wh_perf`.
- `sesion.crear_sesion(app: str) -> SparkSession`: con Hive habilitado y UTC.
- `thrift.conectar() -> Connection` (PyHive) y `thrift.ejecutar(sql, params=None) -> list[tuple]`.
- `ctl.Control(dsn)`:
  - Punto de control y lotes:
    - `checkpoint(fuente) -> int`
    - `crear_lote(modo, desde_seq) -> int`
    - `cerrar_lote(lote_id, hasta_seq, corte_en, filas: dict, ruta)`
    - `marcar_lote_listo_y_avanzar(lote_id)`, en una sola transacción
    - `lotes_pendientes() -> list[int]`, que devuelve los LISTO no aplicados en orden
  - Publicaciones:
    - `crear_publicacion(run_id, lotes) -> int`
    - `registrar_particion(pub, tabla, particion, anterior, nueva, filas)`
    - `marcar_particion(pub, tabla, particion, estado)`
    - `publicacion_en_curso() -> Publicacion | None`
    - `estado_publicacion(pub, estado)`
  - Métricas: `registrar_metrica(run_id, tarea, intento, conteos: Conteos, inicio, fin, estado)`.
- `metricas.Conteos`, dataclass con `leidos`, `aplicados`, `sin_cambio`, `duplicados`, `obsoletos`, `conflictos`, `cuarentena` e `inferidos`. **Invariante:** `leidos == aplicados + sin_cambio + duplicados + obsoletos + conflictos + cuarentena`.
- `bloqueo.exclusion_etl(control) -> ContextManager`, con `pg_try_advisory_lock`. Si no obtiene el bloqueo, lanza `EjecucionSolapada`.
- `fallas.punto_de_falla(nombre)`: lanza `FallaInyectada` solo si `MEDICITAS_PERMITIR_FALLAS=1` **y** `MEDICITAS_FALLA == nombre`.
- Tablas de control `ctl.*`:
  - `checkpoint(fuente PK, ultimo_change_seq, lote_id, actualizado_en)`.
  - `lote(lote_id, modo ∈ {inicial,incremental,inyeccion,perf}, desde_seq, hasta_seq, corte_en, estado ∈ {EXTRAYENDO,LISTO,DESCARTADO}, ruta, filas jsonb, run_id, creado_en, validado_en, aplicado_en_pub)`.
  - `publicacion(publicacion_id, run_id, lotes bigint[], estado ∈ {PREPARANDO,PREPARADA,PUBLICANDO,COMPLETADA,REVERTIDA,FALLIDA}, …)`.
  - `publicacion_particion(…, ubicacion_anterior, ubicacion_nueva, filas, estado ∈ {PENDIENTE,MOVIDA,APLICADA,VERIFICADA})`.
  - `ejecucion(run_id, modo, estado, inicio, fin)` y `metrica_tarea(…)`.
  - `migracion(version, aplicada_en)`.

**Pasos:**
- [x] **Paso 1: escribir las pruebas, que deben fallar.** Usan la base `medicitas_ctl_test`, que crea el fixture.
  - `test_checkpoint_no_avanza_si_lote_no_listo`
  - `test_marcar_listo_avanza_checkpoint_atomicamente` (con una falla inyectada a mitad)
  - `test_exclusion_etl_impide_solape` `req("E2-6")`
  - `test_fallas_requieren_permiso_explicito`
  - `test_invariante_de_conteos`
- [x] **Paso 2: implementar.** `olap-init` aplica las migraciones de `ctl` de forma idempotente.
- [x] **Paso 3: plugin de `conftest.py`.**
  - Define el marcador `req(*codigos)`, el fixture `spark` en modo local y el fixture `instantanea_hechos(base)`. Este último devuelve un hash de las filas ordenadas; se comparan hashes, no bytes.
  - `pytest_sessionfinish` escribe `docs/etapa2/evidencias/resultados.json`.
  - `herramientas/matriz.py --write` reemplaza el bloque entre `<!-- matriz:inicio -->` y `<!-- matriz:fin -->` en `docs/etapa2/matriz-trazabilidad.md`. Columnas: Requisito | Qué exige | Pruebas | Resultado | Evidencia. Sigue la convención de `tests/tools/matriz-cobertura.mjs` y lista los códigos E2/CA/SCD2 que no tienen pruebas.
- [x] **Paso 4:** `docker compose --profile test run --build --rm olap-tests pytest olap/tests/unit -q` debe dar **PASS**.
- [x] **Paso 5:** commit `feat(olap): base de control, exclusión de corridas, inyección de fallas y matriz de trazabilidad`.

## Etapa 4: Extracción por lotes recuperable

> **Resultado (hecho, PR #6).** Carga inicial real: lote 1, ventana (0, 4046], 4030 citas. Desviaciones: la firma
> real es `extraer(spark, control, run_id, modo, raiz_raw, oltp_dsn, al_cortar=None)` y
> `validar_lote_crudo(control, run_id, lote_id)`; el crudo escribe los nulos explícitos (`ignoreNullFields=false`); un
> reintento descarta solo los lotes que quedaron en EXTRAYENDO. **Pendiente heredado:** `inyeccion.py`
> (`inyectar_lote`) NO se implementó; pasa a la Etapa 6.

**Requisitos:** E2-1, E2-2, E2-3, E2-4 (corte inicial), CA4 (extracción), R1.

**Archivos:**
- Crear `olap/medicitas_olap/{esquemas,manifiesto,extraccion,inyeccion}.py`.
- Pruebas: `olap/tests/unit/test_manifiesto.py` y `olap/tests/integracion/test_extraccion.py`.
- Documentar en `docs/etapa2/extraccion.md`.

**Interfaces producidas:**
- `esquemas.CRUDO: dict[str, StructType]`, para `citas`, `clinicas`, `profesionales` y `servicios`. Todos los campos son STRING, más `_registro_corrupto`. También `esquemas.VERSION_ESQUEMA = 1`.
- Escritura del crudo: `timestampFormat="yyyy-MM-dd'T'HH:mm:ss.SSSSSSXXX"`, para no perder microsegundos. La lectura con `PERMISSIVE` hace `cache()` antes de filtrar `_registro_corrupto`, porque Spark lo exige.
- Estructura de cada lote, en `/data/medicitas/raw/lote000042/`:
  - `{citas,clinicas,profesionales,servicios}/part-*.json.gz`
  - `_MANIFIESTO.json` = `{lote_id, modo, ventana:{desde_excl,hasta_incl}, corte_en, esquema_version, entidades:{<e>:{filas, archivos:[{ruta,filas,sha256}], esquema_ddl}}, estado:"COMPLETO", run_id}`
- `manifiesto.escribir_atomico(dir_lote, dict)`: escribe un `.tmp` y hace `os.replace`.
- `manifiesto.validar(dir_lote) -> ResultadoValidacion`: recuenta filas y recalcula SHA-256.
- `extraccion.extraer(run_id, modo: Literal["inicial","incremental"]) -> int lote_id`:
  1. Lote en estado EXTRAYENDO con `desde = checkpoint` (0 en el modo inicial).
  2. `registrar_corte()` vía psycopg en READ COMMITTED; confirma de inmediato.
  3. Spark JDBC lee `olap.v_citas` con `change_seq` en `(desde, hasta]`, usando `partitionColumn=change_seq` y 4 particiones. Las dimensiones se leen completas.
  4. Escribe en `raw/_tmp/lote000042-<uuid>/` y luego hace `os.rename` al destino.
  5. Escribe el manifiesto.
  - Puntos de falla: `extraccion.durante_escritura` y `extraccion.antes_manifiesto`.
- `extraccion.validar_lote_crudo(run_id, lote_id)`: si el manifiesto valida, llama a `marcar_lote_listo_y_avanzar`; si no, marca el lote DESCARTADO y lanza un error.
- `inyeccion.inyectar_lote(dir_jsonl, run_id, modo="inyeccion") -> lote_id`: crea un lote con manifiesto a partir de JSONL. La usan el conjunto de control, el generador de rendimiento y las demostraciones de la defensa (repetir un lote, inyectar una versión antigua).

**Pasos:**
- [x] **Paso 1: escribir las pruebas, que deben fallar.**
  - Unitarias:
    - `test_manifiesto_atomico_no_deja_parcial`
    - `test_validar_detecta_filas_y_sha_distintos` `req("E2-3")`
    - `test_microsegundos_preservados` `req("E2-5")`
  - De integración:
    - `test_carga_inicial_lee_todo_hasta_el_corte` `req("E2-4")`
    - `test_incremental_trae_altas_y_cambios` `req("E2-2","CA2")`
    - `test_cambio_tras_corte_llega_en_siguiente_lote` `req("E2-2","CA4")`
    - `test_falla_antes_de_manifiesto_no_avanza` `req("E2-3","CA4")`: falla la tarea, el checkpoint no cambia y el reintento trae todo.
    - `test_falla_durante_escritura_ignora_temporal` `req("E2-3","CA4")`
    - `test_crudo_sin_pii` `req("E2-10")`
- [x] **Paso 2: implementar.** El subcomando `extraer` usa `bloqueo.exclusion_etl` y `metricas`.
- [x] **Paso 3:** `scripts/etapa2/carga-inicial.sh` ejecuta `extraer --modo inicial` y `validar-crudo` con `docker compose exec airflow-scheduler`. Las pruebas deben dar **PASS**.
- [x] **Paso 4:** documentar en `extraccion.md`:
  - el contrato;
  - el argumento de corrección del corte;
  - la diferencia entre corte inicial e incremental: es el mismo mecanismo con `desde=0`, las filas que aparezcan en ambos se resuelven por versión y no hace falta detener escrituras;
  - la reanudación tras una falla.
- [x] **Paso 5:** commit `feat(olap): extracción por lotes con corte consistente, manifiesto y punto de control`.

## Etapa 5: Catálogo y modelo dimensional

> **Resultado (hecho, PR #9).** Las 8 tablas existen en `wh` y `wh_perf`. Son EXTERNAL Parquet en
> `file:/data/medicitas/warehouse/<base>.db/<tabla>` y `olap-init` las crea en cada arranque.
>
> **Pruebas:** 63/63, con 10 nuevas.
>
> **Desviaciones:**
> - El DDL está en `olap/medicitas_olap/sql/ddl/`, no en `olap/sql/ddl/`, porque la imagen solo instala el paquete.
>   Las bases siguen en `catalogo.BASES`, así que no hay `00_bases.sql`.
> - `catalogo.columnas(tabla)` lee el DDL y es la única fuente de columnas para Spark (`dimensiones.alinear`).
> - `catalogo.columnas_bi(vista)` pasa a la Etapa 8, que es donde se crean las vistas `bi`.
> - `fact_cita` suma `fecha_atencion_sk` y `fecha_creacion_sk` (los dos roles de `dim_fecha`).
> - `dim_fecha` y `dim_estado` se **construyen** aquí (`dimensiones.dim_fecha`, `dim_estado`); la Etapa 6 las
>   escribe con las demás.
> - CLI nuevo: `diccionario`.
> - Los scripts de `scripts/etapa2/` ahora funcionan en Git Bash (Windows): se agregó `MSYS_NO_PATHCONV` y la matriz
>   se genera en el contenedor si no hay `python3`.

**Requisitos:** E2-7, R4 (modelo y catálogo).

**Archivos:**
- Crear `olap/sql/ddl/*.sql` y `olap/medicitas_olap/transformacion/{claves,dimensiones}.py`. **Ampliar** `olap/medicitas_olap/catalogo.py`, que ya existe (hoy solo crea las bases `wh`, `wh_perf` y `bi`; lo llama `olap-init` vía `python -m medicitas_olap inicializar`).
- Pruebas: `olap/tests/unit/test_dimensiones.py` y `olap/tests/integracion/test_catalogo.py`.
- Documentar en `docs/etapa2/modelo-dimensional.md` y `docs/etapa2/diccionario-warehouse.md`.

**Interfaces producidas:** todas son tablas EXTERNAL Parquet con `COMMENT` por columna y `LOCATION 'file:…'`.
- `claves.sk(*cols) -> Column` = `xxhash64(concat_ws('|', …))` (BIGINT). `validar_unicidad_sk(df)` lanza error si hay colisión.
- Dimensiones:
  - `wh.dim_clinica(clinica_sk BIGINT, clinica_id, codigo, nombre, zona_horaria, activa, es_inferido)`
  - `wh.dim_servicio(servicio_sk, servicio_id, clinica_id, nombre, duracion_min, especialidad_id, especialidad, activo, es_inferido)`
  - `wh.dim_profesional(profesional_sk, profesional_id, clinica_id, nombre_mostrado, especialidades, activo, atributos_hash, vigente_desde, vigente_hasta, es_actual, es_inferido)`. Aquí se define la estructura SCD2; la lógica llega en la Etapa 7.
  - `wh.dim_fecha(fecha_sk INT = yyyymmdd, fecha, anio, trimestre, mes, nombre_mes, dia, dia_semana, nombre_dia, es_fin_de_semana)`. Su rango sale **de los datos** (mínimo y máximo de creación y atención, ±1 año) y se amplía cuando hace falta; la clave es determinista. Tiene dos roles: creación y atención.
  - `wh.dim_estado(estado_sk SMALLINT, estado, es_final, orden)`, con 5 filas.
- DDL de `wh.fact_cita`, `wh.cuarentena` (partición `lote`) y `wh.meta_carga`.
- `dimensiones.construir_scd1(instantanea, previa, clave_natural, sk) -> DataFrame`: aplica tipo 1 y conserva las filas previas no presentes, que se marcan `activo` según la fuente y nunca se borran.
- `dimensiones.miembros_inferidos(claves_faltantes, dim) -> DataFrame`: crea filas `es_inferido=true` con la misma SK determinista.
- `catalogo.crear(entorno)`: idempotente, vía Thrift. `catalogo.columnas_bi(vista) -> list[(nombre, tipo)]` es la **única fuente** de las columnas de cada vista `bi`.

**Pasos:**
- [x] **Paso 1: escribir las pruebas, que deben fallar.**
  - `test_sk_deterministas_entre_reconstrucciones` `req("E2-7")`
  - `test_inferido_se_reemplaza_sin_cambiar_sk` `req("E2-7")`
  - `test_dim_fecha_cubre_rango_de_datos`
  - `test_tablas_consultables_en_sesion_nueva` `req("E2-7","CA1")`, de integración: `DESCRIBE TABLE EXTENDED` vía Thrift muestra el proveedor Parquet y la ubicación `file:/data/medicitas/warehouse/wh.db/…`.
- [x] **Paso 2: implementar.** `olap-init` y la tarea `asegurar_catalogo` del DAG llaman a `catalogo.crear()`.
- [x] **Paso 3: documentar el modelo.**
  - Grano: **una cita identificada dentro de una clínica**, como snapshot acumulativo.
  - Medidas, atributos y relaciones, y los roles de fecha.
  - Claves deterministas y política de **miembro inferido** (con la alternativa descartada).
  - Particionamiento justificado: periodo de los filtros, sin particiones diminutas, `sortWithinPartitions(clinica_id, cita_id)` para aprovechar estadísticas Parquet por clínica.
  - Generar `diccionario-warehouse.md` con `python -m medicitas_olap diccionario`.
- [x] **Paso 4:** commit `feat(olap): catálogo Hive, dimensiones con claves deterministas y miembros inferidos`.

## Etapa 6: Transformación de hechos y carga histórica inicial

> **Resultado (hecho, PR #10).** La transformación completa está en `olap/medicitas_olap/transformacion/`
> (`validacion`, `hechos`, `fusion` y `ejecutar`). La carga inicial real se hizo con
> `scripts/etapa2/carga-inicial.sh` y una publicación mínima temporal (`publicacion.publicar_minimo`). El
> detalle está en `docs/etapa2/transformacion.md`.
>
> **Pruebas y carga:**
> - **pytest:** 90/90 con `scripts/etapa2/pruebas.sh`: las 63 anteriores y 27 nuevas (24 unitarias y 3 de integración).
> - **Carga inicial real:** lote 1, ventana `(0, 4078]`, con 4060 citas, 3 clínicas, 11 profesionales y 12 servicios.
>   - La transformación dio `leidos = aplicados = 4060`, sin cuarentena ni inferidos.
>   - Publicación 1: 13 meses locales, de `2026-10` a `2028-11`.
> - **Comprobación por Thrift, en una sesión nueva:**
>   - `count(*)` de `wh.fact_cita` = 4060, igual a las citas del lote;
>   - `dim_fecha` tiene 1826 filas y `dim_estado` 5, y la cuarentena está vacía;
>   - ningún hecho queda sin su dimensión;
>   - 29 citas tienen fecha local distinta de la fecha UTC;
>   - las ubicaciones son versionadas, por ejemplo `…/fact_cita/mes_atencion=2026-10/v000001`.
>
> **Desviaciones:**
> - El reproceso por `meses` pasa a la Etapa 9, junto con el parámetro del DAG.
> - `ejecutar.aplicar(spark, citas, dims, previo) -> Resultado` es la transformación sin entrada ni salida, y
>   `transformar(spark, control, run_id, entorno, lotes=None)` la rodea de E/S. Las dependencias se inyectan, como
>   en `extraer`.
> - `fusion.deduplicar` devuelve 4 conjuntos (únicas, duplicados, obsoletos, conflictos), porque los conteos los
>   necesitan. `fusion.resolver` agrega las filas *desplazadas*. `reconstruir_particiones` hace todas las
>   particiones afectadas juntas.
> - El punto de falla se llama `transformacion.staging_parcial`: el hecho se escribe con una sola escritura.
> - `publicacion_particion.ubicacion_nueva` guarda la carpeta definitiva (`…/v000017`), y `ubicacion_anterior`
>   queda vacía: la anota la Etapa 8 al mover.
> - `Control.lotes_pendientes(modos)` filtra por modo: el warehouse principal no toma los lotes `perf`.
> - CLI nuevo: `transformar`, `publicar` (mínima) e `inyectar`.
> - No hay diagrama propio; el flujo está en `transformacion.md`.

**Requisitos:** E2-4, E2-5, E2-7, CA3 y CA5 (parciales), R2. Al cerrar la semana 1 debe existir la carga histórica en Parquet.

**Archivos:**
- Crear `olap/medicitas_olap/transformacion/{validacion,hechos,fusion,ejecutar}.py`.
- Crear `olap/medicitas_olap/inyeccion.py` (heredado de la Etapa 4): `inyectar_lote(dir_jsonl, control, run_id, raiz_raw, modo="inyeccion") -> lote_id`, que copia JSONL a un lote con manifiesto (reutilizar `manifiesto.py` y `ctl.crear_lote/cerrar_lote/marcar_lote_listo_y_avanzar`; los modos `inyeccion` y `perf` no mueven el checkpoint).
- Agregar a `olap/tests/conftest.py` el fixture `instantanea_hechos(base)` (heredado de la Etapa 3): hash de las filas ordenadas de `fact_cita`, sin metadatos de carga.
- Pruebas: `olap/tests/unit/test_validacion.py`, `test_hechos.py`, `test_fusion.py` y `test_sin_pandas.py`.

**Interfaces producidas:**
- `validacion.validar_citas(crudas, dims) -> (validas, rechazadas)`.
  - Motivos: `REGISTRO_MALFORMADO`, `CAMPO_OBLIGATORIO:<campo>`, `ESTADO_INVALIDO`, `FECHA_INVALIDA`, `PERIODO_INVALIDO` (fin ≤ inicio), `VERSION_INVALIDA` y `CLINICA_INCONSISTENTE` (profesional o servicio de otra clínica conocida).
  - Cada rechazo lleva `clase ∈ {INVALIDO, CONFLICTO}`, `registro_json`, `lote_id` y `entidad`.
  - Una referencia a una dimensión **desconocida** no se rechaza: genera un miembro inferido y suma en `Conteos.inferidos`.
- `hechos.normalizar(validas, dims) -> DataFrame`, con las columnas de `fact_cita`:
  - Claves: `clinica_id`, `cita_id`, `profesional_id`, `servicio_id` y las SK.
  - Estado: `estado`, `estado_sk` y las banderas `es_reservada`, `es_atendida`, `es_ausente`, `es_cancelada`, `es_reprogramada` (TINYINT).
  - Tiempos: `atencion_inicio_utc`, `atencion_fin_utc`, `atencion_inicio_local`, `fecha_atencion` (local), `creada_en_utc`, `fecha_creacion` (local) y `cancelada_en_utc`.
  - Reprogramación: `cita_origen_id` y `es_originada_por_reprogramacion`.
  - Medida: `anticipacion_horas DOUBLE`.
  - Control: `version_aplicada`, `hash_contenido`, `lote_aplicado` y `mes_atencion`.
- `fusion.deduplicar(entrantes) -> (unicas, conflictos)`: deja una fila por `(clinica_id, cita_id)` con el `(version, hash_contenido)` máximo. Mismo hash: duplicado. Hash distinto con la misma versión: el perdedor va a `CONFLICTO_VERSION`.
- `fusion.resolver(entrantes, existentes) -> Resolucion(ganadoras, sin_cambio, obsoletas, conflictos, particiones_afectadas)`. Gana la de mayor `(version, hash)`. Las particiones afectadas son el destino más la ubicación anterior.
- `fusion.reconstruir_particion(fact_P, ganadoras) -> DataFrame`: `(fact_P ANTI JOIN claves ganadoras) ∪ ganadoras de P`, con `sortWithinPartitions`.
- `ejecutar.transformar(run_id, entorno, lotes=None, meses=None) -> publicacion_id`:
  - Lee **todos** los lotes LISTO no aplicados, o los indicados. Si se pasan `meses`, recalcula sobre todo el crudo el máximo por cita y filtra.
  - Escribe `staging/p000017/{fact_cita/mes_atencion=X, dim_*, cuarentena/lote=N}`. La cuarentena se escribe por lote con sobrescritura, así que es idempotente.
  - Registra las particiones PENDIENTE y marca la publicación PREPARADA.
  - Punto de falla: `transformacion.tras_primera_particion`. Si falla, el staging se descarta y no hay efectos visibles.

**Pasos:**
- [x] **Paso 1: escribir las pruebas unitarias, que deben fallar.**
  - `test_rechaza_con_motivo` `req("E2-5","CA5")`, parametrizada por motivo.
  - `test_duplicados_exactos_colapsan` `req("E2-5","CA3")`
  - `test_conflicto_version_determinista` `req("E2-5","CA5")`: aplicar A→B y B→A da el mismo hecho y el perdedor queda en cuarentena. Corresponde al Review Focus 2.
  - `test_version_antigua_no_revierte` `req("E2-5","E2-8","CA5")`
  - `test_version_igual_es_sin_cambio_no_obsoleta`
  - `test_fecha_local_distinta_de_utc` `req("E2-5")`: `2025-01-31T23:30-05:00` en Bogotá da `mes_atencion='2025-01'`. Corresponde al Review Focus 3.
  - `test_referencia_desconocida_crea_inferido_sin_perder_cita` `req("E2-5","E2-7")`
  - `test_reconstruccion_conserva_citas_ajenas` `req("E2-8","CA4")`
  - `test_cambio_de_particion_considera_ambas` `req("E2-8")`
  - `test_reaplicar_mismo_lote_es_identico` `req("E2-8","CA3")`
  - `test_inicial_vs_inicial_mas_incremental` `req("E2-4")`: el hash de los hechos coincide.
  - `test_reprogramacion_vincula_identidades` `req("E2-8","CA2")`
  - `test_invariante_de_conteos_por_corrida` `req("E2-6")`
  - `test_sin_pandas` `req("E2-5")`: análisis estático de `transformacion/`.
- [x] **Paso 2: implementar.** La carga inicial es el caso en que no existe `fact_cita` previa.
- [x] **Paso 3: integración.** Ejecutar `carga-inicial.sh`, luego `transformar` y una publicación **mínima temporal** (`SET LOCATION` directo; se reemplaza en la Etapa 8). El `count(*)` vía Thrift debe ser igual al número de citas del OLTP.
- [x] **Paso 4:** commit `feat(olap): transformación PySpark con validación, cuarentena, deduplicación por versión y carga inicial`.

---

# Semana 2 — Integración de extremo a extremo (Etapas 7–11)

## Etapa 7: SCD tipo 2 en `dim_profesional` (módulo de grupos de tres)

> **Resultado (hecho, PR #11).** `dim_profesional` guarda una versión por cada cambio de especialidades, nombre o
> actividad, y cada cita apunta a la versión vigente cuando se creó. Una versión nueva reasocia las citas ya
> publicadas creadas desde entonces, y solo se reconstruyen sus meses. Todo en [`scd2.md`](docs/etapa2/scd2.md).
>
> **Pruebas:** 9 nuevas (8 unitarias y 1 E2E contra el OLTP real), todas pasan. Regresión: 97/97 pytest en 23 min 45 s (todas menos
> `test_catalogo.py`, que necesita Thrift y no se tocó).
>
> **Desviaciones:**
> - La hizo Sebastián sobre el código de Emmanuel, por decisión del equipo.
> - `fusionar` recibe una fila por profesional **y lote** (`scd2.instantaneas`) y abre versiones en orden de lote: si
>   una corrida aplica varios lotes, mirar solo el último perdería cambios intermedios.
> - Las validaciones viven en `scd2.py` (`validar_vigencias`, `validar_asociacion`) y las llama `ejecutar.aplicar`;
>   la Etapa 8 las llama desde `validar_staging`.
> - Las columnas del profesional en `bi.v_citas` pasan a la Etapa 8, donde se crean las vistas `bi`.
> - La E2E encadena lo publicado en memoria (`ejecutar.publicado`): la publicación con compuerta es de la Etapa 8.
> - `validar_dimension` recibe `marcas_de_tiempo` para conservar `cambio_en`, que la tabla no guarda.
> - Pruebas extra: `test_vigencias_rotas_se_detectan`.

**Requisitos:** §5, R7.

**Archivos:**
- Crear `olap/medicitas_olap/transformacion/scd2.py`.
- Modificar `hechos.py` y `fusion.py`.
- Pruebas: `olap/tests/unit/test_scd2.py` y `olap/tests/integracion/test_scd2_e2e.py`.
- Documentar en `docs/etapa2/scd2.md`.

**Interfaces producidas:**
- `scd2.fusionar(previa, instantanea) -> ResultadoSCD2(dim, nuevas_versiones[profesional_id, vigente_desde])`.
  - Atributos tipo 2: `especialidades`, `nombre_mostrado` y `activo`.
  - **Solo** se crea una versión nueva si cambia `atributos_hash`. Una actualización ajena de `users` mueve `cambio_en`, pero no crea versión.
  - Al crear una versión nueva:
    - Se cierra la actual con `vigente_hasta = desde_nueva`.
    - `desde_nueva = greatest(cambio_en, previa.vigente_desde + 1µs)`.
    - `sk = claves.sk(profesional_id, vigente_desde)`.
  - La primera versión empieza en `1900-01-01`, con intervalos `[desde, hasta)` y `9999-12-31` como abierto.
- **Instante de negocio:** `creada_en_utc` de la cita.
  - `hechos.asignar_profesional_sk` hace el join `vigente_desde ≤ creada_en_utc < vigente_hasta`.
  - **Reasociación:** las particiones con hechos de profesionales que tienen `nuevas_versiones` y `creada_en_utc ≥ vigente_desde` se marcan afectadas y se recalcula su SK.
- `bi.v_citas` expone **ambas** vistas del profesional:
  - `profesional_id` y `profesional_nombre` (versión actual, para desgloses estables);
  - `especialidades_al_crear` (versión histórica).
- Validaciones en `validar_staging`:
  - sin solapes;
  - exactamente una versión `es_actual` por profesional;
  - la vigencia cubre `creada_en_utc` de cada hecho.

**Pasos:**
- [x] **Paso 1: escribir las pruebas, que deben fallar.**
  - `test_cambio_crea_version_sin_solape` `req("SCD2")`
  - `test_repetir_cambio_no_crea_version` `req("SCD2")`
  - `test_cambio_ajeno_no_crea_version` `req("SCD2")`
  - `test_reconstruccion_desde_todo_el_crudo_igual_a_vigente` `req("SCD2")`: mismas versiones, mismas SK y mismas vigencias.
  - `test_hecho_anterior_y_posterior_al_cambio` `req("SCD2")`
  - `test_actualizar_estado_no_mueve_asociacion` `req("SCD2","E2-8")`
  - `test_reasociacion_tardia` `req("SCD2")`
- [x] **Paso 2: prueba E2E `test_scd2_e2e.py`**, con marcas de tiempo reales sobre el OLTP:
  1. Crear la cita A y ejecutar el pipeline.
  2. Insertar una especialidad para P.
  3. Crear la cita B y ejecutar el pipeline.
  4. Verificar A→v1, B→v2 y sin solape.
  5. Cancelar A y ejecutar el pipeline: A sigue en v1.
  6. Repetir el cambio: no aparece una v3.
- [x] **Paso 3:** implementar. En `scd2.md` documentar el instante elegido y estos límites:
  - si hay varias modificaciones entre dos extracciones, colapsan en una versión;
  - `cambio_en` es la última modificación observada;
  - antes de la primera extracción solo existe la versión 1900;
  - las citas del seed creadas antes del alta del profesional caen en la versión inicial.
- [x] **Paso 4:** commit `feat(olap): dimensión profesional SCD2 con vigencias, claves deterministas y reasociación`.

## Etapa 8: Publicación recuperable con compuerta

> **Resultado (hecho, PR #12).** La transformación deja la publicación en staging (PREPARANDO);
> `publicacion.validar_staging` revisa lo escrito y la deja PREPARADA; `publicacion.publicar` cierra la compuerta
> (vistas `bi` bloqueadas con el mismo `DESCRIBE`), mueve cada partición con bitácora, recuenta en una sesión nueva,
> escribe `meta_carga` y abre. `recuperacion.recuperar` completa (roll-forward) o revierte una publicación cortada.
> Todo en [`publicacion-recuperacion.md`](docs/etapa2/publicacion-recuperacion.md).
>
> **Pruebas:** 9 nuevas de integración contra el metastore y el Thrift reales, todas pasan (la de reinicio con
> `scripts/etapa2/reinicio-ca1.sh`). Regresión: 107 pasan y 1 se salta (la de
> reinicio, que pasa aparte con su script) en 21 min 18 s, con `test_catalogo.py` incluido.
>
> **Desviaciones:**
> - Las funciones reciben `control` y `entorno` (y `spark` la validación); cada `Entorno` tiene su `base_bi`.
> - `columnas_bi` sale de `DESCRIBE QUERY` sobre el SELECT de `sql/bi/`, que vive dentro del paquete.
> - `meta_carga` y la nueva `meta_ejecucion` se particionan por `publicacion_id` y se escriben con `pyarrow`: Thrift
>   no puede hacer `INSERT` (volumen de solo lectura). Una pila con el catálogo anterior necesita `limpiar.sh`.
> - Las validaciones de SK y SCD2 salieron de `ejecutar.aplicar` y viven en `validar_staging`.
> - Se agregó `test_validacion_rechaza_staging_que_pierde_citas`.
> - Las pruebas se escribieron antes del código pero no se corrieron en rojo (fallaban al importar).
> - La invalidación de Superset queda escrita pero sin probar hasta la Etapa 11.

**Requisitos:** E2-8 (publicación), CA4 (publicación), R4.

**Archivos:**
- Crear `olap/medicitas_olap/{publicacion,recuperacion,superset_cache}.py` y `olap/sql/bi/*.sql`.
- Pruebas: `olap/tests/integracion/test_publicacion.py`.
- Documentar en `docs/etapa2/publicacion-recuperacion.md`.

**Interfaces producidas:**
- `publicacion.validar_staging(pub)` (Spark). Lanza `ValidacionFallida` si falla cualquiera de estas reglas:
  - unicidad de `(clinica_id, cita_id)` en el hecho completo resultante;
  - campos obligatorios;
  - toda SK del hecho existe en su dimensión;
  - unicidad de las SK;
  - las reglas SCD2;
  - **conservación**: toda cita de una partición previa que no está en el lote sigue presente con la misma versión;
  - los conteos por partición coinciden con `ctl`.

  Si todo pasa, la publicación queda PREPARADA.
- `publicacion.cerrar_compuerta(pub)`, vía PyHive:
  1. Pone la publicación en PUBLICANDO.
  2. Reemplaza cada vista con `CREATE OR REPLACE VIEW bi.<v>` usando la definición **bloqueada**: `SELECT CAST(raise_error('MediCitas: publicación en curso (pub N); reintente') AS <t>) AS <c>, … FROM (SELECT 1) t WHERE raise_error('…') IS NULL`. Cada columna y el filtro dependen del error, con los mismos nombres y tipos que `catalogo.columnas_bi`.
  3. Llama a `superset_cache.invalidar()`.
  4. Espera el **drenaje**: ninguna ejecución SQL `RUNNING` en la API REST de la UI de Thrift (`/api/v1/applications/<id>/sql`), con un máximo de 60 s.
- `publicacion.aplicar_particiones(pub)`, para cada partición en estado PENDIENTE o MOVIDA:
  1. En el contenedor de Airflow, `os.rename(staging/p…/…, warehouse/wh.db/fact_cita/mes_atencion=X/v000017)`. La partición pasa a MOVIDA.
  2. Vía PyHive, `ALTER TABLE wh.fact_cita ADD IF NOT EXISTS PARTITION (…) LOCATION 'file:…'` o `… PARTITION (…) SET LOCATION 'file:…'`. La partición pasa a APLICADA.
  - Las dimensiones usan `SET LOCATION` hacia `dim_x/v000017`.
  - Punto de falla: `publicacion.tras_primera_particion`.
- `publicacion.verificar_y_abrir(pub)`:
  1. Recuenta en una sesión Thrift **nueva** y compara con `ctl`. Las particiones pasan a VERIFICADA.
  2. Añade a `wh.meta_carga` (`publicacion_id`, `lotes`, `corte_hasta_seq`, `corte_en`, `completada_en` y los conteos) y copia las métricas de la corrida a `wh.meta_ejecucion`, que alimenta el tablero de operación.
  3. Restaura las vistas normales.
  4. Marca COMPLETADA y los lotes como aplicados.
  5. `invalidar()`. Si falla, **falla la tarea**.
  - Punto de falla: `publicacion.antes_abrir`.
- `recuperacion.recuperar() -> Literal["NADA","COMPLETADA","REVERTIDA","DESCARTADA"]`:
  - Publicación en PUBLICANDO con staging íntegro: **roll-forward**.
  - Staging dañado: restaurar `ubicacion_anterior`, abrir y marcar REVERTIDA.
  - Publicación en PREPARANDO o PREPARADA: borrar el staging y marcar FALLIDA. Los lotes siguen en LISTO.
- `publicacion.limpiar_versiones(conservar=3)`: borra solo los directorios que el metastore ya no referencia.
- `superset_cache.invalidar()`:
  1. Login de `svc_etl` (sesión con cookie y token CSRF).
  2. `POST /api/v1/cachekey/invalidate` con `{"datasource_uids": ["<id>__table", …]}` de los datasets `bi`.
  - Si `SUPERSET_URL` está vacío no hace nada; ese modo solo se usa en las pruebas unitarias.

**Pasos:**
- [x] **Paso 1: escribir las pruebas de integración, que deben fallar.**
  - `test_publicacion_normal_actualiza_y_abre` `req("E2-8")`
  - `test_vista_bloqueada_falla_en_toda_forma_de_consulta` `req("E2-8")`: `SELECT *`, `count(*)`, `WHERE clinica_codigo='CR-SJ-001'` y `DISTINCT`, todos vía Thrift, deben fallar con "publicación en curso". Debe ocurrir también con el hecho vacío, y `DESCRIBE` debe ser idéntico en los dos estados.
  - `test_falla_tras_primera_particion_bloquea_consultas` `req("E2-8","CA4")`:
    1. Preparar un lote que toque 2 meses y ejecutar con la falla `publicacion.tras_primera_particion`.
    2. Las consultas a `bi.v_citas` fallan.
    3. `recuperar()` devuelve COMPLETADA.
    4. Las consultas funcionan, los conteos coinciden con lo esperado y **ninguna cita ajena al lote desaparece** (se compara contra una instantánea previa).
  - `test_reversion_si_staging_danado` `req("E2-8","CA4")`
  - `test_falla_en_transformacion_sin_efectos_visibles` `req("CA4")`
  - `test_bloqueo_persiste_tras_reinicio` `req("E2-8","CA1","CA4")`: lo orquesta `reinicio-ca1.sh`.
  - `test_lote_vacio_publica_solo_meta` `req("E2-6","E2-8")` (Review Focus 5)
  - `test_limpieza_no_borra_ubicaciones_vigentes`
- [x] **Paso 2:** implementar y reemplazar la publicación mínima de la Etapa 6. Las pruebas deben **PASAR**.
- [x] **Paso 3:** documentar el protocolo en `publicacion-recuperacion.md`:
  - diagrama de estados de `ctl.publicacion` y de `publicacion_particion`;
  - por qué sobrescribir archivos no es atómico;
  - directorios inmutables y caché de relaciones desactivada;
  - drenaje;
  - política de roll-forward o reversión;
  - la alternativa descartada;
  - la retención de versiones.
- [x] **Paso 4:** commit `feat(olap): publicación por particiones con compuerta, bitácora y recuperación`.

## Etapa 9: DAG de Airflow

> **Resultado (hecho, PR #13).** `olap/dags/medicitas_etl.py` encadena las 13 tareas tal como se describen
> abajo, coordinadas por `ctl`. `scripts/etapa2/ejecutar-dag.sh` dispara y espera. El reproceso por `meses`, que venía
> pendiente de la Etapa 6, quedó en `transformar --meses`. Todo en [`dag.md`](docs/etapa2/dag.md).
>
> **Pruebas:** regresión con la pila aislada `mc-dag` completa (con Airflow y `MEDICITAS_PERMITIR_FALLAS=1`): 114
> pasan y 1 se salta (la de reinicio, que corre aparte con `reinicio-ca1.sh`) en 37 min 45 s. Son las 107 anteriores
> más 7 nuevas: la estructura del DAG, el cierre de `ctl.ejecucion` y las 5 de `test_dag.py` (incremental, métricas,
> reproceso por mes, falla con reintentos y corridas sin solape). La corrida programada quedó en
> `docs/etapa2/evidencias/dag-programado.txt`.
>
> **Desviaciones:**
> - `ctl` ganó `iniciar_ejecucion`, `cerrar_ejecucion`, `ejecucion` y `lotes_aplicados`. `registrar_metrica` toma
>   el intento de `AIRFLOW_CTX_TRY_NUMBER`, porque si no los jobs Spark pisaban la métrica del intento anterior.
> - El vigilante también deja `ctl.ejecucion` en FALLIDA (cubre un job que muere sin registrar su métrica).
> - `validar-staging` acepta `--run-id` y registra su métrica.
> - `MEDICITAS_PERMITIR_FALLAS` llega al entorno de Airflow desde la variable del mismo nombre al levantar
>   (por defecto 0); `olap-tests` recibe las credenciales de la API de Airflow.
> - `test_dag.py` se salta, con el motivo a la vista, si Airflow no responde (la regresión normal no lo levanta).
> - `ejecutar-dag.sh` deja el DAG activo: si lo volviera a pausar, la corrida programada que crea al despausar
>   quedaría en cola.

**Requisitos:** E2-6, R3.

**Archivos:**
- Crear `olap/dags/medicitas_etl.py` y `scripts/etapa2/ejecutar-dag.sh`.
- Pruebas: `olap/tests/unit/test_dag_estructura.py` y `olap/tests/integracion/test_dag.py`.
- Documentar en `docs/etapa2/dag.md`.

**Interfaces producidas:**
- `dag_id="medicitas_etl"`, `schedule="0 */2 * * *"`, `catchup=False`, `max_active_runs=1`, `is_paused_upon_creation=True`.
- Reintentos: `retries=2`, `retry_delay=1min` con backoff. Las tareas Spark usan `pool="spark"`.
- Cómo se lanzan los jobs Spark: como `BashOperator` (con `append_env=True`, para conservar `JAVA_HOME` y las cadenas
  de conexión del contenedor) que ejecuta `python -m medicitas_olap <comando> --run-id {{ run_id }}`, igual que
  `scripts/etapa2/carga-inicial.sh`. PySpark arranca Spark en modo local dentro del scheduler. No se usa
  `SparkSubmitOperator` porque no existe la conexión `spark_local` (ver el Resultado de la Etapa 1) y el CLI ya crea y
  cierra su propia sesión. Donde abajo dice "SparkSubmit", léase ese `BashOperator`.
- `params`, cada uno con su esquema JSON:
  - `modo ∈ {incremental, inicial, reprocesar}`, por defecto `incremental`.
  - `lotes: list[int]` y `meses: list[str]`.
  - `falla_simulada: str = ""`: solo se respeta si el contenedor tiene `MEDICITAS_PERMITIR_FALLAS=1`, y sirve para mostrar en la UI una falla, sus reintentos y la compuerta cerrada.
- Tareas:
  1. `recuperar_publicacion` (Python)
  2. `asegurar_catalogo` (Python, Thrift)
  3. `elegir_rama` (Branch: en `reprocesar` salta los dos pasos siguientes)
  4. `extraer` (SparkSubmit)
  5. `validar_lote_crudo` (Python)
  6. `transformar` (SparkSubmit, `trigger_rule=none_failed_min_one_success`)
  7. `validar_staging` (SparkSubmit)
  8. `cerrar_compuerta`, `aplicar_particiones` y `verificar_y_abrir` (Python, Thrift)
  9. `limpiar_versiones`
  10. `registrar_ejecucion` (`all_done`: cierra `ctl.ejecucion`)
  11. `vigilante` (`one_failed`: lanza una excepción para que la corrida quede `failed`; patrón *watcher*, porque los callbacks de DAG corren en el dag-processor sin reintentos)
- Coordinación a través de `ctl`, no de XCom. Cada job registra `metrica_tarea` y una línea JSON de resumen en su log.

**Pasos:**
- [x] **Paso 1: escribir las pruebas, que deben fallar.**
  - Unitaria: `test_dag_estructura` `req("E2-6")`. Verifica que `DagBag` carga sin errores, las dependencias, `max_active_runs`, el pool, los `trigger_rule` de `transformar`, `registrar_ejecucion` y `vigilante`, y los esquemas de los parámetros.
  - De integración, disparando por REST v2 con JWT y `logical_date: null`:
    - `test_corrida_manual_incremental_exitosa` `req("E2-6","CA2")`
    - `test_reprocesar_periodo_sin_editar_codigo` `req("E2-6","E2-4")`: reprocesar un mes desde el crudo deja una partición idéntica a la vigente.
    - `test_tarea_fallida_no_aparenta_exito` `req("E2-6")`: con `falla_simulada=publicacion.tras_primera_particion`, `aplicar_particiones` queda `failed` tras los reintentos, la siguiente tarea queda `upstream_failed`, la corrida queda `failed` y la compuerta sigue cerrada. La corrida siguiente recupera.
    - `test_no_hay_corridas_solapadas` `req("E2-6")`
    - `test_metricas_registradas` `req("E2-6")`
- [x] **Paso 2: implementar.** `ejecutar-dag.sh [conf-json]` dispara el DAG y espera su estado.
- [x] **Paso 3: evidencia de ejecución programada.** Despausar el DAG durante una ventana del cron y guardar `airflow dags list-runs` con una corrida `scheduled__` en `docs/etapa2/evidencias/dag-programado.txt`.
- [x] **Paso 4:** documentar `dag.md`: tareas, dependencias, parámetros, reintentos, concurrencia, reproceso, logs y métricas, y la demostración de falla.
- [x] **Paso 5:** commit `feat(olap): DAG medicitas_etl con parámetros, reintentos, ramas, vigilante y métricas`.

## Etapa 10: Indicadores en Spark SQL y conjunto de control

> **Resultado (hecho, PR #14; falta la revisión R5 de los esperados).** Las cuatro consultas están en `olap/medicitas_olap/sql/indicadores/` y las
> ejecuta `indicadores.calcular`. `scripts/etapa2/control.sh` carga el conjunto de control con el DAG real, en las
> cuatro fases, y `scripts/etapa2/rastrear.sh` muestra el recorrido de una cita. Detalle en
> [`indicadores.md`](docs/etapa2/indicadores.md) y [`datos-control.md`](docs/etapa2/datos-control.md).
>
> **Pruebas:** con el conjunto cargado por `control.sh` en la pila aislada `mc-ind`, las 24 nuevas pasan en 4 min 15 s
> (6 unitarias de `test_indicadores.py`, 4 de `test_calidad.py` y 14 de `test_conciliacion.py`, que compara cada
> clínica × desglose con `esperados.yaml`). Regresión completa: 138 pasan y 1 se salta (la de reinicio) en 44 min 21 s.
> Además, la tabla de citas de `datos-control.md` coincide con el OLTP cargado y con `esperados.yaml` (cruce con un
> script aparte, sin el código del pipeline). El rastreo de 900101 quedó en `docs/etapa2/evidencias/rastreo-900101.txt`.
>
> **Desviaciones:**
> - Las consultas van en `olap/medicitas_olap/sql/indicadores/` y no en `olap/sql/indicadores/`: así se instalan con
>   el paquete (`package-data`), igual que `sql/ddl` y `sql/bi`, y las encuentra cualquier contenedor.
> - El reinicio de la capa analítica es un comando (`python -m medicitas_olap reiniciar --confirmar`) y no un job
>   aparte: borra `wh`, `bi`, el crudo, el staging y `ctl` dentro del candado del ETL y recrea el catálogo. No toca
>   el OLTP ni el entorno `perf`.
> - La imagen de pruebas copia `olap/datos`; el cliente de la API de Airflow pasó de `test_dag.py` a
>   `olap/tests/airflow.py`, para que lo use también la prueba de repetir lote.
> - Se agregó `scripts/etapa2/rastrear.sh`, que el plan nombra en el riesgo R8.
> - `ejecutar-dag.sh` ganó `--activar`, y si encuentra el DAG pausado espera la corrida programada que Airflow crea al
>   despausarlo. Esa corrida es incremental y, con el punto de control en 0, hace la carga completa: en la primera
>   prueba de `control.sh` la fase 1 (`inicial`) se rechazó por eso.
> - **Revisión de los esperados por un segundo integrante (R5): pendiente.** La hoja para firmarla está al final de
>   `datos-control.md`.

**Requisitos:** E2-9 (consultas), §4 (datos de control), CA3, CA5, CA6, R4.

**Archivos:**
- Crear `olap/sql/indicadores/*.sql`, `olap/medicitas_olap/indicadores.py`, `olap/datos/control/*` y `scripts/etapa2/control.sh`.
- Pruebas: `olap/tests/integracion/test_conciliacion.py` y `test_calidad.py`.
- Documentar en `docs/etapa2/indicadores.md` y `docs/etapa2/datos-control.md`.

**Interfaces producidas:**
- Consultas sobre `bi.v_citas`, con parámetros nombrados de Spark (`spark.sql(texto, args=…)`, o equivalentes en PyHive) `:clinica_codigo`, `:desde`, `:hasta` y `:desglose ∈ {profesional, servicio, ninguno}`. Incluyen también el predicado `mes_atencion BETWEEN` (Etapa 12).
  - a) `COUNT(*)` por `estado` y `mes_atencion` (más el desglose). `reprogramada` es un estado propio.
  - b) `SUM(es_ausente) / NULLIF(SUM(es_atendida)+SUM(es_ausente), 0)`.
  - c) `SUM(es_cancelada) / NULLIF(SUM(es_reservada+es_atendida+es_ausente+es_cancelada), 0)`.
  - d) `AVG(CASE WHEN es_reprogramada = 0 THEN anticipacion_horas END)`. La cita nueva de una reprogramación usa su propia `creada_en`.
  - Los desgloses agrupan por `profesional_id` y el nombre actual. Un denominador nulo devuelve `NULL` ("sin datos"), nunca 0.
- `indicadores.calcular(nombre, **params) -> list[Row]`.
- `rastreo.rastrear(clinica_codigo, cita_id)` imprime el recorrido completo, que es la herramienta de la defensa (R8):
  - fila del OLTP (versión y `change_seq`);
  - lotes crudos que la contienen;
  - cuarentena;
  - fila de `fact_cita` y su partición y ubicación;
  - versión SCD2 asociada;
  - fila en `bi.v_citas`.
- Conjunto de control:
  - **Estructura:** clínicas `CTRL-A`, `CTRL-B` (Bogotá) y `CTRL-C`, de 2 a 3 especialidades, 6 profesionales y fechas absolutas en enero–marzo de 2025.
  - **`fase1.sql`** (como `mc_owner`): todos los estados, 2 reprogramaciones, una cita en el borde de mes local, un mes vacío en `CTRL-C` y un periodo con solo reprogramadas (denominador nulo en d).
  - **`fase2.sql`:**
    - cancelaciones y desenlaces;
    - una especialidad nueva para un profesional, con INSERT de `created_at = updated_at = '2025-02-15T12:00Z'` explícitos (el trigger de `updated_at` es solo BEFORE UPDATE, así que no hace falta desactivarlo);
    - citas creadas antes y después de ese instante.
  - **`lote-anomalias/`:** un duplicado exacto, una versión atrasada, una fila por motivo inválido y un `CONFLICTO_VERSION`.
  - **`lote-dimension-tardia/`:** una cita con un profesional desconocido; un lote posterior trae ese profesional y resuelve el miembro inferido.
  - **`esperados.yaml`:** literales **calculados a mano** por clínica × mes × desglose. `datos-control.md` muestra la derivación de cada número. Nunca se generan con el código del pipeline.

**Pasos:**
- [x] **Paso 1:** diseñar el conjunto en una tabla y calcular a mano los esperados. Un segundo integrante los revisa, como evidencia de independencia del resultado esperado (R5). *(Falta la revisión del segundo integrante.)*
- [x] **Paso 2: escribir las pruebas, que deben fallar.**
  - `test_cuatro_indicadores_coinciden_con_control` `req("E2-9","CA6")`
  - `test_periodo_vacio_sin_datos` `req("E2-9","CA6")`
  - `test_denominador_nulo_devuelve_null` `req("E2-9","CA6")`
  - `test_cuarentena_con_motivo` `req("CA5")`
  - `test_version_atrasada_no_revierte` `req("CA5","E2-5")`
  - `test_dimension_tardia_se_resuelve` `req("E2-7")`
  - `test_scd2_control_antes_y_despues` `req("SCD2")`
  - `test_repetir_lote_deja_hechos_e_indicadores_iguales` `req("CA3","E2-8")`: tomar el hash de los hechos y de los indicadores, reprocesar el mismo lote e inyectarlo duplicado; los hashes no cambian.
- [x] **Paso 3:** `control.sh` reinicia solo la capa analítica: vacía `ctl`, borra `wh` y `bi` y el volumen mediante un job, y recrea el catálogo. Luego ejecuta en orden:
  1. `fase1` y el DAG en modo `inicial`.
  2. `fase2` y el DAG en modo `incremental`.
  3. Inyección de anomalías y de la dimensión tardía, y el DAG en modo `incremental`.
  4. El lote que resuelve la dimensión y el DAG en modo `incremental`.

  Las pruebas deben **PASAR**.
- [x] **Paso 4:** escribir `indicadores.md`:
  - qué representa cada indicador y su fórmula;
  - limitaciones: no es tiempo real, el periodo es la fecha local de atención programada y no hay ocupación de agenda;
  - tratamiento de los nulos.
- [x] **Paso 5:** commit `feat(olap): indicadores Spark SQL, conjunto de control, conciliación y rastreo de citas`.

## Etapa 11: Superset (dashboard, caché, roles y RLS automatizados)

> **Resultado (hecho, PR #16).** Assets YAML versionados en `olap/superset/assets/`
> (Spark SQL, `v_citas`, `v_ultima_carga`, `v_calidad`, 7 gráficos y 2 tableros: `indicadores-citas` y `operacion-etl`),
> `olap/superset/clinicas.yaml` (seed + `CTRL-A/B/C`) y `olap/superset/bootstrap_seguridad.py`. Se unificó
> `DATA_CACHE_CONFIG = {**CACHE_CONFIG}` en `superset_config.py` porque en Superset 6.1 `/api/v1/cachekey/invalidate`
> borra en `cache_manager.cache` mientras `chart/data` escribe en `cache_manager.data_cache`. 10/10 pruebas de integración
> nuevas en verde (`test_superset_aislamiento.py` y `test_superset_dashboard.py`), incluyendo `superset_cache.invalidar()`
> con `svc_etl`. Pendiente opcional: capturas de apoyo visual en `docs/etapa2/evidencias/superset/`.
> **Corrección en la revisión de la entrega:** profesional y servicio eran solo filtros nativos; ahora el tablero
> tiene además las tablas **Indicadores por profesional** e **Indicadores por servicio** (9 gráficos en total), y
> `test_superset_dashboard.py` concilia cada gráfico con su configuración guardada, desgloses incluidos.

**Requisitos:** E2-9 (dashboard), E2-10, E2-11 (automatización), CA6 (visual), CA7, R4, R5.

**Archivos:**
- Crear:
  - `olap/superset/assets/…` (exportación YAML)
  - `olap/superset/clinicas.yaml` (`codigo → usuario`)
  - `olap/superset/bootstrap_seguridad.py`
  - `olap/imagenes/superset/{superset_config.py,init.sh}`
- Pruebas: `olap/tests/integracion/test_superset_aislamiento.py` y `test_superset_dashboard.py`.
- Documentar en `docs/etapa2/seguridad.md`.

**Interfaces producidas:**
- **`superset_config.py`:**
  - `SECRET_KEY` y la URI de la base salen del entorno.
  - Caché: `CACHE_CONFIG` y `DATA_CACHE_CONFIG` en Redis (`superset-cache`), con un timeout por defecto de 86400 s. La invalidación explícita es la vía principal; el timeout es solo un techo.
  - `STORE_CACHE_KEYS_IN_METADATA_DB=True`, que viene en False y es requisito de `/cachekey/invalidate`.
  - `FEATURE_FLAGS={"DASHBOARD_RBAC": True, "ENABLE_TEMPLATE_PROCESSING": False}`.
  - `ALLOW_ADHOC_SUBQUERY=False`, `PUBLIC_ROLE_LIKE=None` y `AUTH_USER_REGISTRATION=False`.
- **Base de datos** "Spark SQL (MediCitas)": `hive://hive@spark-thrift:10000/bi`, con `expose_in_sqllab=False` y `allow_dml=False`.
- **Datasets físicos:**
  - `v_citas`;
  - `v_ultima_carga`: `dim_clinica × meta_carga`, así que tiene `clinica_codigo`;
  - `v_calidad`: solo admin; también lleva `clinica_codigo`.
  - Métricas guardadas con las fórmulas de la Etapa 10 y `cache_timeout` por dataset.
- **Tablero `indicadores-citas`:**
  - 4 gráficos con título y unidades (`%` y horas), más la tabla "Última actualización (corte)".
  - Filtros nativos: clínica, rango de `fecha_atencion` y desglose. (Hecho: filtros de clínica, periodo, profesional y
    servicio, más dos tablas que agrupan por profesional y por servicio.)
- **Tablero `operacion-etl`:** reservado al rol Admin bajo RBAC. Muestra cuarentena por motivo, publicaciones y métricas.
- **`bootstrap_seguridad.py`** (contexto Flask, idempotente, reejecutable):
  - `Clinica_Lector`: `can_read` sobre Dashboard y Chart, `can_explore_json`, `can_dashboard` y `datasource_access` **solo** sobre `v_citas` y `v_ultima_carga`. Sin `sql_lab`, `can_write`, `database_access`, `can_csv`, `can_samples` ni drill-to-detail.
  - Roles `Clinica_<codigo>` y usuarios `analista.sanjose`, `analista.cartago` y `analista.bogota`, todos desde `clinicas.yaml`.
  - RLS *Regular* `clinica_codigo = '<codigo>'` sobre **todos** los datasets de `bi`.
  - RLS *Base* `1 = 0`, que excluye solo a Admin y a los roles de clínica.
  - `ETL_Cache` (`can_invalidate` sobre CacheRestApi) y el usuario `svc_etl`.
- **`init.sh`:** `db upgrade` → admin (si no existe) → `superset init` → zip e `import-dashboards` (sobrescribe) → `bootstrap_seguridad.py`.

**Pasos:**
- [x] **Paso 1:** construir el tablero una vez en la UI con los datos de control. Exportarlo, descomprimirlo en `assets/` y revisar que no quede ninguna contraseña.
- [x] **Paso 2: escribir las pruebas, que deben fallar.** Usan la API REST de Superset con la sesión de cada cuenta.
  - `test_clinica_ve_solo_sus_filas` `req("CA7","E2-10")`
  - `test_parametros_manipulados_no_filtran_otra_clinica` `req("CA7")`. Prueba cada uno de estos casos:
    - filtro ad hoc `clinica_codigo = 'CR-CA-001'`;
    - `extras.where = "1=1) OR (1=1"`;
    - subconsulta sobre `wh.fact_cita`, que se rechaza;
    - `form_data` con el `slice_id` de otra clínica.
  - `test_cache_no_cruza_clinicas` `req("CA7")`: A calienta la caché y B envía el mismo `form_data`; B solo recibe lo suyo.
  - `test_sin_sql_lab_ni_edicion_ni_muestras` `req("CA7","E2-10")`: estas llamadas devuelven 403:
    - `POST /api/v1/sqllab/execute/`
    - `PUT /api/v1/dataset/<id>`
    - `GET /api/v1/rowlevelsecurity/`
    - `GET/POST /api/v1/database/`
    - los endpoints de samples y drill-to-detail
    - `chart/data` sobre `v_calidad`
  - `test_otro_dashboard_denegado` `req("CA7")`
  - `test_usuario_sin_rol_de_clinica_no_ve_nada` `req("CA7")`
  - `test_dashboard_refleja_lote_sin_cache_obsoleta` `req("CA6","E2-9")`: el valor cambia **sin** `force` tras cancelar una cita y ejecutar el DAG, y la última actualización avanza.
  - `test_compuerta_cerrada_superset_error_no_cacheado` `req("E2-8","E2-9")` (Review Focus 4)
  - `test_cuatro_graficos_coinciden_con_control` `req("CA6")`
- [x] **Paso 3:** implementar. Ejecutar `down -v && up --build -d`, luego `control.sh` y las pruebas: deben dar **PASS**.
- [ ] **Paso 4: inspección visual.** Capturas por cuenta en `docs/etapa2/evidencias/superset/`. Son apoyo y no reemplazan las pruebas.
- [x] **Paso 5:** escribir `seguridad.md`:
  - las cuentas de servicio y sus permisos;
  - redes, quién resuelve a quién y puertos publicados;
  - consolas reservadas al evaluador;
  - datos sintéticos y ausencia de PII;
  - por qué Thrift no tiene autenticación (aislado por red y nunca expuesto a usuarios finales);
  - invalidación y expiración de caché.
- [x] **Paso 6:** commit `feat(superset): tablero de indicadores, roles por clínica, RLS y caché automatizados`.

**Fin de la semana 2:** el recorrido funciona de extremo a extremo: API → OLTP → DAG → warehouse → Superset.

---

# Semana 3 — Verificación, rendimiento y entrega (Etapas 12–14)

## Etapa 12: Datos de rendimiento y optimización medida

> **Resultado (hecho, PR #16).** Se implementaron `olap/generador/generar.py`,
> `olap/bench/experimento.py`, `scripts/etapa2/rendimiento.sh`, `olap/tests/unit/test_generador.py` (2/2 en verde) y
> `docs/etapa2/rendimiento.md`. Además se corrigió `publicacion.py` (`_vigentes_entorno`) para aislar `wh_perf` de `wh`
> en `ctl`. Con 432 500 citas en 36 particiones (35 MiB Parquet), la poda por `mes_atencion` redujo los archivos leídos
> de 36 a 3 (91.7 % menos bytes) y el tiempo medio de `1.2955 s` (±`0.2065 s`) a `0.8036 s` (±`0.1322 s`), speedup
> **1.61×**, con equivalencia verificada por SHA-256 (`equivalentes=True`).
> **Corrección en la revisión de la entrega:** el filtro de `_vigentes_entorno` se aplicaba después del
> `DISTINCT ON` de `ctl.ubicaciones_vigentes`, y una publicación de `wh_perf` tapaba la ubicación vigente de `wh` en
> las particiones con el mismo nombre. El filtro pasó al SQL (`test_ubicacion_vigente_no_la_tapa_otro_entorno`).
> Además, `--rapido` ya no pisa las evidencias del informe y `ORDEN=BA` invierte el orden de las variantes.

**Requisitos:** E2-12, §4 (conjunto generado), CA8 (experimento reproducible), R6.

**Archivos:**
- Crear `olap/generador/generar.py`, `olap/bench/experimento.py` y `scripts/etapa2/rendimiento.sh`.
- Prueba: `olap/tests/unit/test_generador.py`.
- Documentar en `docs/etapa2/rendimiento.md` y guardar resultados en `docs/etapa2/evidencias/rendimiento/`.

**Interfaces producidas:**
- `generar.py --semilla 42 --clinicas 5 --profesionales-por-clinica 12 --meses 36 --citas-por-dia-profesional 10`:
  - Escribe **lotes crudos** JSONL con el contrato de la Etapa 4: uno inicial y 3 incrementales con cambios de estado, duplicados y reprogramaciones.
  - Usa `random.Random(semilla)` y los registra con `inyeccion.inyectar_lote(…, modo="perf")` en `--entorno perf`, es decir, en `wh_perf`.
  - Apunta a unos 1,0 M de citas. Declarar y justificar el tamaño: unos 30–40 MB de Parquet, particiones mensuales que no quedan diminutas y ejecuciones de segundos.
- `experimento.py --variante {A,B} --repeticiones 5 --calentamiento 1` ejecuta el indicador a) sobre un periodo de 3 meses en `wh_perf`:
  - **A:** filtra solo por `fecha_atencion BETWEEN`, sin poda.
  - **B:** añade `mes_atencion BETWEEN`, con poda.
  - Por cada ejecución guarda en CSV el tiempo, `numFiles` / `filesSize` / particiones leídas (métricas del nodo Scan) y `EXPLAIN FORMATTED`.
  - Compara el hash del resultado ordenado entre A y B.

**Pasos:**
- [x] **Paso 1: escribir las pruebas, que deben fallar.**
  - `test_generador_determinista`: misma semilla, mismo hash; otra semilla, otro hash.
  - `test_variantes_equivalentes` `req("E2-12")`
- [x] **Paso 2:** implementar. `rendimiento.sh` genera los datos, ejecuta `transformar` y `publicar` en `perf` y luego el experimento. Las condiciones se mantienen iguales en todas las corridas:
  - una sesión por variante;
  - `CLEAR CACHE` antes de cada ejecución;
  - sin otra carga en la máquina;
  - la máquina se declara con `nproc` y `free -h`.
- [x] **Paso 3:** escribir `rendimiento.md`:
  - las condiciones;
  - el cuello de botella visto en el plan (`PartitionFilters: []` y todos los archivos leídos);
  - una tabla con media y desviación;
  - el efecto de la caché del SO y del calentamiento (por qué se descarta la primera ejecución);
  - la dispersión;
  - limitaciones: una sola máquina, Spark local y que el tablero filtra por `fecha_atencion` sin poda, explicando por qué no se usó un dataset virtual.
- [x] **Paso 4:** commit `perf(olap): generador con semilla y experimento de poda de particiones`.

## Etapa 13: Suite de aceptación CA1–CA8, regresión y evidencias

> **Resultado (hecho, PR #16).** Se implementaron `test_recorrido_api.py` (3/3
> en verde: CA2 real vía gateway + Keycloak), `test_privacidad.py` (2/2 en verde: E2-10 sin PII en esquemas, crudo ni
> logs de Airflow), `scripts/etapa2/test_red_superset.sh`, `scripts/etapa2/recursos.sh`, `scripts/etapa2/probar.sh` y
> `docs/etapa2/pruebas.md`. Se amplió `reinicio-ca1.sh` con reinicio y verificación de Superset (en verde) y se corrió
> la regresión aislada de la Etapa 1 (`regresion-etapa1.sh`, **167/167 en verde**).
> **Corrección en la revisión de la entrega:** `probar.sh` registra cada verificación en shell (requisitos, resultado
> y registro en `evidencias/scripts/`), sigue aunque un paso falle y regenera la matriz con pytest y los scripts; la
> matriz muestra las pruebas saltadas (⏭️) en vez de contarlas como aprobadas. La corrida completa está en
> `docs/etapa2/ESTADO.md`.

**Requisitos:** CA1–CA8, R5, y la evidencia de R1–R4.

**Pasos:**
- [x] **Paso 1: `test_recorrido_api.py`.** Usa `requests` contra el gateway y tokens de Keycloak por password grant, como `tests/integration/helpers.js`.
  - `test_crear_y_cancelar_desde_api_llega_al_warehouse` `req("CA2","E2-1","E2-2")`:
    1. Como `recepcion.sanjose` (contraseña `medicitas`), crear una cita futura en un día libre, con la idea de `freeDay` de `tests/integration/db.js`.
    2. Cancelarla.
    3. Disparar el DAG por REST.
    4. El hecho queda `cancelada` con versión 2.
  - `test_desenlace_desde_api` `req("CA2")`: se prepara una cita pasada con `mc_owner`, porque la API no permite reservar en el pasado; luego `POST /appointments/:id/outcome`.
  - `test_reprogramacion_desde_api_concilia_identidades` `req("CA2","E2-8")`
- [x] **Paso 2: `test_privacidad.py`** `req("E2-10")`:
  - los esquemas del crudo y del catálogo no tienen columnas prohibidas;
  - una muestra de identificaciones y nombres de pacientes del seed no aparece en el crudo, en el warehouse ni en los logs de Airflow (`grep` sobre el volumen de logs).
- [x] **Paso 3: `test_red_superset.sh`** `req("E2-10")`, desde el host. Dentro de `superset`, `docker compose exec superset getent hosts db` falla, y lo mismo con `hive-metastore` y `olap-db`. `spark-thrift` sí resuelve.
- [x] **Paso 4: `reinicio-ca1.sh`** `req("CA1")`:
  1. Guardar los conteos actuales.
  2. `docker compose restart spark-thrift hive-metastore superset`.
  3. `pytest -m post_reinicio`: las tablas son consultables por nombre en una sesión nueva, los conteos son iguales y el tablero existe con sus 4 gráficos.
  4. Incluye la variante con la compuerta cerrada (Etapa 8).
- [x] **Paso 5: `regresion-etapa1.sh`** `req("CA8")`:
  1. Levantar un **proyecto aislado**: `docker compose -p mc-ca8` con `DB_PORT=55432 KEYCLOAK_PORT=58080 APP_PORT=53000`, solo con los servicios OLTP (incluye la migración de la Etapa 2, porque `06` está en `db/sql`).
  2. Ejecutar la suite completa con `--profile test run --rm tests`, y además, de forma explícita, `appointments`, `appointment-reschedule`, `auth` y `tenant-isolation`.
  3. `down -v`.
  4. Guardar la salida en `docs/etapa2/evidencias/regresion-etapa1.txt`.
- [x] **Paso 6: `probar.sh`, el comando único del evaluador:**
  1. `down -v` y `up --build -d`, esperando a que todo esté sano.
  2. Pruebas unitarias.
  3. `control.sh`.
  4. Pruebas de integración en orden: contrato → extracción → publicación → DAG → conciliación → Superset → recorrido → privacidad.
  5. `test_red_superset.sh`, `reinicio-ca1.sh` y `regresion-etapa1.sh`.
  6. `rendimiento.sh --rapido`.
  7. `matriz.py --write`.
  8. Exportar a `docs/etapa2/evidencias/`: JUnit, `ctl.ejecucion` y `ctl.metrica_tarea` en Markdown, logs relevantes y `recursos.sh` (`docker stats`).
- [x] **Paso 7:** ejecutar `probar.sh` desde cero **en la máquina de otro integrante**, para comprobar la reproducibilidad (R9), y corregir lo que falle.
  Hecho el 2026-12-06 en la máquina de Sebastián (`probar.sh --limpio`, en verde). Antes hubo que corregir el permiso
  de ejecución de cinco scripts y un choque de `control.sh` con la corrida programada del DAG (ver `ESTADO.md`).
- [x] **Paso 8:** escribir `pruebas.md` con una ficha por prueba: requisitos, preparación, resultado esperado y obtenido. Las fichas se generan desde los docstrings. Revisar que la matriz no deje ningún E2, CA o SCD2 sin cubrir.
- [x] **Paso 9:** commit `test(olap): suite de aceptación CA1–CA8, regresión aislada de la Etapa 1 y evidencias`.

## Etapa 14: Documentación final, diagrama, video, declaración de IA y entrega

> **Resultado (hecho, PR #16, salvo los pasos manuales del grupo).** Se actualizaron `README.md`, `Uso_de_IA.md`,
> `docs/etapa2/README.md` y `docs/etapa2/ESTADO.md`. En la revisión de la entrega se escribió
> `docs/etapa2/guion-video.md` (no había llegado en el PR), se actualizó el diagrama de arquitectura (seguía con
> las Etapas 5–11 como pendientes), se corrigió la declaración de IA y se corrió `probar.sh --limpio` completo.
> Pendientes del grupo: grabar el video y enlazarlo en `LINK_VIDEO.md`, firmar la revisión R5 de
> `datos-control.md`, practicar la defensa, y crear el tag `etapa2` y el paquete para TecDigital.

**Requisitos:** §7 (entregables 1–5), R8, R9.

- [x] **Paso 1:** actualizar `diagramas/etapa2-arquitectura.drawio` (páginas lógica y física) con lo construido en las Etapas 5–13 y volver a exportar con `diagramas/exportar.sh`. Se adelantó en la corrección de la Etapa 1: los diagramas ya están en draw.io, separados en lógico y físico, y `docs/diagramas.md` y `docs/etapa2/arquitectura.md` ya no usan Mermaid. (Las páginas se pusieron al día con las Etapas 5–13 en la revisión de la entrega.)
- [x] **Paso 2:** añadir al `README.md` raíz una sección "Etapa 2":
  - requisitos de la máquina (RAM medida y núcleos);
  - `cp .env.example .env && docker compose up --build -d`;
  - URLs y puertos;
  - cuentas: admin solo para el evaluador y analistas por clínica;
  - comandos: control, carga inicial, lanzar o reprocesar el DAG, `probar.sh`, rendimiento, `rastrear.sh`, `limpiar.sh` (`down -v`);
  - enlaces a `docs/etapa2/` y al video.
- [x] **Paso 3:** revisar que `docs/etapa2/` cubra todo §7.2:
  - README reproducible, diagrama y esquemas de extracción;
  - modelo y diccionario;
  - el DAG;
  - fórmulas y justificaciones;
  - particionamiento y ubicaciones;
  - validaciones de integridad;
  - publicación y recuperación;
  - corte inicial e incremental;
  - idempotencia, orden y fallas;
  - aislamiento;
  - la matriz;
  - el informe de rendimiento.
- [x] **Paso 4:** en `Uso_de_IA.md`, añadir la sección "Etapa 2" con la estructura de la Etapa 1: herramientas, partes por integrante, decisiones del grupo y verificaciones manuales (recálculo de los esperados y revisión del protocolo de publicación).
- [ ] **Paso 5: video de 10 minutos como máximo.** El guion va en `docs/etapa2/guion-video.md` y sigue este orden (el guion está listo; falta grabar):
  1. Crear y cancelar una cita en la API.
  2. Disparar el DAG y mostrar tareas y métricas.
  3. Ver el indicador cambiar en Superset, con filtros.
  4. Repetir un lote y mostrar que el hash no cambia.
  5. `falla_simulada`: el DAG falla y la consulta queda bloqueada; luego se recupera.
  6. Una clínica no ve a otra.

  Enlazar el video en `LINK_VIDEO.md` y en el README.
- [ ] **Paso 6: defensa.** Cada integrante usa `rastrear.sh` para seguir una cita desde la transacción hasta el indicador. También practica:
  - `inyectar_lote` con una versión antigua;
  - repetir un lote;
  - mostrar el avance del checkpoint en `ctl`;
  - responder qué pasa si se cae la publicación y dónde se evita un duplicado.
- [ ] **Paso 7: entrega.** Sin `node_modules`, `.venv`, `.env` ni volúmenes, y con `git status` limpio. Luego `git tag -a etapa2 -m "Entrega Etapa 2"`, push y `git archive --format=zip etapa2`.
- [x] **Paso 8:** commit `docs(etapa2): documentación, diagrama, guion del video y declaración de IA` (se hizo como `docs(etapa2): README final, declaración de IA y cierre de entrega`; las correcciones de la revisión van en un commit aparte).

---

## Trazabilidad rúbrica → etapas (grupo de tres)

| Criterio (pts) | Dónde se gana | Evidencia clave |
|---|---|---|
| R1 Extracción por lotes (12) | E2, E4 | Contrato `olap`, `registrar_corte` y sus pruebas de espera, timeout y cita antigua; manifiestos; falla sin avance del checkpoint |
| R2 ETL con Spark (15) | E6, E7, E10 | Cuarentena con motivo; deduplicación determinista entre corridas; la versión no revierte; inicial = inicial+incremental; `test_sin_pandas`; CA3, CA5 |
| R3 Airflow (11) | E9 | Ramas, parámetros, reintentos, `max_active_runs`, vigilante, falla visible en la UI, corrida programada, métricas |
| R4 Warehouse e indicadores (15) | E5, E8, E10, E11 | Estrella catalogada con claves deterministas; compuerta probada en todas las formas de consulta; recuperación; CA1, CA4, CA6; tablero exportado |
| R5 Calidad, seguridad y pruebas (7) | E2, E11, E13 | Matriz E2/CA, esperados calculados a mano, CA7 completo (gráficos, datasets, caché, parámetros, samples), red y PII, CA8 aislado |
| R6 Optimización (5) | E12 | A/B con 3 o más ejecuciones, plan, métricas de Scan, resultados equivalentes, discusión de cachés |
| R7 SCD2 (5) | E7, E10 | Sin solapes, asociación por `creada_en`, idempotencia, reconstrucción desde el crudo, pruebas antes y después del cambio |
| R8 Defensa (15) | E14 + decisiones | Alternativas descartadas documentadas, `rastrear.sh`, práctica individual del recorrido |
| R9 Profesionalidad (15) | E0, E13, E14 | Un único `up --build -d`, `probar.sh` en otra máquina, commits atribuibles, video, declaración de IA |

## Calendario y reparto (acordado: ≈ 2/5 Sebastián · 2/5 Emmanuel · 1/5 Fabricio)

Cada etapa tiene un peso relativo estimado: 1 = baja, 4 = alta. El total es 43.

| Etapa | Peso | Responsable | Revisa |
|---|---|---|---|
| 0 Andamiaje | 1 | Sebastián | Emmanuel |
| 1 Infraestructura | 4 | Sebastián | Fabricio |
| 2 OLTP y contrato | 3 | Sebastián | Emmanuel |
| 3 Base de control | 2 | Sebastián | Fabricio |
| 4 Extracción | 3 | Sebastián | Emmanuel |
| 5 Modelo dimensional | 2 | Emmanuel | Sebastián |
| 6 Transformación | 4 | Emmanuel | Sebastián |
| 7 SCD2 | 3 | Emmanuel | Fabricio |
| 8 Publicación y recuperación | 4 | Sebastián | Emmanuel |
| 9 DAG | 3 | Emmanuel | Sebastián |
| 10 Indicadores y control | 3 | Emmanuel (los esperados los revisa otro) | Sebastián |
| 11 Superset | 4 | Fabricio | Emmanuel |
| 12 Rendimiento | 2 | Emmanuel | Fabricio |
| 13 Aceptación | 3 | Fabricio | Sebastián |
| 14 Documentación, video y entrega | 2 | Todos: cada quien documenta sus etapas. Fabricio coordina el video | Todos |

Totales aproximados: **Sebastián 17 (≈40 %) · Emmanuel 17 (≈40 %) · Fabricio 7 + video (≈20 %)**. Sebastián toma las primeras etapas (0–4) para acelerar el arranque; Fabricio recibe a cambio la Etapa 13.

- **El responsable hace los commits de su etapa**, desde su cuenta. Así la autoría queda atribuible (R9) y la rama tiene un dueño claro.
- **El revisor aprueba el pull request.** Revisar la etapa de otro también sirve para preparar la defensa individual (R8): cada integrante debe poder explicar todo el flujo.

Por semana:

| Semana | Etapas |
|---|---|
| 1 | 0–6 (andamiaje, infraestructura, OLTP, control, extracción, modelo, transformación y carga inicial) |
| 2 | 7–11 (SCD2, publicación, DAG, indicadores y control, Superset) |
| 3 | 12–14 (rendimiento, aceptación, documentación, video y defensa) |

Las etapas son secuenciales en dependencia. Dentro de una misma semana pueden avanzar en paralelo cuando sus *Interfaces producidas* ya existen. Por ejemplo, la Etapa 5 puede arrancar con lotes inyectados mientras se cierra la 4.

## Verificación de extremo a extremo (criterio de "terminado")

1. `docker compose down -v && cp .env.example .env && docker compose up --build -d` deja todo en `healthy` y los one-shot en `exited (0)`.
2. `scripts/etapa2/probar.sh` termina en verde y la matriz no deja ningún E2, CA o SCD2 sin cubrir.
3. Recorrido manual:
   1. Crear y cancelar una cita con `requests/medicitas.http`.
   2. Ejecutar `scripts/etapa2/ejecutar-dag.sh`.
   3. En `http://127.0.0.1:8088`, como `analista.sanjose`, el indicador y la última actualización cambiaron, y no hay datos de otra clínica.
   4. `ejecutar-dag.sh '{"falla_simulada":"publicacion.tras_primera_particion"}'` deja la corrida en `failed` y la consulta bloqueada; la siguiente corrida recupera.
4. `reinicio-ca1.sh` y `regresion-etapa1.sh` terminan en verde.
5. `scripts/etapa2/rendimiento.sh` reproduce `docs/etapa2/evidencias/rendimiento/`.
6. Revisión final de §7 (entregables) y §8: cada integrante explica el recorrido completo con `rastrear.sh`.
