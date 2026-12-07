"""Normalización de las citas válidas al hecho fact_cita (grano: una cita dentro de una clínica).

Todo en UTC salvo lo que dice "local": la fecha y el mes locales salen de la zona horaria de la clínica con
from_utc_timestamp (una cita a las 23:30 del último día del mes en Bogotá ya es el mes siguiente en UTC, pero cuenta
en el mes local). El mes local es la partición (mes_atencion).
"""

from __future__ import annotations

from itertools import chain

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from medicitas_olap import catalogo
from medicitas_olap.transformacion import claves
from medicitas_olap.transformacion.dimensiones import DIMENSIONES, ESTADOS, clave_fecha
from medicitas_olap.transformacion.validacion import REGISTRO, TIPOS_CITA

# Campos que definen el contenido de una versión. change_seq no entra: numera el cambio, no lo describe.
CONTENIDO = tuple(campo for campo in TIPOS_CITA if campo != "change_seq")


def hash_contenido():
    """SHA-256 de los campos ya convertidos a su tipo: el formato del texto crudo (Z o +00:00) no cambia el hash."""
    return F.sha2(F.concat_ws("|", *[F.coalesce(F.col(c).cast("string"), F.lit(claves.NULO)) for c in CONTENIDO]), 256)


def normalizar(validas: DataFrame, dim_clinica: DataFrame) -> DataFrame:
    """Las columnas de fact_cita, en el orden y con los tipos del DDL, más REGISTRO (el registro crudo, auxiliar).

    dim_clinica debe tener todas las clínicas que las citas referencian (las desconocidas, como miembro inferido).
    profesional_sk sale vacía: se asigna con asignar_profesional_sk, después de fusionar, sobre las particiones
    completas (también las filas ya publicadas que una versión nueva obliga a reasociar).
    """
    zonas = F.broadcast(dim_clinica.select("clinica_id", "zona_horaria"))
    citas = validas.join(zonas, "clinica_id", "left")
    zona = F.coalesce(F.col("zona_horaria"), F.lit("UTC"))
    inicio_local = F.from_utc_timestamp("atencion_inicio", zona)
    creada_local = F.from_utc_timestamp("creada_en", zona)
    estado_sk = F.create_map(*chain.from_iterable((F.lit(nombre), F.lit(sk)) for sk, nombre, _ in ESTADOS))

    hecho = citas.select(
        "clinica_id",
        "cita_id",
        "profesional_id",
        "servicio_id",
        DIMENSIONES["clinica"].expresion_sk().alias("clinica_sk"),
        DIMENSIONES["servicio"].expresion_sk().alias("servicio_sk"),
        # La versión del profesional depende de la dimensión ya fusionada: la asigna asignar_profesional_sk.
        F.lit(None).alias("profesional_sk"),
        clave_fecha(F.to_date(inicio_local)).alias("fecha_atencion_sk"),
        clave_fecha(F.to_date(creada_local)).alias("fecha_creacion_sk"),
        estado_sk[F.col("estado")].alias("estado_sk"),
        "estado",
        *[(F.col("estado") == nombre).cast("tinyint").alias(f"es_{nombre}") for _, nombre, _ in ESTADOS],
        F.col("atencion_inicio").alias("atencion_inicio_utc"),
        F.col("atencion_fin").alias("atencion_fin_utc"),
        inicio_local.alias("atencion_inicio_local"),
        F.to_date(inicio_local).alias("fecha_atencion"),
        F.col("creada_en").alias("creada_en_utc"),
        F.to_date(creada_local).alias("fecha_creacion"),
        F.col("cancelada_en").alias("cancelada_en_utc"),
        "cita_origen_id",
        F.col("cita_origen_id").isNotNull().cast("tinyint").alias("es_originada_por_reprogramacion"),
        ((F.unix_micros("atencion_inicio") - F.unix_micros("creada_en")) / 3.6e9).alias("anticipacion_horas"),
        F.col("version").alias("version_aplicada"),
        hash_contenido().alias("hash_contenido"),
        F.col("lote").alias("lote_aplicado"),
        F.date_format(inicio_local, "yyyy-MM").alias("mes_atencion"),
        REGISTRO,
    )
    return hecho.select(*[F.col(n).cast(t).alias(n) for n, t in catalogo.columnas("fact_cita")], REGISTRO)


def asignar_profesional_sk(hechos: DataFrame, dim_profesional: DataFrame) -> DataFrame:
    """profesional_sk de la versión vigente cuando se CREÓ la cita: vigente_desde ≤ creada_en_utc < vigente_hasta.

    El instante de negocio es la creación, no la atención ni la última actualización. Así cancelar o mover una cita
    no cambia a qué versión del profesional pertenece (la reservaron con las especialidades de ese momento).
    Las vigencias de un profesional no se solapan y cubren de 1900 a 9999, así que cada cita encuentra exactamente
    una versión; validar_asociacion lo comprueba. dim_profesional es chica: se envía entera a cada tarea (broadcast).
    """
    versiones = F.broadcast(dim_profesional.select(
        F.col("profesional_id").alias("_profesional"),
        F.col("profesional_sk").alias("_version_sk"),
        F.col("vigente_desde").alias("_desde"),
        F.col("vigente_hasta").alias("_hasta"),
    ))
    vigente = (
        (F.col("profesional_id") == F.col("_profesional"))
        & (F.col("_desde") <= F.col("creada_en_utc"))
        & (F.col("creada_en_utc") < F.col("_hasta"))
    )
    unidas = hechos.join(versiones, vigente, "left")
    columnas = [F.col("_version_sk").alias(c) if c == "profesional_sk" else F.col(c) for c in hechos.columns]
    return unidas.select(*columnas)
