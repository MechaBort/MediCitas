"""Transformación de una corrida: de los lotes crudos al staging de una publicación (E2-4, E2-5, E2-7, E2-8).

aplicar() es la transformación completa sin entrada ni salida: recibe DataFrames y devuelve DataFrames, así las
pruebas unitarias la recorren entera con Spark local. transformar() la rodea de lectura (crudo y warehouse
publicado), escritura (staging/p000017/) y registro en la base de control.

La carga inicial no es un caso aparte: es aplicar() con el hecho previo vacío.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from functools import reduce
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from medicitas_olap import catalogo
from medicitas_olap.bloqueo import exclusion_etl
from medicitas_olap.config import Entorno, nombre_publicacion, uri
from medicitas_olap.ctl import Control
from medicitas_olap.esquemas import COLUMNA_CORRUPTA, CRUDO, ENTIDADES
from medicitas_olap.fallas import punto_de_falla
from medicitas_olap.metricas import Conteos
from medicitas_olap.transformacion import dimensiones, fusion, hechos, scd2, validacion
from medicitas_olap.transformacion.dimensiones import DIMENSIONES, Dimension, alinear

# Entidad del crudo de cada dimensión que viene del OLTP.
ENTIDAD = {"clinica": "clinicas", "servicio": "servicios", "profesional": "profesionales"}
TABLAS_DIMENSION = ("dim_clinica", "dim_servicio", "dim_profesional", "dim_fecha", "dim_estado")
PUBLICADAS = ("fact_cita", "dim_clinica", "dim_servicio", "dim_profesional")
# Qué lotes toma cada entorno: los datos sintéticos de rendimiento nunca llegan al warehouse principal.
MODOS = {"principal": ("inicial", "incremental", "inyeccion"), "perf": ("perf",)}


def esquema(tabla: str) -> str:
    """El esquema de una tabla del warehouse en formato DDL de Spark, leído de sql/ddl/."""
    return ", ".join(f"`{nombre}` {tipo}" for nombre, tipo in catalogo.columnas(tabla))


@dataclass(frozen=True)
class Estado:
    """Lo publicado: el hecho completo y las dimensiones que vienen del OLTP (fecha y estado se recalculan)."""

    fact: DataFrame
    dim_clinica: DataFrame
    dim_servicio: DataFrame
    dim_profesional: DataFrame

    @classmethod
    def vacio(cls, spark: SparkSession) -> Estado:
        return cls(*(spark.createDataFrame([], esquema(tabla)) for tabla in PUBLICADAS))

    @classmethod
    def leer(cls, spark: SparkSession, base: str) -> Estado:
        """El warehouse publicado en la base Hive. Una tabla que no existe cuenta como vacía."""

        def tabla(nombre: str) -> DataFrame:
            try:
                existe = spark.catalog.tableExists(f"{base}.{nombre}")
            except Exception:  # sin la base: Spark de prueba con el catálogo en memoria
                existe = False
            return alinear(spark.table(f"{base}.{nombre}"), nombre) if existe else spark.createDataFrame([], esquema(nombre))

        return cls(*(tabla(nombre) for nombre in PUBLICADAS))

    def dimension(self, tabla: str) -> DataFrame:
        return getattr(self, tabla)


@dataclass(frozen=True)
class Resultado:
    fact: DataFrame                     # contenido nuevo de las particiones afectadas (completas)
    particiones: list[str]              # meses afectados
    dimensiones: dict[str, DataFrame]   # las 5 dimensiones completas: son chicas y se reescriben enteras
    cuarentena: DataFrame               # rechazos y perdedores de conflictos, con su lote
    conteos: Conteos


def publicado(previo: Estado, resultado: Resultado) -> Estado:
    """El estado que deja publicar el resultado: las particiones afectadas reemplazadas y las dimensiones nuevas.

    Lo usan las pruebas para encadenar corridas sin el warehouse. Cada tabla se materializa (localCheckpoint), como
    si se hubiera escrito: si no, el plan de Spark de cada corrida contendría el de todas las anteriores.
    """
    return Estado(
        fusion.reemplazar_particiones(previo.fact, resultado.fact, resultado.particiones).localCheckpoint(),
        *(resultado.dimensiones[tabla].localCheckpoint() for tabla in PUBLICADAS[1:]),
    )


def _ultima_por_clave(validas: DataFrame, dim: Dimension) -> DataFrame:
    """La instantánea de la dimensión: por clave, la fila del lote más reciente (cada lote trae una completa)."""
    orden = Window.partitionBy(*dim.clave).orderBy(F.col("lote").desc())
    return validas.withColumn("_orden", F.row_number().over(orden)).where("_orden = 1").drop("_orden", "lote")


def aplicar(
    spark: SparkSession, citas_crudas: DataFrame, dims_crudas: dict[str, DataFrame], previo: Estado
) -> Resultado:
    """Toda la transformación de una corrida. Solo trae al driver metadatos: meses afectados y conteos."""
    # 1. Dimensiones conocidas sobre lo publicado: clínica y servicio con la instantánea más reciente (SCD tipo 1);
    #    profesional con una versión por cada cambio de sus atributos tipo 2 (SCD tipo 2, Etapa 7).
    rechazos = []
    conocidas: dict[str, DataFrame] = {}
    nuevas_versiones = None  # versiones del profesional creadas en esta corrida (para reasociar hechos publicados)
    for nombre, dim in DIMENSIONES.items():
        validas_dim, rechazadas_dim = validacion.validar_dimension(
            dims_crudas[ENTIDAD[nombre]], ENTIDAD[nombre], dim.tabla, dim.clave[0],
            marcas_de_tiempo=("cambio_en",) if dim.scd2 else (),
        )
        rechazos.append(rechazadas_dim)
        if dim.scd2:
            historia = scd2.fusionar(previo.dimension(dim.tabla), scd2.instantaneas(validas_dim))
            conocidas[dim.tabla], nuevas_versiones = historia.dim, historia.nuevas_versiones
        else:
            conocidas[dim.tabla] = alinear(
                dimensiones.construir_scd1(_ultima_por_clave(validas_dim, dim), previo.dimension(dim.tabla),
                                           list(dim.clave), dim.sk),
                dim.tabla,
            )

    # 2. Validación de las citas y miembros inferidos para las referencias que todavía no se conocen.
    validas, rechazadas = validacion.validar_citas(citas_crudas, conocidas)
    validas = validas.cache()
    finales: dict[str, DataFrame] = {}
    nuevos: list[DataFrame] = []
    for dim in DIMENSIONES.values():
        clave = list(dim.clave)
        faltantes = validas.select(*dict.fromkeys([*clave, "clinica_id"])).join(
            conocidas[dim.tabla].select(*clave), clave, "left_anti"
        )
        nuevos.append(dimensiones.miembros_inferidos(faltantes, dim))
        finales[dim.tabla] = conocidas[dim.tabla].unionByName(nuevos[-1])

    # 3. Hecho: normalizar, deduplicar, resolver contra lo publicado y reconstruir las particiones afectadas. Son
    #    afectadas las de las citas ganadoras y las de citas publicadas que una versión nueva del profesional obliga
    #    a reasociar. En todas se asigna la versión del profesional vigente al crear cada cita.
    entrantes = hechos.normalizar(validas, finales["dim_clinica"]).cache()
    dedup = fusion.deduplicar(entrantes)
    resolucion = fusion.resolver(dedup.unicas, previo.fact)
    reasociadas = fusion.particiones_reasociadas(previo.fact, nuevas_versiones)
    particiones = sorted(set(resolucion.particiones) | set(reasociadas))
    fact = hechos.asignar_profesional_sk(
        fusion.reconstruir_particiones(previo.fact, resolucion.ganadoras, particiones), finales["dim_profesional"]
    )

    # 4. Cuarentena: rechazos, perdedores de conflictos y filas publicadas desplazadas por un conflicto.
    perdedoras = dedup.conflictos.unionByName(resolucion.conflictos)
    columnas_hecho = [nombre for nombre, _ in catalogo.columnas("fact_cita")]
    conflicto = {"motivo": F.lit(validacion.CONFLICTO_VERSION), "clase": F.lit(validacion.CONFLICTO),
                 "clinica_id": F.col("clinica_id"), "cita_id": F.col("cita_id")}
    cuarentena = reduce(DataFrame.unionByName, [
        rechazadas,
        *rechazos,
        validacion.a_cuarentena(perdedoras, "citas", registro=F.col(validacion.REGISTRO),
                                lote=F.col("lote_aplicado"), **conflicto),
        validacion.a_cuarentena(resolucion.desplazadas, "citas",
                                registro=F.to_json(F.struct(*columnas_hecho), {"ignoreNullFields": "false"}),
                                lote=F.col("_lote_que_desplaza"), **conflicto),
    ])

    # 5. Fecha (rango del hecho completo) y estado.
    completo = fusion.reemplazar_particiones(previo.fact, fact, particiones)
    finales["dim_fecha"] = dimensiones.dim_fecha(spark, *dimensiones.rango_fechas(completo, ["fecha_atencion", "fecha_creacion"]))
    finales["dim_estado"] = dimensiones.dim_estado(spark)
    # La unicidad de las SK y las reglas SCD2 se validan sobre lo escrito, en publicacion.validar_staging (Etapa 8).

    # 6. Conteos, en una sola consulta: cada cita leída termina en un solo destino.
    destinos = {
        "leidos": citas_crudas,
        "aplicados": resolucion.ganadoras,
        "sin_cambio": resolucion.sin_cambio,
        "duplicados": dedup.duplicados,
        "obsoletos": dedup.obsoletos.unionByName(resolucion.obsoletas),
        "conflictos": perdedoras,
        "cuarentena": rechazadas,
        "inferidos": reduce(DataFrame.union, [df.select(F.lit(1)) for df in nuevos]),
    }
    por_destino = reduce(DataFrame.union, [df.select(F.lit(nombre).alias("destino")) for nombre, df in destinos.items()])
    cantidades = {fila["destino"]: fila["count"] for fila in por_destino.groupBy("destino").count().collect()}
    conteos = Conteos(**{nombre: cantidades.get(nombre, 0) for nombre in destinos}).verificar()
    return Resultado(fact, particiones, {t: finales[t] for t in TABLAS_DIMENSION}, cuarentena, conteos)


# --- Entrada y salida ----------------------------------------------------------------------------------------


class LoteNoListo(RuntimeError):
    """Se pidió transformar un lote que no existe o que no pasó la validación de su manifiesto."""


def leer_crudo(spark: SparkSession, control: Control, lotes: list[int]) -> tuple[DataFrame, dict[str, DataFrame]]:
    """(citas, {entidad: dimensión}) de los lotes, con la columna lote. El esquema es explícito (todo texto)."""
    partes: dict[str, list[DataFrame]] = {entidad: [] for entidad in ENTIDADES}
    for lote_id in lotes:
        datos = control.lote(lote_id)
        if datos is None or datos["estado"] != "LISTO":
            raise LoteNoListo(f"el lote {lote_id} no existe o no está LISTO")
        for entidad in ENTIDADES:
            carpeta = Path(datos["ruta"]) / entidad
            if carpeta.is_dir():
                partes[entidad].append(
                    spark.read.schema(CRUDO[entidad])
                    .option("mode", "PERMISSIVE")
                    .option("columnNameOfCorruptRecord", COLUMNA_CORRUPTA)
                    .json(uri(str(carpeta)))
                    .withColumn("lote", F.lit(lote_id).cast("bigint"))
                )

    def unir(entidad: str) -> DataFrame:
        if not partes[entidad]:
            return spark.createDataFrame([], CRUDO[entidad]).withColumn("lote", F.lit(None).cast("bigint"))
        # Spark no deja consultar el JSON crudo filtrando por la columna del registro corrupto sin materializarlo.
        return reduce(DataFrame.unionByName, partes[entidad]).cache()

    return unir("citas"), {entidad: unir(entidad) for entidad in ENTIDADES if entidad != "citas"}


def _filas_por_particion(spark: SparkSession, ruta: str, tabla: str, columna: str) -> dict:
    """Filas escritas por partición, leídas del staging (lo que de verdad quedó en disco)."""
    escritas = spark.read.schema(esquema(tabla)).parquet(uri(ruta)).groupBy(columna).count().collect()
    return {fila[0]: fila[1] for fila in escritas}


def escribir_staging(
    spark: SparkSession, entorno: Entorno, publicacion: int, resultado: Resultado, lotes: list[int]
) -> list[tuple[str, str, int]]:
    """Escribe la publicación en staging/p000017/ y devuelve (tabla, partición, filas) de lo escrito.

    Toda partición afectada queda como carpeta, aunque quede vacía (una cita que se fue de un mes puede dejarlo sin
    filas). La cuarentena tiene una partición por lote, aunque esté vacía: al publicarla reemplaza la anterior del
    mismo lote, así que reprocesar un lote no la duplica.
    """
    registro: list[tuple[str, str, int]] = []
    ruta_hecho = entorno.ruta_staging(publicacion, "fact_cita")
    (
        resultado.fact.repartition("mes_atencion")
        .sortWithinPartitions("clinica_id", "cita_id")
        .write.mode("error")
        .partitionBy("mes_atencion")
        .parquet(uri(ruta_hecho))
    )
    filas = _filas_por_particion(spark, ruta_hecho, "fact_cita", "mes_atencion")
    registro += [("fact_cita", f"mes_atencion={mes}", filas.get(mes, 0)) for mes in resultado.particiones]
    punto_de_falla("transformacion.staging_parcial")

    for tabla, df in resultado.dimensiones.items():
        ruta = entorno.ruta_staging(publicacion, tabla)
        df.coalesce(1).write.mode("error").parquet(uri(ruta))
        registro.append((tabla, "", spark.read.parquet(uri(ruta)).count()))

    ruta_cuarentena = entorno.ruta_staging(publicacion, "cuarentena")
    resultado.cuarentena.repartition("lote").write.mode("error").partitionBy("lote").parquet(uri(ruta_cuarentena))
    filas = _filas_por_particion(spark, ruta_cuarentena, "cuarentena", "lote")
    registro += [("cuarentena", f"lote={lote_id}", filas.get(lote_id, 0)) for lote_id in lotes]

    for tabla, particion, _ in registro:
        Path(entorno.ruta_staging(publicacion, tabla, particion)).mkdir(parents=True, exist_ok=True)
    return registro


def transformar(
    spark: SparkSession,
    control: Control,
    run_id: str,
    entorno: Entorno,
    lotes: list[int] | None = None,
    meses: list[str] | None = None,
) -> int | None:
    """Transforma los lotes LISTO sin aplicar (o los indicados) y deja la publicación escrita en staging, en
    PREPARANDO (la valida publicacion.validar_staging). Devuelve su id.

    meses (reproceso, Etapa 9): reconstruye esos meses desde el crudo de todos los lotes ya aplicados (o de los
    indicados). Para eso se quitan del estado publicado antes de fusionar: si no, cada fila saldría "sin cambio" y
    no se reconstruiría nada. El resultado debe ser idéntico a lo vigente, en una versión nueva de la partición.

    Si algo falla, el staging se borra, la publicación queda FALLIDA y los lotes siguen pendientes: no hay efectos
    visibles y la próxima corrida los vuelve a tomar.
    """
    inicio = datetime.now(timezone.utc)
    with exclusion_etl(control):
        modos = MODOS.get(entorno.nombre, MODOS["principal"])
        if lotes:
            lotes = sorted(lotes)
        else:
            lotes = control.lotes_aplicados(modos) if meses else control.lotes_pendientes(modos)
        if not lotes:
            print("transformar: no hay lotes pendientes")
            return None
        publicacion = control.crear_publicacion(run_id, lotes)
        try:
            citas, dims = leer_crudo(spark, control, lotes)
            previo = Estado.leer(spark, entorno.base_hive)
            if meses:
                previo = replace(previo, fact=previo.fact.where(~F.col("mes_atencion").isin(list(meses))))
            resultado = aplicar(spark, citas, dims, previo)
            registro = escribir_staging(spark, entorno, publicacion, resultado, lotes)
            for tabla, particion, filas in registro:
                control.registrar_particion(
                    publicacion, tabla, particion, None, entorno.ruta_publicada(publicacion, tabla, particion), filas
                )
            control.registrar_metrica(
                run_id, "transformar", resultado.conteos, inicio, datetime.now(timezone.utc), "EXITOSA",
                detalle=f"publicación {publicacion}: lotes {lotes}; meses {resultado.particiones}"[:2000],
            )
            # Queda en PREPARANDO: publicacion.validar_staging la revisa y la deja PREPARADA (Etapa 8).
        except Exception as error:
            shutil.rmtree(Path(entorno.staging) / nombre_publicacion(publicacion), ignore_errors=True)
            control.estado_publicacion(publicacion, "FALLIDA")
            control.registrar_metrica(run_id, "transformar", Conteos(), inicio, datetime.now(timezone.utc), "FALLIDA",
                                      detalle=f"{type(error).__name__}: {error}"[:2000])
            raise
        finally:
            spark.catalog.clearCache()
    print(f"transformar: publicación {publicacion} escrita en staging; lotes {lotes}; meses {resultado.particiones}; "
          f"{resultado.conteos}")
    return publicacion
