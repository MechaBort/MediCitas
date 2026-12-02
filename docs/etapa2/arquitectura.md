# Arquitectura de la capa analítica (Etapa 2)

> Estado: infraestructura (Etapa 1), contrato del OLTP (Etapa 2), base de control (Etapa 3) y extracción por lotes
> (Etapa 4) construidos. La transformación, el warehouse, la publicación, el DAG y los tableros se completan en las
> Etapas 5–11, y la versión editable final del diagrama se entrega en `diagramas/etapa2-arquitectura.excalidraw`
> (Etapa 14).

## Servicios y redes

```mermaid
flowchart LR
  subgraph default["red default (OLTP · Etapa 1)"]
    gw[gateway nginx] --> svc[admin · agenda · clinical]
    svc --> db[(PostgreSQL OLTP<br/>medicitas)]
    svc --> kc[Keycloak]
    svc --> rd[(Redis Etapa 1)]
    mig[db-migrate<br/>contrato olap + mc_olap_extract] --> db
  end

  subgraph olap["red olap"]
    odb[(olap-db<br/>hive_metastore · airflow · medicitas_ctl/ctl)]
    hms[Hive Metastore 3.1.3]
    sts[Spark Thrift Server 3.5.7]
    af[Airflow 3.4<br/>api-server · scheduler · dag-processor<br/>jobs PySpark local]
  end

  subgraph bi["red bi"]
    ss[Superset 6.1]
    sdb[(superset-db)]
    sc[(superset-cache)]
  end

  vol[/volumen olap-data<br/>/data/medicitas/]

  af -- "corte + lectura JDBC (mc_olap_extract, solo vistas olap.*)" --> db
  af -- "lotes crudos raw/ + Parquet" --> vol
  af -- "checkpoint, lotes, métricas" --> odb
  af -- "DDL y publicación (PyHive)" --> sts
  hms --> odb
  sts -- "catálogo" --> hms
  sts -. "lee (solo lectura)" .-> vol
  hms -. "solo lectura" .-> vol
  ss -- "hive://spark-thrift:10000/bi" --> sts
  ss --> sdb
  ss --> sc
```

## Decisiones de infraestructura

| Decisión | Por qué | Alternativa descartada |
|---|---|---|
| La capa analítica vive en `olap/compose.olap.yaml` y el compose raíz la incorpora con `include` | Un solo `docker compose up --build -d` (E2-11) y separación del núcleo de la Etapa 1. Si llega el entorno base del docente, se reemplaza este archivo sin tocar los jobs | Agregar los servicios al compose raíz: archivo de más de 500 líneas que mezcla dos etapas |
| Tres redes (`default`, `olap`, `bi`); solo Airflow cruza a `default` | Superset no puede alcanzar el OLTP ni el metastore: el aislamiento lo da la red, no solo los permisos (E2-10) | Una sola red: cualquier servicio comprometido llegaría a todas las bases |
| Un PostgreSQL auxiliar (`olap-db`) con una base y un usuario por consumidor, y otro aparte para Superset | Los metadatos del catálogo, de Airflow y del control del ETL no se mezclan con el OLTP. Superset, que es lo más expuesto, no comparte servidor con el catálogo | Reutilizar el PostgreSQL del OLTP: la analítica competiría con las reservas y Superset quedaría en la red del OLTP |
| Solo los jobs escriben en `olap-data`; el Thrift Server y el metastore lo montan solo lectura | Una sola identidad escribe el warehouse (UID 50000). Lo demás no puede alterar los datos aunque tenga un error | Que todos escriban: habría permisos cruzados entre UIDs distintos (50000, 185, 1000) |
| Misma ruta (`/data/medicitas`) en todos los contenedores y ubicaciones `file:` explícitas | Una ubicación del metastore significa el mismo archivo para el job que la escribió y para el Thrift Server que la lee | Rutas distintas por contenedor: el enunciado aclara que eso no es almacenamiento compartido |
| `spark.sql.filesourceTableRelationCacheSize=0` en Spark | La publicación cambia ubicaciones de particiones en el metastore. Una sesión larga del Thrift Server no debe seguir leyendo ubicaciones viejas | Dejar la caché y ejecutar `REFRESH TABLE` en cada sesión: Superset abre sesiones nuevas y no se puede garantizar |
| Arranque del metastore que consulta `schematool -info` antes de inicializar | El mismo contenedor sirve para la instalación limpia y para los reinicios (CA1) | La variable `IS_RESUME` de la imagen oficial: habría que cambiarla entre el primer arranque y los siguientes |

## Recorrido de los datos (estado actual)

```
OLTP agenda.appointments ──(trigger: version, change_seq)──► vistas olap.*  (sin PII)
        │  olap.registrar_corte(): bloqueo SHARE de ms → corte consistente
        ▼
Spark (en airflow-scheduler) lee (checkpoint, corte] por JDBC
        ▼
/data/medicitas/raw/_tmp/… ──rename──► raw/loteNNNNNN/ + _MANIFIESTO.json (filas + SHA-256)
        ▼
validar_lote_crudo: manifiesto OK → lote LISTO + checkpoint avanza (una transacción en ctl)
        ▼
[Etapas 5–8] transformación → staging → publicación en wh.* (Parquet + metastore) → vistas bi.* → Superset
```

El detalle de cada paso está en [`cambios-oltp.md`](cambios-oltp.md) y [`extraccion.md`](extraccion.md).
