# Operación de la capa analítica (Etapa 2)

## Arranque

```bash
cp .env.example .env              # valores de desarrollo; el .env real no se sube al repositorio
docker compose up --build -d      # levanta OLTP (Etapa 1) y capa analítica (Etapa 2)
scripts/etapa2/humo.sh            # prueba de humo de la pila analítica
```

El primer `up` descarga unos 5–6 GB de imágenes y construye cuatro propias. Los servicios one-shot (`db-migrate`, `volume-init`,
`olap-init`, `airflow-init` y `superset-init`) terminan en `exited (0)`; el resto queda `healthy`. El DAG **no**
corre al iniciar: está pausado hasta que se active o se dispare a mano.

| Comando | Para qué |
|---|---|
| `scripts/etapa2/humo.sh` | Comprueba la pila: Parquet → metastore → sesión nueva de Thrift → reinicio |
| `scripts/etapa2/beeline.sh` | Consola SQL contra Spark Thrift Server (`-e "SQL"` para una sola sentencia) |
| `scripts/etapa2/limpiar.sh` | `down -v`: borra contenedores y volúmenes de toda la pila |
| `scripts/etapa2/carga-inicial.sh [incremental]` | Carga a mano, sin Airflow: extrae un lote del OLTP (inicial por defecto), lo valida, lo transforma y lo publica con la compuerta; ver `extraccion.md` |
| `scripts/etapa2/ejecutar-dag.sh ['{"modo": …}']` | Lo mismo por el DAG `medicitas_etl`: lo despausa, lo dispara y espera (`--activar` solo despausa); ver `dag.md` |
| `scripts/etapa2/control.sh` | Reinicia la capa analítica (no el OLTP) y carga el conjunto de control en cuatro fases con el DAG; ver `datos-control.md` |
| `scripts/etapa2/rastrear.sh CLINICA CITA` | Recorrido de una cita: OLTP, lotes, cuarentena, hecho, versión SCD2 y `bi.v_citas`; ver `indicadores.md` |
| `scripts/etapa2/reinicio-ca1.sh` | Reinicia el metastore y Thrift en medio de una publicación caída y verifica la recuperación (CA1/CA4) |
| `scripts/etapa2/regresion-etapa1.sh` | Suite completa de la Etapa 1 en un proyecto Compose aislado (`mc-ca8`), que se borra al terminar (CA8) |
| `scripts/etapa2/pruebas.sh` | Pruebas pytest de la Etapa 2: guarda `evidencias/junit-olap.xml` y regenera `matriz-trazabilidad.md` (acepta argumentos de pytest, por ejemplo una ruta) |

## Versiones

Sin el entorno base del docente, el grupo fijó estas versiones y comprobó que funcionan juntas con `humo.sh`.
Todas se fijan por tag exacto; ninguna usa `latest`.

| Componente | Imagen / paquete | Motivo |
|---|---|---|
| Spark Thrift Server | `apache/spark:3.5.7-scala2.12-java17-python3-ubuntu` | Rama estable 3.5 |
| PySpark (jobs) | `pyspark==3.5.7` sobre Temurin 17 JRE | **Igual** a la del Thrift Server: comparten catálogo y formato. La imagen de Airflow (Debian 13) solo ofrece Java 21/25, y Spark 3.5 soporta oficialmente 8, 11 y 17 |
| Hive Metastore | `apache/hive:3.1.3` (modo metastore) + JDBC `postgresql-42.7.8` | Hive 4 retiró llamadas Thrift (`get_table`) que usa el cliente Hive 2.3.9 de Spark 3.5. El JDBC original de la imagen (9.4) no soporta SCRAM-SHA-256 |
| Airflow | `apache/airflow:3.4.0-python3.11`, LocalExecutor, gestor de autenticación FAB | Airflow 2 quedó sin soporte en abril de 2026. Python 3.11 por PySpark 3.5 |
| Superset | `apache/superset:6.1.0` + `pyhive[hive_pure_sasl]==0.7.0` + `psycopg2-binary` | Última estable. Conexión `hive://` contra Spark Thrift Server |
| Bases auxiliares | `postgres:18-alpine` (`olap-db`, `superset-db`), `redis:8.2-alpine` (`superset-cache`) | Las mismas imágenes de la Etapa 1 |

## Servicios, redes y puertos

