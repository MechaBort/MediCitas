# Seguridad, aislamiento, privacidad y caché (Etapa 11)

Este documento describe los controles de aislamiento entre clínicas, permisos mínimos, redes, ausencia de datos personales (PII) y manejo de caché de la capa analítica OLAP de MediCitas (**E2-10**, **E2-9**, **CA7**, **R5**).

## 1. Modelo de seguridad en Apache Superset (denegar por defecto)

La configuración se automatiza en cada arranque mediante `olap/imagenes/superset/init.sh` y `olap/superset/bootstrap_seguridad.py` (sin depender de clics en la consola, **E2-11**).

### Controles globales (`olap/imagenes/superset/superset_config.py`)

| Parámetro | Valor | Propósito |
|---|---|---|
| `FEATURE_FLAGS["DASHBOARD_RBAC"]` | `True` | Cada tablero solo es visible para los roles asignados explícitamente (`indicadores-citas` para `Admin` y `Clinica_Lector`; `operacion-etl` solo para `Admin`). |
| `FEATURE_FLAGS["ENABLE_TEMPLATE_PROCESSING"]` | `False` | Desactiva plantillas Jinja en SQL y evita datasets virtuales, reduciendo la superficie de evasión de RLS. |
| `ALLOW_ADHOC_SUBQUERY` | `False` | Rechaza subconsultas en filtros ad hoc (por ejemplo, intentar leer `wh.fact_cita` desde un gráfico). |
| `PUBLIC_ROLE_LIKE` | `None` | Desactiva el acceso anónimo. |
| `AUTH_USER_REGISTRATION` | `False` | Impide el autorregistro; solo existen cuentas creadas por `init.sh`. |
| `WTF_CSRF_ENABLED` | `True` | Exige token CSRF en llamadas mutables de la API REST. |
| `expose_in_sqllab` / `allow_dml` | `False` / `False` | La conexión `Spark SQL (MediCitas)` no se expone en SQL Lab ni permite DML. |

### Roles y reglas RLS (`olap/superset/bootstrap_seguridad.py` y `olap/superset/clinicas.yaml`)

1. **`Clinica_Lector`**: concentra únicamente permisos de lectura de tableros y gráficos (`can_read` en `Dashboard`, `Chart`, `Dataset`, filtros nativos, `can_explore_json` y `can_dashboard`) y `datasource_access` **exclusivamente** sobre `bi.v_citas` y `bi.v_ultima_carga`.
   - **Prohibido expresamente:** `sql_lab`, `can_write` sobre datasets/gráficos/tableros, `database_access`, acceso a `RowLevelSecurity`, `can_csv`, `can_samples`, drill-to-detail y cualquier acceso a `bi.v_calidad` o a tablas `wh.*`.
2. **`Clinica_<codigo>`**: un rol marcador por clínica declarada en `olap/superset/clinicas.yaml` (`CR-SJ-001`, `CR-CA-001`, `CO-BO-001`, `CTRL-A`, `CTRL-B`, `CTRL-C`). No otorga permisos adicionales; vincula al usuario con su regla RLS.
3. **Reglas RLS *Regular* (`RLS_<codigo>`)**: cláusula `clinica_codigo = '<codigo>'` (grupo `clinica`) aplicada sobre **todos** los datasets de `bi` (`v_citas`, `v_ultima_carga` y `v_calidad`). Un filtro nativo del tablero es solo de conveniencia visual y **nunca** sustituye a la regla RLS.
4. **Regla RLS *Base* (`RLS_Denegar_Sin_Clinica`)**: cláusula `1 = 0` aplicada sobre todos los datasets de `bi`, excluyendo únicamente a `Admin` y a los roles `Clinica_<codigo>`. Cualquier cuenta autenticada que no pertenezca a un rol de clínica recibe cero filas.
5. **`ETL_Cache` y `svc_etl`**: rol de servicio con privilegio mínimo (`can_read` en `SecurityRestApi` y `Dataset`, `can_invalidate` en `CacheRestApi` y `datasource_access` sobre los 3 datasets de `bi` para que `GET /api/v1/dataset/` los liste) usado por `medicitas_olap.superset_cache.invalidar()`. Al no pertenecer a ningún rol `Clinica_<codigo>` ni tener `can_explore_json`, la regla RLS Base `1 = 0` impide que `svc_etl` lea filas.

## 2. Cuentas de servicio y cuentas locales

Todas las contraseñas se inyectan por variables de entorno desde `.env` (no versionado); `.env.example` solo contiene valores de desarrollo local.

| Cuenta | Sistema | Permisos / Alcance |
|---|---|---|
| `mc_olap_extract` | PostgreSQL OLTP (`db`) | Solo `SELECT` sobre las vistas sin PII del esquema `olap` y `EXECUTE` sobre `olap.registrar_corte()`. Sin acceso a tablas base ni a `clinical.*`. |
| `olap_ctl` | PostgreSQL auxiliar (`olap-db`, base `medicitas_ctl`) | Dueño únicamente del esquema `ctl` (punto de control, lotes, publicaciones y métricas). `CONNECT` revocado a `PUBLIC`. |
| `hive` | PostgreSQL auxiliar (`olap-db`, base `hive_metastore`) | Metadatos del catálogo Hive Metastore. Sin acceso a otras bases de `olap-db`. |
| `airflow` | PostgreSQL auxiliar (`olap-db`, base `airflow`) | Metadatos propios de Airflow. Sin acceso a otras bases de `olap-db`. |
| `superset` | PostgreSQL de Superset (`superset-db`) | Metadatos de tableros, usuarios, roles, RLS y claves de caché. |
| `svc_etl` | Superset (rol `ETL_Cache`) | Listar datasets e invalidar claves de caché (`POST /api/v1/cachekey/invalidate`). |
| `admin` | Superset / Airflow / Keycloak | Reservada exclusivamente al evaluador. |
| `analista.sanjose`, `analista.cartago`, `analista.bogota`, `analista.ctrl_a`, `analista.ctrl_b`, `analista.ctrl_c` | Superset (`Clinica_Lector` + `Clinica_<codigo>`) | Cuentas locales de prueba restringidas a una única clínica sobre `indicadores-citas`. |

