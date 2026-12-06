# Superset con el driver para consultar Spark SQL por el protocolo HiveServer2 (PyHive) y el de
# PostgreSQL para su propia base de metadatos. La imagen base no trae drivers de bases de datos.
FROM apache/superset:6.1.0

USER root
RUN uv pip install --python /app/.venv/bin/python --no-cache \
        "pyhive[hive_pure_sasl]==0.7.0" \
        "psycopg2-binary==2.9.10" \
        "redis==5.2.1"

COPY olap/imagenes/superset/superset_config.py /app/pythonpath/superset_config.py
COPY --chmod=755 olap/imagenes/superset/init.sh /app/medicitas/init.sh
COPY olap/superset /app/medicitas/superset

USER superset
