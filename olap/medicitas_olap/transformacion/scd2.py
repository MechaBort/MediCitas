"""SCD tipo 2 de dim_profesional (Etapa 7, §5 y R7).

Idea: cuando cambian los atributos que importan para la historia de un profesional (sus especialidades, su nombre o si
está activo), no se sobrescribe la fila: se cierra la versión vigente y se abre una nueva. Así una cita creada antes del
cambio sigue apuntando a la versión de ese momento.

Reglas (PLAN-ETAPA2.md, Etapa 7):
  - Atributos tipo 2: nombre_mostrado, especialidades y activo. Su hash (atributos_hash) decide: SOLO se crea una
    versión nueva si cambia. Un cambio ajeno (por ejemplo, otro campo de users) mueve cambio_en pero no el hash.
  - Vigencias [desde, hasta) en UTC. La primera versión empieza en 1900-01-01 y la abierta termina en 9999-12-31.
  - Una versión nueva empieza en greatest(cambio_en, desde de la anterior + 1 µs): nunca antes ni en el mismo instante
    que la anterior, así no hay versiones vacías ni solapes aunque cambio_en se repita.
  - sk = claves.sk(profesional_id, vigente_desde): la misma versión tiene la misma SK en cualquier corrida.

Cada lote trae una instantánea completa de profesionales. fusionar() mira las instantáneas de la corrida en orden de
lote, así aplicar los lotes de uno en uno o todos juntos deja las mismas versiones.
"""

from __future__ import annotations

from dataclasses import dataclass

from pyspark.sql import Column, DataFrame, Window
from pyspark.sql import functions as F

from medicitas_olap.transformacion import claves
from medicitas_olap.transformacion.dimensiones import DIMENSIONES, FIN_SCD2, INICIO_SCD2, alinear

DIM = DIMENSIONES["profesional"]
ATRIBUTOS_TIPO2 = ("nombre_mostrado", "especialidades", "activo")


class VigenciaInvalida(Exception):
    """Las versiones de un profesional se solapan, dejan huecos o no tienen exactamente una versión actual."""


@dataclass(frozen=True)
class ResultadoSCD2:
    dim: DataFrame               # dim_profesional completa, con las columnas del DDL
    nuevas_versiones: DataFrame  # (profesional_id, vigente_desde) de cada versión creada después de 1900


def atributos_hash() -> Column:
    """Hash de los atributos tipo 2. Compararlo es más barato y claro que comparar columna por columna."""
    return claves.sk(*ATRIBUTOS_TIPO2)


def _instante(texto: str) -> Column:
    return F.lit(texto).cast("timestamp")


def instantaneas(validas: DataFrame) -> DataFrame:
    """Una fila por profesional y lote, con su atributos_hash.

    Si un lote trae al mismo profesional dos veces (solo posible en un lote inyectado), queda la del cambio_en mayor y,
    a igualdad, la de hash mayor: un criterio fijo, para que el resultado no dependa del orden de lectura.
    """
    orden = Window.partitionBy("profesional_id", "lote").orderBy(F.col("cambio_en").desc(), atributos_hash().desc())
    return (
        validas.withColumn("_orden", F.row_number().over(orden))
        .where("_orden = 1")
        .drop("_orden")
        .withColumn("atributos_hash", atributos_hash())
    )


def fusionar(previa: DataFrame, instantaneas: DataFrame) -> ResultadoSCD2:
    """Aplica las instantáneas de la corrida sobre la dimensión publicada.

    previa: dim_profesional publicada (puede estar vacía). instantaneas: la salida de instantaneas().

    Pasos, todos en Spark (sin bucles por fila):
      1. Un miembro inferido de un profesional que por fin llegó se descarta: lo reemplaza la versión inicial real,
         que tiene la misma SK porque también empieza en 1900.
      2. Por profesional se arma una secuencia: su versión actual publicada (orden 0) y después cada instantánea, en
         orden de lote. Una fila de la secuencia abre versión si su hash es distinto del de la fila anterior.
      3. Se calculan las vigencias: el inicio de cada versión (ver _inicios) y el fin, que es el inicio de la siguiente.
    Las versiones ya cerradas no se tocan.
    """
    llegan = instantaneas.select("profesional_id").distinct().withColumn("_llega", F.lit(True))
    base = previa.join(llegan, "profesional_id", "left")
    base = base.where(~(F.coalesce(F.col("_llega"), F.lit(False)) & F.col("es_inferido"))).drop("_llega")
    cerradas = base.where(~F.col("es_actual"))

    # 2. Secuencia: la versión actual publicada y las instantáneas de la corrida.
    semilla = base.where(F.col("es_actual")).select(
        "*", F.lit(0).cast("bigint").alias("_orden"), F.col("vigente_desde").alias("_instante"),
    )
    llegadas = instantaneas.select(
        "*", F.col("lote").cast("bigint").alias("_orden"), F.col("cambio_en").alias("_instante"),
    ).drop("lote", "cambio_en")
    secuencia = semilla.unionByName(llegadas, allowMissingColumns=True)
    por_orden = Window.partitionBy("profesional_id").orderBy("_orden")
    anterior = F.lag("atributos_hash").over(por_orden)
    versiones = (
        secuencia.withColumn("_abre", anterior.isNull() | (anterior != F.col("atributos_hash")))
        .where("_abre")
        # La primera versión de un profesional nuevo (sin versión publicada) empieza en 1900: antes de su primera
        # extracción no hay historia que distinguir.
        .withColumn("_instante", F.when((F.col("_orden") > 0) & (F.row_number().over(por_orden) == 1),
                                        _instante(INICIO_SCD2)).otherwise(F.col("_instante")))
    )

    # 3. Vigencias: el fin de cada versión es el inicio de la siguiente; la última queda abierta y es la actual.
    con_inicio = _inicios(versiones, por_orden)
    siguiente = F.lead("vigente_desde").over(por_orden)
    abiertas = con_inicio.select(
        DIM.expresion_sk().alias(DIM.sk),
        "profesional_id", "clinica_id", *ATRIBUTOS_TIPO2, "atributos_hash", "vigente_desde", "_orden",
        F.coalesce(siguiente, _instante(FIN_SCD2)).alias("vigente_hasta"),
        siguiente.isNull().alias("es_actual"),
        F.coalesce(F.col("es_inferido"), F.lit(False)).alias("es_inferido"),
    )

    dim = alinear(cerradas, DIM.tabla).unionByName(alinear(abiertas, DIM.tabla))
    nuevas_versiones = abiertas.where((F.col("_orden") > 0) & (F.col("vigente_desde") > _instante(INICIO_SCD2)))
    return ResultadoSCD2(dim, nuevas_versiones.select("profesional_id", "vigente_desde"))