| Servicio | Redes | Puerto en la máquina | Volumen `olap-data` | Rol |
|---|---|---|---|---|
| `db-migrate` | default | — | — | Migración de la Etapa 2 sobre el OLTP: contrato `olap` y cuenta `mc_olap_extract` (one-shot, idempotente; ver `cambios-oltp.md`) |
| `volume-init` | ninguna | — | lectura/escritura | Crea las zonas del volumen y las entrega al UID 50000 (one-shot) |
| `olap-db` | olap | — | — | PostgreSQL auxiliar: bases `hive_metastore`, `airflow` y `medicitas_ctl` (esquema `ctl`: punto de control, lotes, publicaciones y métricas), cada una con su usuario |
| `hive-metastore` | olap | — | solo lectura | Catálogo persistente de tablas y particiones (Thrift 9083) |
| `spark-thrift` | olap, bi | — | solo lectura | Endpoint SQL del warehouse (HiveServer2 10000, UI 4040) |
| `olap-init` | olap | — | lectura/escritura | En cada arranque (one-shot): aplica las migraciones de la base de control `ctl` y crea las bases `wh`, `wh_perf` y `bi` |
| `airflow-init` | default, olap, bi | — | lectura/escritura | Migra la base de Airflow, crea el admin y el pool `spark` (one-shot) |
| `airflow-apiserver` | default, olap, bi | `127.0.0.1:8081` | lectura/escritura | UI y API REST de Airflow |
| `airflow-scheduler` | default, olap, bi | — | lectura/escritura | Planifica y ejecuta tareas; los jobs Spark corren aquí |
| `airflow-dag-processor` | default, olap, bi | — | lectura/escritura | Lee y valida los DAGs |
| `superset-db` | bi | — | — | Metadatos de Superset |
| `superset-cache` | bi | — | — | Caché de Superset (Redis propio) |
| `superset-init` | bi | — | — | Migra, crea el admin y sincroniza permisos (one-shot) |
| `superset` | bi | `127.0.0.1:8088` | — | Tableros |
| `olap-tests` | default, olap, bi | — | lectura/escritura | Pruebas pytest (perfil `test`, no arranca con `up`; ver `scripts/etapa2/pruebas.sh`) |

Solo se publican puertos en `127.0.0.1`. El 8080 de la máquina sigue siendo de Keycloak (Etapa 1), por eso Airflow
usa el 8081. Thrift y el metastore no se publican: el evaluador entra con `scripts/etapa2/beeline.sh`.

## Zonas del volumen compartido

Todos los contenedores montan el volumen en la **misma ruta**, porque una ubicación guardada en el metastore por un
job tiene que significar lo mismo para el Thrift Server.

```
/data/medicitas/
  raw/          lotes crudos inmutables con manifiesto (Etapa 4)
  staging/      zona de preparación de cada publicación (Etapa 6)
  warehouse/
    wh.db/      tablas Parquet del warehouse
    wh_perf.db/ warehouse aislado del experimento de rendimiento
    bi.db/      base de vistas de consumo (sin archivos propios)
  perf/         lotes crudos y staging del experimento de rendimiento
  bench/        resultados de las mediciones
```

## Recursos medidos

Medidos con `docker stats --no-stream` y la pila en reposo, sin corridas del DAG. La salida completa está en
[`evidencias/recursos-esqueleto.txt`](evidencias/recursos-esqueleto.txt).

<!-- recursos:inicio -->
Máquina de medición: 8 núcleos y 15 GiB de RAM.

| Grupo | Servicios | Memoria en reposo |
|---|---|---|
| Etapa 1 (OLTP) | db, keycloak, admin, agenda, clinical, gateway, redis | ≈ 0,9 GiB (Keycloak 650 MiB) |
| Etapa 2 (analítica) | olap-db, hive-metastore, spark-thrift, airflow ×3, superset, superset-db, superset-cache | ≈ 2,0 GiB |
| **Total** | | **≈ 2,9 GiB** |

Límites de memoria configurados: `airflow-scheduler` 4 GiB (incluye el driver de 2 GiB de los jobs Spark),
`spark-thrift` 2 GiB, `superset` 1,5 GiB y `hive-metastore` 1 GiB. Durante una corrida del DAG el pico esperado es
de unos 5–6 GiB. Se recomiendan 8 GiB de RAM libres para la pila completa. La instalación limpia
(`down -v` + `up --build -d`, con las imágenes ya descargadas) tardó 143 s.
<!-- recursos:fin -->
