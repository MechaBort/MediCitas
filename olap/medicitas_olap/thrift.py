"""Acceso al Spark Thrift Server (protocolo HiveServer2) con PyHive.

Las sentencias de catálogo (bases, tablas, particiones, vistas) se ejecutan por aquí, en una sesión
del mismo servidor que consulta Superset, en lugar de arrancar una JVM de Spark para cada una.
"""

from __future__ import annotations

import contextlib
import os
from typing import Any

from pyhive import hive

HOST = os.environ.get("THRIFT_HOST", "spark-thrift")
PUERTO = int(os.environ.get("THRIFT_PUERTO", "10000"))
USUARIO = os.environ.get("THRIFT_USUARIO", "etl")


def conectar(base: str = "default") -> hive.Connection:
    """Abre una sesión NUEVA del Thrift Server: no hereda vistas temporales ni configuración de otra."""
    return hive.connect(host=HOST, port=PUERTO, username=USUARIO, database=base, auth="NONE")


def ejecutar(sql: str, base: str = "default") -> None:
    """Ejecuta una sentencia sin resultado (DDL, ALTER, vistas) en una sesión nueva.

    No intenta leer filas: Spark Thrift Server responde a los DDL con un esquema sin columnas y PyHive
    falla si se le piden filas.
    """
    with contextlib.closing(conectar(base)) as conexion, contextlib.closing(conexion.cursor()) as cursor:
        cursor.execute(sql)


def consultar(sql: str, base: str = "default") -> list[tuple[Any, ...]]:
    """Ejecuta una consulta en una sesión nueva y devuelve todas sus filas."""
    with contextlib.closing(conectar(base)) as conexion, contextlib.closing(conexion.cursor()) as cursor:
        cursor.execute(sql)
        return cursor.fetchall()
