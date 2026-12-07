# Arquitectura de la capa analítica (Etapa 2)

> Estado: todo construido, de la infraestructura (Etapa 1) a los tableros (Etapa 11) y la suite de aceptación
> (Etapa 13). Los diagramas están en draw.io: la fuente editable es
> [`diagramas/etapa2-arquitectura.drawio`](../../diagramas/etapa2-arquitectura.drawio) y las imágenes se regeneran con
> `diagramas/exportar.sh`. Las mismas dos vistas están también en Excalidraw:
> [`diagramas/etapa2-arquitectura.excalidraw`](../../diagramas/etapa2-arquitectura.excalidraw).

## Arquitectura lógica

Qué piezas hay y por dónde pasan los datos, desde la petición de un usuario hasta el tablero. No muestra tecnologías,
contenedores ni puertos. El color dice la capa. Las líneas continuas son el flujo de datos, numerado en el orden del
recorrido, y las punteadas son de control.

![Arquitectura lógica de la Etapa 2](../../diagramas/png/etapa2-arquitectura-logica.png)

| Pasos | Qué ocurre |
|---|---|
| 1 a 3 | El usuario llama al gateway, que envía la petición a un servicio, y el servicio guarda la cita en la base |
| 4 y 5 | La extracción lee los cambios de la base y escribe un lote en la zona cruda |
| 6 y 7 | Se valida el lote y, si está completo, pasa a la transformación |
| 8 y 9 | La publicación pasa el resultado al warehouse y registra sus particiones en el catálogo |
| 10 a 13 | El motor SQL lee el warehouse y ejecuta las vistas de análisis; los tableros muestran el resultado |

Con qué se implementa cada pieza de la capa analítica:

| Pieza lógica | Implementación |
|---|---|
| Orquestador | Airflow |
| Extracción, validación, transformación y publicación | Tareas del DAG: PySpark y Python |
| Zona cruda | JSON Lines comprimido, en el volumen `olap-data` |
| Warehouse | Tablas Parquet, en el volumen `olap-data` |
| Base de control | PostgreSQL (schema `ctl`) |
| Catálogo | Hive Metastore |
| Motor SQL y vistas de análisis | Spark Thrift Server y las vistas `bi.*` |
| Tableros y su caché | Superset y Redis |

El detalle de cada paso está en [`cambios-oltp.md`](cambios-oltp.md), [`extraccion.md`](extraccion.md),
[`transformacion.md`](transformacion.md), [`scd2.md`](scd2.md),
[`publicacion-recuperacion.md`](publicacion-recuperacion.md), [`dag.md`](dag.md), [`indicadores.md`](indicadores.md) y
[`seguridad.md`](seguridad.md).

## Arquitectura física (Docker Compose)

Contenedores con su imagen, redes, puertos, volúmenes y límites de memoria. Cada franja es una red de Docker; los
contenedores que la cruzan están en varias redes.

![Arquitectura física de la Etapa 2 en Docker Compose](../../diagramas/png/etapa2-arquitectura-fisica-docker-compose.png)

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
