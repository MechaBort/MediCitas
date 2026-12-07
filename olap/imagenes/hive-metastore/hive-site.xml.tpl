<?xml version="1.0"?>
<!-- Plantilla: entrypoint.sh reemplaza __HIVE_METASTORE_DB_PASSWORD__ al arrancar, para que la
     contraseña venga del entorno y no quede en el repositorio ni en los argumentos del proceso. -->
<configuration>
  <property>
    <name>javax.jdo.option.ConnectionDriverName</name>
    <value>org.postgresql.Driver</value>
  </property>
  <property>
    <name>javax.jdo.option.ConnectionURL</name>
    <value>jdbc:postgresql://olap-db:5432/hive_metastore</value>
  </property>
  <property>
    <name>javax.jdo.option.ConnectionUserName</name>
    <value>hive</value>
  </property>
  <property>
    <name>javax.jdo.option.ConnectionPassword</name>
    <value>__HIVE_METASTORE_DB_PASSWORD__</value>
  </property>
  <!-- El catálogo guarda ubicaciones file: dentro del volumen compartido /data/medicitas. -->
  <property>
    <name>hive.metastore.warehouse.dir</name>
    <value>file:///data/medicitas/warehouse</value>
  </property>
  <!-- El esquema lo crea schematool una sola vez; nunca se crea ni se altera solo. -->
  <property>
    <name>hive.metastore.schema.verification</name>
    <value>true</value>
  </property>
  <property>
    <name>datanucleus.schema.autoCreateAll</name>
    <value>false</value>
  </property>
  <property>
    <name>hive.metastore.event.db.notification.api.auth</name>
    <value>false</value>
  </property>
</configuration>
