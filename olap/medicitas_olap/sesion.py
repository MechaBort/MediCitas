"""Sesiones de Spark para los jobs (modo local, dentro del contenedor de Airflow).

El catálogo, las rutas y la zona horaria vienen de SPARK_CONF_DIR (olap/conf/spark), el mismo origen
que usa el Thrift Server.
"""

from __future__ import annotations

import os

from pyspark.sql import SparkSession


def crear_sesion(app: str) -> SparkSession:
    return (
        SparkSession.builder.appName(app)
        .master(os.environ.get("SPARK_MASTER", "local[4]"))
        .config("spark.driver.memory", os.environ.get("SPARK_DRIVER_MEMORY", "2g"))
        .enableHiveSupport()
        .getOrCreate()
    )
