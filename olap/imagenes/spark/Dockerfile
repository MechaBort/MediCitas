# Spark Thrift Server: expone el warehouse por el protocolo HiveServer2, pero el motor sigue siendo Spark SQL.
# Es el único punto por el que Superset consulta el warehouse.
#
# La versión de Spark debe coincidir EXACTAMENTE con la de pyspark en la imagen de Airflow
# (olap/imagenes/airflow/Dockerfile): comparten catálogo, formato y volumen.
FROM apache/spark:3.5.7-scala2.12-java17-python3-ubuntu

COPY olap/conf/spark/spark-defaults.conf olap/conf/spark/hive-site.xml /opt/spark/conf/

# En primer plano (no como demonio) para que Docker vea el proceso y sus logs.
ENV SPARK_NO_DAEMONIZE=true \
    SPARK_LOG_DIR=/tmp/spark-logs \
    SPARK_PID_DIR=/tmp

CMD ["/opt/spark/sbin/start-thriftserver.sh", "--master", "local[2]", "--driver-memory", "1g"]
