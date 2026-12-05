"""Deduplicación, fusión por versión y reconstrucción por partición (E2-5, E2-8, CA3, CA5).

El warehouse es una función determinista de los lotes crudos. Cada cita tiene un orden total, (version,
hash_contenido), y siempre queda la fila con el máximo. Como el máximo no depende del orden en que se miran los
valores, aplicar los lotes A→B o B→A, o los dos juntos, deja el mismo hecho, y repetir un lote no cambia nada.

Destinos de cada registro entrante (los conteos de la corrida salen de aquí):
  - dentro de los lotes de la corrida: la copia exacta es un DUPLICADO; la misma versión con otro contenido es un
    CONFLICTO (el perdedor va a cuarentena como CONFLICTO_VERSION); una versión menor es OBSOLETA;
  - contra el hecho ya publicado: ver resolver().
"""

from __future__ import annotations

from dataclasses import dataclass

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from medicitas_olap.transformacion.dimensiones import alinear

CLAVE = ["clinica_id", "cita_id"]


def _version():
    return F.col("version_aplicada")


def _hash():
    return F.col("hash_contenido")


@dataclass(frozen=True)
class Deduplicacion:
    unicas: DataFrame       # una fila por cita: la de mayor (version, hash)
    duplicados: DataFrame   # copias exactas de la ganadora
    obsoletos: DataFrame    # versiones menores que la ganadora
    conflictos: DataFrame   # misma versión que la ganadora, otro contenido


@dataclass(frozen=True)
class Resolucion:
    ganadoras: DataFrame    # crean o reemplazan una fila del hecho
    sin_cambio: DataFrame   # misma versión y mismo contenido que la publicada
    obsoletas: DataFrame    # versión menor que la publicada
    conflictos: DataFrame   # misma versión que la publicada, hash menor: pierden
    desplazadas: DataFrame  # filas publicadas que pierden contra una entrante de la misma versión y hash mayor
    particiones: list[str]  # meses que hay que reconstruir: el destino de cada ganadora y su mes anterior


def deduplicar(entrantes: DataFrame) -> Deduplicacion:
    """Una fila por (clinica_id, cita_id). Entre copias exactas queda la del lote menor (la primera que llegó)."""
    orden = Window.partitionBy(*CLAVE).orderBy(_version().desc(), _hash().desc(), F.col("lote_aplicado").asc())
    marcadas = entrantes.select(
        "*",
        F.row_number().over(orden).alias("_orden"),
        F.first("version_aplicada").over(orden).alias("_version_ganadora"),
        F.first("hash_contenido").over(orden).alias("_hash_ganador"),
    )
    perdedora = F.col("_orden") > 1
    misma_version = _version() == F.col("_version_ganadora")
    mismo_hash = _hash() == F.col("_hash_ganador")

    def parte(condicion) -> DataFrame:
        return marcadas.where(condicion).select(*entrantes.columns)

    return Deduplicacion(
        unicas=parte(~perdedora),
        duplicados=parte(perdedora & misma_version & mismo_hash),
        obsoletos=parte(perdedora & ~misma_version),
        conflictos=parte(perdedora & misma_version & ~mismo_hash),
    )


def resolver(unicas: DataFrame, existentes: DataFrame) -> Resolucion:
    """Compara cada cita entrante con la publicada. Gana la de mayor (version, hash).

    | Entrante frente a la publicada  | Destino                                          |
    | no existe                       | ganadora                                         |
    | versión mayor                   | ganadora                                         |
    | misma versión, mismo hash       | sin cambio                                       |
    | misma versión, hash mayor       | ganadora; la publicada queda desplazada          |
    | misma versión, hash menor       | conflicto                                        |
    | versión menor                   | obsoleta                                         |

    Trae al driver solo la lista de meses afectados (metadatos).
    """
    publicadas = existentes.select(
        *CLAVE,
        F.col("version_aplicada").alias("_version_previa"),
        F.col("hash_contenido").alias("_hash_previo"),
        F.col("mes_atencion").alias("_mes_previo"),
    )
    comparadas = unicas.join(publicadas, CLAVE, "left")
    version_previa, hash_previo = F.col("_version_previa"), F.col("_hash_previo")
    misma_version = _version() == version_previa
    desplaza = misma_version & (_hash() > hash_previo)
    gana = version_previa.isNull() | (_version() > version_previa) | desplaza

    def parte(condicion) -> DataFrame:
        return comparadas.where(condicion).select(*unicas.columns)

    ganadoras = parte(gana)
    meses = (
        comparadas.where(gana).select(F.col("mes_atencion").alias("mes"))
        .union(comparadas.where(gana & F.col("_mes_previo").isNotNull()).select(F.col("_mes_previo").alias("mes")))
        .distinct()
        .collect()
    )
    desplazadas = existentes.join(
        comparadas.where(desplaza).select(*CLAVE, F.col("lote_aplicado").alias("_lote_que_desplaza")), CLAVE
    )
    return Resolucion(
        ganadoras=ganadoras,
        sin_cambio=parte(misma_version & (_hash() == hash_previo)),
        obsoletas=parte(_version() < version_previa),
        conflictos=parte(misma_version & (_hash() < hash_previo)),
        desplazadas=desplazadas,
        particiones=sorted(fila["mes"] for fila in meses),
    )


def particiones_reasociadas(existentes: DataFrame, nuevas_versiones: DataFrame) -> list[str]:
    """Meses publicados con citas que una versión nueva del profesional obliga a reasociar (SCD2, Etapa 7).

    Una cita publicada apunta a la versión vigente cuando se creó. Si llega una versión nueva que empieza en
    vigente_desde, toda cita de ese profesional creada desde entonces (creada_en_utc ≥ vigente_desde) pertenece ahora
    a la versión nueva, aunque la cita no haya cambiado. Su partición se marca afectada y se reconstruye entera, y al
    reconstruirla se recalcula la SK. Pasa cuando el cambio del profesional se observa en un lote posterior al de la
    cita (reasociación tardía). Trae al driver solo la lista de meses (metadatos).
    """
    afectadas = existentes.join(F.broadcast(nuevas_versiones), "profesional_id").where(
        F.col("creada_en_utc") >= F.col("vigente_desde")
    )
    return sorted(fila["mes_atencion"] for fila in afectadas.select("mes_atencion").distinct().collect())


def reconstruir_particiones(existentes: DataFrame, ganadoras: DataFrame, particiones: list[str]) -> DataFrame:
    """Contenido nuevo de cada partición afectada: (filas publicadas sin las citas ganadoras) ∪ ganadoras.

    Las citas que el lote no trae se conservan tal cual. Una cita que cambió de mes sale de la partición anterior
    (también afectada) y entra en la nueva.
    """
    conservadas = existentes.where(F.col("mes_atencion").isin(particiones)).join(
        ganadoras.select(*CLAVE), CLAVE, "left_anti"
    )
    return alinear(conservadas, "fact_cita").unionByName(alinear(ganadoras, "fact_cita"))


def reemplazar_particiones(fact: DataFrame, nuevas: DataFrame, particiones: list[str]) -> DataFrame:
    """El hecho completo después de publicar: las particiones afectadas se reemplazan enteras; las demás no cambian.

    Es lo que hace la publicación con los archivos (cambia la ubicación de cada partición afectada).
    """
    return alinear(fact.where(~F.col("mes_atencion").isin(particiones)), "fact_cita").unionByName(
        alinear(nuevas, "fact_cita")
    )
