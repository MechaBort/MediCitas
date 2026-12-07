"""Claves sustitutas deterministas.

sk(clave de negocio) = xxhash64(concat_ws('|', columnas)), de tipo BIGINT. La misma clave produce la misma SK en
cualquier corrida, orden o máquina: no hace falta un mapa de claves, y reconstruir el warehouse desde todos los lotes
crudos da las mismas SK. El costo es la posibilidad (remota con 64 bits) de una colisión, que validar_unicidad_sk
detecta antes de publicar.

Ojo con los TIMESTAMP en la clave (vigente_desde en el SCD2): se convierten a texto con la zona de la sesión, que es
UTC en Thrift, en los jobs y en las pruebas (olap/conf/spark).
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import reduce

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

# Marcador para un nulo dentro de la clave: concat_ws omite los nulos, y sin el marcador (1, nulo) y (nulo, 1)
# darían el mismo texto "1".
NULO = "∅"


class ColisionSK(Exception):
    """Dos claves de negocio distintas produjeron la misma clave sustituta."""


def sk(*columnas: str | Column) -> Column:
    """Clave sustituta determinista (BIGINT) a partir de las columnas de la clave de negocio, en ese orden."""
    partes = [
        F.coalesce((F.col(c) if isinstance(c, str) else c).cast("string"), F.lit(NULO)) for c in columnas
    ]
    return F.xxhash64(F.concat_ws("|", *partes))


def validar_unicidad_sk(df: DataFrame, columna_sk: str, clave: Sequence[str]) -> None:
    """Lanza ColisionSK si alguna SK corresponde a más de una clave de negocio."""
    validar_unicidad([(columna_sk, df, columna_sk, clave)])


def validar_unicidad(tablas: Sequence[tuple[str, DataFrame, str, Sequence[str]]]) -> None:
    """La misma comprobación para varias tablas (nombre, df, columna_sk, clave), en una sola consulta de Spark.

    Trae al driver como mucho una fila (la primera colisión): es un metadato, no datos.
    """
    todas = reduce(DataFrame.union, [
        df.select(F.lit(nombre).alias("tabla"), F.col(columna_sk).alias("sk"),
                  F.to_json(F.struct(*clave)).alias("clave"))
        for nombre, df, columna_sk, clave in tablas
    ])
    colision = (
        todas.groupBy("tabla", "sk")
        .agg(F.countDistinct("clave").alias("claves"))
        .where(F.col("claves") > 1)
        .limit(1)
        .collect()
    )
    if colision:
        nombre, sk, cuantas = colision[0]["tabla"], colision[0]["sk"], colision[0]["claves"]
        clave = next(clave for n, _, _, clave in tablas if n == nombre)
        raise ColisionSK(f"la SK {sk} de {nombre} corresponde a {cuantas} claves de negocio distintas ({', '.join(clave)})")
