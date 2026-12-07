# DAGs de Airflow

`medicitas_etl.py`: extracción, transformación, validación y publicación cada 2 horas (Etapa 9). Detalle en
[`docs/etapa2/dag.md`](../../docs/etapa2/dag.md). La imagen `olap/imagenes/airflow/Dockerfile` copia esta carpeta a
`/opt/airflow/dags`: después de editar el DAG hay que reconstruir la imagen.