def _inicios(versiones: DataFrame, por_orden: Window) -> DataFrame:
    """vigente_desde de cada versión: desde_n = greatest(instante_n, desde_(n-1) + 1 µs).

    Esa regla es recursiva (cada inicio depende del anterior) y Spark no recorre filas una por una. Se usa su forma
    cerrada, en microsegundos: desde_n = max(instante_k - k, para k = 0..n) + n. Es un máximo acumulado sobre una
    ventana, que Spark calcula en una pasada. La versión publicada (orden 0) conserva su inicio, porque es el primer
    término y nada la empuja.
    """
    n = F.row_number().over(por_orden) - 1
    acumulado = por_orden.rowsBetween(Window.unboundedPreceding, Window.currentRow)
    return (
        versiones.withColumn("_n", n)
        .withColumn("_ajustado", F.unix_micros("_instante") - F.col("_n"))
        .withColumn("vigente_desde", F.timestamp_micros(F.max("_ajustado").over(acumulado) + F.col("_n")))
        .drop("_n", "_ajustado")
    )


def validar_asociacion(hechos: DataFrame) -> None:
    """Lanza VigenciaInvalida si alguna cita quedó sin versión del profesional (ninguna vigencia cubre su creación)."""
    sin_version = hechos.where(F.col("profesional_sk").isNull()).select("clinica_id", "cita_id").limit(1).collect()
    if sin_version:
        cita = sin_version[0]
        raise VigenciaInvalida(
            f"la cita {cita['clinica_id']}/{cita['cita_id']} no cae en ninguna versión del profesional"
        )


def validar_vigencias(dim: DataFrame) -> None:
    """Lanza VigenciaInvalida si algún profesional tiene vigencias rotas. Trae al driver como mucho una fila.

    Comprueba, por profesional y en orden de vigente_desde:
      - cada versión dura algo (desde < hasta);
      - la primera empieza en 1900 y cada una empieza donde termina la anterior: sin solapes ni huecos;
      - es_actual coincide con la versión abierta (hasta = 9999) y hay exactamente una.
    """
    orden = Window.partitionBy("profesional_id").orderBy("vigente_desde")
    hasta_anterior = F.lag("vigente_hasta").over(orden)
    abierta = F.col("vigente_hasta") == _instante(FIN_SCD2)
    revisadas = dim.select(
        "profesional_id",
        F.when(F.col("vigente_desde") >= F.col("vigente_hasta"), F.lit("versión sin duración"))
        .when(hasta_anterior.isNull() & (F.col("vigente_desde") != _instante(INICIO_SCD2)),
              F.lit("la primera versión no empieza en 1900-01-01"))
        .when(hasta_anterior.isNotNull() & (hasta_anterior != F.col("vigente_desde")),
              F.lit("solape o hueco con la versión anterior"))
        .when(F.col("es_actual") != abierta, F.lit("es_actual no coincide con la versión abierta"))
        .alias("problema"),
        F.sum(F.col("es_actual").cast("int")).over(Window.partitionBy("profesional_id")).alias("actuales"),
    )
    error = (
        revisadas.where(F.col("problema").isNotNull() | (F.col("actuales") != 1))
        .select("profesional_id", F.coalesce("problema", F.concat(F.lit("versiones actuales: "),
                                                                   F.col("actuales").cast("string"))).alias("problema"))
        .limit(1)
        .collect()
    )
    if error:
        raise VigenciaInvalida(f"profesional {error[0]['profesional_id']}: {error[0]['problema']}")
