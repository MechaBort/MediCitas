# `olap/` — Capa analítica de la Etapa 2

Todo lo de la plataforma analítica (Airflow, PySpark, Hive Metastore, Spark Thrift Server y Superset) vive en esta
carpeta. Así queda separado del núcleo transaccional de la Etapa 1 (`services/`, `db/`, `gateway/`).

`docker-compose.yml` incorpora estos servicios con `include` de `olap/compose.olap.yaml`. El arranque sigue siendo
un único `docker compose up --build -d`.

## Organización

| Carpeta / archivo | Responsabilidad | Etapa del plan |
|---|---|---|
| `compose.olap.yaml` | Servicios analíticos, redes `olap`/`bi` y volúmenes | 1 |
| `olap-db/` | Inicialización del PostgreSQL auxiliar (metastore, Airflow y control) | 1 |
| `imagenes/` | Dockerfiles y configuración de Hive Metastore, Spark Thrift, Airflow y Superset | 1 |
| `pyproject.toml`, `medicitas_olap/` | Paquete Python con los jobs (extracción, transformación, publicación) y sus utilidades | 3–10 |
| `medicitas_olap/migraciones/` | Esquema de la base de control: puntos de control, lotes, publicaciones y métricas. Viaja dentro del paquete; `olap-init` lo aplica en cada arranque | 3 |
| `sql/ddl/` | DDL del catálogo Hive: bases `wh`, `wh_perf` y `bi`; dimensiones, hechos y metadatos | 5 |
| `sql/bi/` | Vistas de consumo `bi.*`, las únicas que leen Superset y los indicadores | 8 |
| `sql/indicadores/` | Las cuatro consultas Spark SQL de los indicadores | 10 |
| `dags/` | DAG `medicitas_etl` de Airflow | 9 |
| `superset/` | Exportación del tablero, mapa de clínicas y script de roles y RLS | 11 |
| `datos/control/` | Conjunto de control pequeño y resultados esperados calculados a mano | 10 |
| `generador/` | Generador con semilla del conjunto de rendimiento | 12 |
| `bench/` | Experimento de optimización medida | 12 |
| `tests/` | Pruebas pytest etiquetadas con códigos E2/CA y generador de la matriz de trazabilidad | 3 en adelante |

El plan completo, con decisiones, interfaces y pruebas por etapa, está en [`PLAN-ETAPA2.md`](../PLAN-ETAPA2.md). La
documentación de diseño está en [`docs/etapa2/`](../docs/etapa2/README.md).
