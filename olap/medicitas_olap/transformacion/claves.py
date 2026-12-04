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
    """Lanza ColisionSK si alguna SK corresponde a más de una clave de negocio.

    Trae al driver como mucho una fila (la primera colisión): es un metadato, no datos.
    """
    colision = (
        df.groupBy(columna_sk)
        .agg(F.countDistinct(F.struct(*clave)).alias("claves"))
        .where(F.col("claves") > 1)
        .limit(1)
        .collect()
    )
    if colision:
        raise ColisionSK(
            f"la SK {colision[0][columna_sk]} de {columna_sk} corresponde a {colision[0]['claves']} claves de negocio "
            f"distintas ({', '.join(clave)})"
        )
