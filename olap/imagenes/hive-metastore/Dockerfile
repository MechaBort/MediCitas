# Hive Metastore standalone (catálogo persistente de las tablas Parquet).
#
# Versión 3.1.3 a propósito: Spark 3.5 trae un cliente Hive 2.3.9 que usa llamadas Thrift que Hive 4
# retiró (get_table, get_table_objects_by_name). Con un metastore 4.x se listan las bases, pero
# fallan las consultas a las tablas.
FROM apache/hive:3.1.3

USER root

# El driver que trae la imagen (9.4.1208) no soporta SCRAM-SHA-256, el método de autenticación por
# defecto desde PostgreSQL 14: se reemplaza por uno actual.
RUN rm -f /opt/hive/lib/postgresql-9.4.1208.jre7.jar
ADD --chmod=644 https://repo1.maven.org/maven2/org/postgresql/postgresql/42.7.8/postgresql-42.7.8.jar /opt/hive/lib/postgresql-42.7.8.jar

# La carpeta se crea con 755 antes de copiar: "COPY --chmod" aplica el modo también a las carpetas que crea.
RUN install -d -m 755 /opt/medicitas
COPY --chmod=644 olap/imagenes/hive-metastore/hive-site.xml.tpl /opt/medicitas/hive-site.xml.tpl
COPY --chmod=755 olap/imagenes/hive-metastore/entrypoint.sh /opt/medicitas/entrypoint.sh
RUN chown hive:hive /opt/hive/conf

USER hive
ENTRYPOINT ["/opt/medicitas/entrypoint.sh"]