## 3. Aislamiento de red, volúmenes y puertos publicados

| Red Docker | Servicios conectados | Quién resuelve a quién |
|---|---|---|
| `default` | OLTP (`db`, `keycloak`, `redis`, servicios Node, `gateway`), `db-migrate`, Airflow y `olap-tests` | Superset **no** está en `default`: no puede resolver `db`, `keycloak` ni los servicios transaccionales. |
| `olap` | `olap-db`, `hive-metastore`, `spark-thrift`, `olap-init`, Airflow y `olap-tests` | Superset **no** está en `olap`: no puede resolver `olap-db` ni `hive-metastore`. |
| `bi` | `superset-db`, `superset-cache`, `superset-init`, `superset`, `spark-thrift`, Airflow y `olap-tests` | Superset solo alcanza `spark-thrift:10000`, `superset-db:5432` y `superset-cache:6379`. |

- **Volumen `olap-data` (`/data/medicitas`):** solo los jobs de Airflow (UID `50000`) lo montan en lectura/escritura. `hive-metastore` y `spark-thrift` lo montan en **solo lectura** (`:ro`). Superset no monta el volumen.
- **Puertos publicados en la máquina anfitriona (solo `127.0.0.1`):**
  - `127.0.0.1:8088` → Apache Superset
  - `127.0.0.1:8081` → Apache Airflow
  - `127.0.0.1:8080` → Keycloak (Etapa 1)
  - `127.0.0.1:3000` → Gateway API MediCitas (Etapa 1)
  - `hive-metastore` (9083), `spark-thrift` (10000), `olap-db`, `superset-db` y `superset-cache` **no** publican puertos hacia el anfitrión.

### Por qué Spark Thrift Server no usa autenticación de usuario

`spark-thrift` corre con `hive.server2.authentication=NONE` y `hive.server2.enable.doAs=false` porque:
1. No publica ningún puerto externo; solo es alcanzable dentro de las redes internas `olap` y `bi` por servicios de confianza (Airflow, Superset y pruebas).
2. Los usuarios finales nunca se conectan a Thrift ni al metastore ni al volumen Parquet; únicamente interactúan con Superset, que impone autenticación, RBAC y RLS antes de emitir cada consulta SQL.
3. El volumen está montado `:ro` en `spark-thrift`, de modo que una sesión SQL no puede alterar archivos Parquet.

### Consolas administrativas

Las consolas locales de Airflow (`127.0.0.1:8081`), Keycloak (`127.0.0.1:8080`) y la cuenta `admin` de Superset (`127.0.0.1:8088`) son herramientas del evaluador y de operación, no canales de acceso para usuarios finales de clínica.

## 4. Datos sintéticos y ausencia de PII

- Todos los datos del seed (`db/sql/04-seed.sql`), del conjunto de control (`olap/datos/control/`) y del generador de rendimiento son **100 % sintéticos**.
- El contrato de extracción (`db/sql/06-etapa2-olap.sql`) excluye explícitamente toda columna personal o clínica: no se extraen `patient_id`, nombres o contactos de pacientes, `appointment_description`, `cancel_reason`, `cancelled_by`, `license_number` ni ninguna tabla del esquema `clinical.*`.
- Los lotes crudos, el warehouse Parquet y los logs del ETL solo registran identificadores técnicos, marcas de tiempo y conteos agregados.

## 5. Estrategia de caché, invalidación y compuerta cerrada

- **Aislamiento de caché:** Superset usa su propia instancia Redis (`superset-cache`, con contraseña obligatoria) separada del Redis de disponibilidad de la Etapa 1. Las claves de caché de `chart/data` incorporan las reglas RLS activas del usuario, por lo que una respuesta cacheada para la clínica A nunca se sirve a la clínica B (**CA7**).
- **Expiración e invalidación:** `CACHE_DEFAULT_TIMEOUT` es de 86 400 s (24 h) únicamente como techo de seguridad. Con `STORE_CACHE_KEYS_IN_METADATA_DB = True`, Superset registra cada clave de caché en `superset-db`. Además, `DATA_CACHE_CONFIG` comparte la misma base Redis (`/0`) y el mismo prefijo (`superset_`) que `CACHE_CONFIG`, porque en Superset 6.1 `POST /api/v1/cachekey/invalidate` invoca `cache_manager.cache.delete_many()` mientras que `/api/v1/chart/data` escribe en `cache_manager.data_cache`; compartirlos garantiza que la invalidación borre realmente las claves de datos en Redis.
- **Ciclo de publicación (`olap/medicitas_olap/publicacion.py` y `superset_cache.py`):**
  1. Al iniciar la publicación (`cerrar_compuerta`), las vistas `bi.*` pasan a definición bloqueada (`raise_error`) y se invoca `superset_cache.invalidar()` con `svc_etl`. Así ninguna consulta recibe datos obsoletos desde caché mientras se reemplazan particiones.
  2. Si un usuario consulta Superset con la compuerta cerrada, Spark SQL devuelve error y Superset **no** cachea respuestas de error (**E2-8**, **E2-9**).
  3. Al completar la verificación y reabrir las vistas (`verificar_y_abrir`), se invoca de nuevo `superset_cache.invalidar()` para garantizar que el tablero refleje de inmediato el nuevo lote y la nueva marca de `v_ultima_carga` sin requerir `force` (**CA6**).
