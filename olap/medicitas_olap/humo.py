"""Prueba de humo de la pila analítica (Etapa 1), que se reutiliza en CA1.

Ejercita el mismo mecanismo de la publicación real, a escala mínima:
  1. Un job Spark escribe Parquet en un directorio de versión inmutable (.../mes=2025-01/v000001).
  2. La tabla se registra en el metastore y la partición se apunta a esa versión.
  3. Una sesión NUEVA del Thrift Server cuenta las filas, sin vistas temporales.
  4. Se escribe v000002 y se cambia la ubicación de la partición (SET LOCATION): la consulta ve la nueva.
"""

from __future__ import annotations

from medicitas_olap import thrift
from medicitas_olap.config import ENTORNOS, uri

TABLA = "wh.humo"
DIR_TABLA = f"{ENTORNOS['principal'].dir_base}/humo"
PARTICION = "2025-01"


def dir_version(version: str) -> str:
    return f"{DIR_TABLA}/mes={PARTICION}/{version}"


def escribir(version: str, filas: int) -> None:
    """Job Spark: escribe `filas` filas en el directorio de la versión."""
    from medicitas_olap.sesion import crear_sesion

    spark = crear_sesion("medicitas-humo")
    try:
        (
            spark.range(filas)
            .selectExpr("CAST(id AS INT) AS id", "concat('fila-', id) AS valor")
            .coalesce(1)
            .write.mode("overwrite")
            .parquet(uri(dir_version(version)))
        )
    finally:
        spark.stop()
    print(f"humo: {filas} filas escritas en {dir_version(version)}")


def registrar(version: str) -> None:
    """Registra la tabla (si no existe) y apunta la partición a la versión indicada."""
    thrift.ejecutar(
        f"CREATE TABLE IF NOT EXISTS {TABLA} (id INT, valor STRING, mes STRING) "
        f"USING parquet PARTITIONED BY (mes) LOCATION '{uri(DIR_TABLA)}'"
    )
    ubicacion = uri(dir_version(version))
    thrift.ejecutar(f"ALTER TABLE {TABLA} ADD IF NOT EXISTS PARTITION (mes='{PARTICION}') LOCATION '{ubicacion}'")
    thrift.ejecutar(f"ALTER TABLE {TABLA} PARTITION (mes='{PARTICION}') SET LOCATION '{ubicacion}'")
    print(f"humo: partición mes={PARTICION} apunta a {ubicacion}")


def contar() -> int:
    filas = thrift.consultar(f"SELECT count(*) FROM {TABLA}")
    total = int(filas[0][0])
    print(total)
    return total


def limpiar() -> None:
    thrift.ejecutar(f"DROP TABLE IF EXISTS {TABLA}")
    import shutil

    shutil.rmtree(DIR_TABLA, ignore_errors=True)
    print("humo: tabla y archivos eliminados")
