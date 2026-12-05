# `olap/` — Capa analítica de la Etapa 2

Todo lo de la plataforma analítica (Airflow, PySpark, Hive Metastore, Spark Thrift Server y Superset) vive en esta
carpeta. Así queda separado del núcleo transaccional de la Etapa 1 (`services/`, `db/`, `gateway/`).

`docker-compose.yml` incorpora estos servicios con `include` de `olap/compose.olap.yaml`. El arranque sigue siendo
un único `docker compose up --build -d`.

## Organización

Las filas marcadas *(pendiente)* todavía no existen; se crean en la etapa indicada.

| Carpeta / archivo | Responsabilidad | Etapa del plan |
|---|---|---|
| `compose.olap.yaml` | Servicios analíticos, redes `olap`/`bi` y volúmenes | 1 |
| `olap-db/` | Inicialización del PostgreSQL auxiliar (metastore, Airflow y control) | 1 |
| `imagenes/` | Dockerfiles de Hive Metastore, Spark Thrift, Airflow (targets `airflow` y `pruebas`) y Superset | 1 |
| `conf/spark/` | `spark-defaults.conf` y `hive-site.xml` comunes al Thrift Server y a los jobs (catálogo, UTC, sin caché de relaciones) | 1 |
| `pyproject.toml`, `medicitas_olap/` | Paquete Python: `config`, `sesion`, `thrift`, `catalogo`, `ctl`, `bloqueo`, `fallas`, `metricas`, `esquemas`, `manifiesto`, `extraccion`, `inyeccion` y `humo` (1–4); `transformacion/` (6–7); `publicacion`, `recuperacion` y `superset_cache` (8); `indicadores`, `rastreo` y `reinicio` (10). CLI: `python -m medicitas_olap <comando>` | 1–10 |
| `medicitas_olap/migraciones/` | Esquema de la base de control: puntos de control, lotes, publicaciones y métricas. Viaja dentro del paquete; `olap-init` lo aplica en cada arranque | 3 |
| `medicitas_olap/sql/ddl/` | DDL del catálogo Hive: dimensiones, hechos y metadatos (viaja dentro del paquete) | 5 |
| `medicitas_olap/sql/bi/` | Vistas de consumo `bi.*`, las únicas que leen Superset y los indicadores | 8 |
| `medicitas_olap/sql/indicadores/` | Las cuatro consultas Spark SQL de los indicadores | 10 |
| `dags/` | DAG `medicitas_etl` de Airflow | 9 |
| `superset/` | Exportación del tablero, mapa de clínicas y script de roles y RLS *(pendiente)* | 11 |
| `datos/control/` | Conjunto de control pequeño y resultados esperados calculados a mano | 10 |
| `generador/` | Generador con semilla del conjunto de rendimiento *(pendiente)* | 12 |
| `bench/` | Experimento de optimización medida *(pendiente)* | 12 |
| `tests/`, `pytest.ini` | Pruebas pytest (`unit/` sin servicios, `integracion/` contra la pila) etiquetadas con `@pytest.mark.req`, `airflow.py` (cliente de la API de Airflow) y `herramientas/matriz.py`. Se corren con `scripts/etapa2/pruebas.sh` | 2 en adelante |

El estado real y las convenciones del equipo están en [`docs/etapa2/ESTADO.md`](../docs/etapa2/ESTADO.md). El plan completo, con decisiones, interfaces y pruebas por etapa, está en [`PLAN-ETAPA2.md`](../PLAN-ETAPA2.md). La
documentación de diseño está en [`docs/etapa2/`](../docs/etapa2/README.md).
