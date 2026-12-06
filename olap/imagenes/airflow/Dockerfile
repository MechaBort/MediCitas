# Imagen de Airflow + PySpark: orquesta el ETL y ejecuta los jobs Spark en modo local.
# La usan airflow-init, airflow-apiserver, airflow-scheduler, airflow-dag-processor, olap-init y
# volume-init. El contexto de construcción es la raíz del repositorio.

# Java 17, igual que el Spark Thrift Server. La imagen de Airflow (Debian 13) solo ofrece Java 21 o 25
# en apt, y Spark 3.5 soporta oficialmente Java 8, 11 y 17.
FROM eclipse-temurin:17-jre AS java17

FROM apache/airflow:3.4.0-python3.11 AS airflow

USER root
COPY --from=java17 /opt/java/openjdk /opt/java/openjdk
ENV JAVA_HOME=/opt/java/openjdk \
    PATH=/opt/java/openjdk/bin:${PATH} \
    SPARK_CONF_DIR=/opt/medicitas/spark-conf

# Las carpetas se crean primero con permisos 755: "ADD --chmod=644" aplica ese modo también a las carpetas
# padre que crea (sin bit de ejecución, nadie podría entrar en ellas).
RUN install -d -m 755 /opt/medicitas /opt/medicitas/jars /opt/medicitas/spark-conf \
    && install -d -m 755 -o airflow -g root /opt/medicitas/olap

# Driver JDBC para la extracción desde PostgreSQL y la misma configuración de Spark que el Thrift Server.
ADD --chmod=644 https://repo1.maven.org/maven2/org/postgresql/postgresql/42.7.8/postgresql-42.7.8.jar /opt/medicitas/jars/postgresql.jar
COPY --chmod=644 olap/conf/spark/ /opt/medicitas/spark-conf/
RUN printf '\n# Solo en los jobs: driver JDBC para leer del OLTP.\nspark.jars /opt/medicitas/jars/postgresql.jar\n' \
        >> /opt/medicitas/spark-conf/spark-defaults.conf

USER airflow
# apache-airflow se fija en la misma versión para que pip no la actualice al resolver dependencias.
# pyspark coincide EXACTAMENTE con la versión de Spark del Thrift Server (olap/imagenes/spark/Dockerfile).
RUN pip install --no-cache-dir \
        "apache-airflow==3.4.0" \
        "pyspark==3.5.7" \
        "pyhive[hive_pure_sasl]==0.7.0" \
        "pyyaml"

# Paquete del proyecto (jobs y utilidades) y DAGs.
COPY --chown=airflow:root olap/pyproject.toml /opt/medicitas/olap/pyproject.toml
COPY --chown=airflow:root olap/medicitas_olap /opt/medicitas/olap/medicitas_olap
RUN pip install --no-cache-dir --no-deps "medicitas-olap @ file:///opt/medicitas/olap"
COPY --chown=airflow:root olap/generador /opt/medicitas/olap/generador
COPY --chown=airflow:root olap/bench /opt/medicitas/olap/bench
COPY --chown=airflow:root olap/dags/ /opt/airflow/dags/

# Imagen de pruebas (servicio olap-tests, perfil "test"): la misma pila más pytest y las pruebas del proyecto.
FROM airflow AS pruebas
RUN pip install --no-cache-dir "pytest==8.*"
COPY --chown=airflow:root olap/tests /opt/medicitas/olap/tests
# El conjunto de control (Etapa 10): las pruebas leen esperados.yaml y vuelven a inyectar un lote.
COPY --chown=airflow:root olap/datos /opt/medicitas/olap/datos
COPY --chown=airflow:root olap/pytest.ini /opt/medicitas/olap/pytest.ini
WORKDIR /opt/medicitas/olap
