"""Dimensiones del warehouse: SCD tipo 1, miembros inferidos, fecha y estado.

Cada función devuelve un DataFrame. Escribirlo (staging, publicación) es de las Etapas 6 y 8. La lógica SCD2 de
dim_profesional es de la Etapa 7: aquí solo se define su miembro inferido (la versión inicial).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F

from medicitas_olap import catalogo
from medicitas_olap.transformacion import claves

PENDIENTE = "Pendiente"

# Vigencia de la primera versión SCD2 y del intervalo abierto ([desde, hasta), en UTC).
INICIO_SCD2 = "1900-01-01 00:00:00"
FIN_SCD2 = "9999-12-31 00:00:00"

# Los mismos ids y nombres que agenda.appointment_statuses del OLTP (db/sql/03-catalogs.sql).
ESTADOS: tuple[tuple[int, str, bool], ...] = (
    (1, "reservada", False),
    (2, "atendida", True),
    (3, "ausente", True),
    (4, "cancelada", True),
    (5, "reprogramada", True),
)

MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


@dataclass(frozen=True)
class Dimension:
    """Cómo se identifica una dimensión que viene del OLTP y qué atributos lleva su miembro inferido."""

    tabla: str
    clave: tuple[str, ...]
    sk: str
    pendientes: dict[str, object] = field(default_factory=dict)
    scd2: bool = False

    def expresion_sk(self):
        """La SK de una fila: la clave de negocio y, en SCD2, también el inicio de la vigencia."""
        return claves.sk(*self.clave, "vigente_desde") if self.scd2 else claves.sk(*self.clave)


DIMENSIONES: dict[str, Dimension] = {
    # En una clínica inferida la zona es UTC para que el cálculo de la fecha local no falle. En la práctica no
    # ocurre: cada lote trae la instantánea completa de clínicas.
    "clinica": Dimension("dim_clinica", ("clinica_id",), "clinica_sk",
                         {"codigo": PENDIENTE, "nombre": PENDIENTE, "zona_horaria": "UTC", "activa": True}),
    "servicio": Dimension("dim_servicio", ("servicio_id",), "servicio_sk",
                          {"nombre": PENDIENTE, "especialidad": PENDIENTE, "activo": True}),
    "profesional": Dimension("dim_profesional", ("profesional_id",), "profesional_sk",
                             {"nombre_mostrado": PENDIENTE, "especialidades": PENDIENTE, "activo": True}, scd2=True),
}


def alinear(df: DataFrame, tabla: str) -> DataFrame:
    """Deja el DataFrame con exactamente las columnas de la tabla, en el orden y con los tipos del DDL."""
    return df.select(*[F.col(nombre).cast(tipo).alias(nombre) for nombre, tipo in catalogo.columnas(tabla)])


def construir_scd1(
    instantanea: DataFrame,
    previa: DataFrame | None,
    clave_natural: str | Sequence[str],
    sk: str,
    expresion: Column | None = None,
) -> DataFrame:
    """SCD tipo 1: la instantánea sobrescribe los atributos y la SK no cambia; nada se borra.

    - Cada fila de la instantánea sale con su SK determinista y es_inferido = false. Así un miembro inferido previo
      queda reemplazado por la fila real, con la misma SK.
    - Las filas previas cuya clave no viene en la instantánea se conservan tal cual. Una baja lógica llega en la
      instantánea con activo = false (las vistas del contrato no filtran por is_active).
    - expresion: la SK, si no depende solo de la clave de negocio (en dim_profesional también entra vigente_desde).
    """
    clave = [clave_natural] if isinstance(clave_natural, str) else list(clave_natural)
    expresion = claves.sk(*clave) if expresion is None else expresion
    nuevas = instantanea.select(expresion.alias(sk), *instantanea.columns, F.lit(False).alias("es_inferido"))
    if previa is None:
        return nuevas
    conservadas = previa.join(instantanea.select(*clave), on=clave, how="left_anti")
    return nuevas.unionByName(conservadas)


def miembros_inferidos(claves_faltantes: DataFrame, dim: Dimension) -> DataFrame:
    """Filas es_inferido = true para claves que los hechos referencian y la dimensión no tiene todavía.

    Llevan la MISMA SK que tendrá la fila real, porque la SK solo depende de la clave de negocio. En la dimensión SCD2,
    el inferido es la versión inicial (vigente desde 1900-01-01, abierta). Las columnas de claves_faltantes que la
    dimensión también tiene (por ejemplo clinica_id) se conservan.
    """
    fijas = {"es_inferido": True}
    if dim.scd2:
        fijas |= {"vigente_desde": INICIO_SCD2, "vigente_hasta": FIN_SCD2, "es_actual": True}
    disponibles = set(claves_faltantes.columns)
    seleccion = []
    for nombre, tipo in catalogo.columnas(dim.tabla):
        if nombre == dim.sk:
            continue
        if nombre in disponibles:
            valor = F.col(nombre)
        elif nombre in fijas:
            valor = F.lit(fijas[nombre])
        elif nombre in dim.pendientes:
            valor = F.lit(dim.pendientes[nombre])
        else:
            valor = F.lit(None)
        seleccion.append(valor.cast(tipo).alias(nombre))
    inferidos = claves_faltantes.dropDuplicates(list(dim.clave)).select(*seleccion)
    return alinear(inferidos.withColumn(dim.sk, dim.expresion_sk()), dim.tabla)


def rango_fechas(df: DataFrame, columnas: Sequence[str]) -> tuple[date, date]:
    """Rango de dim_fecha a partir de los datos: años completos, con un año de margen a cada lado.

    Redondear a años hace que el rango solo cambie cuando los datos entran en un año nuevo. Si no hay fechas, se
    usa el año en curso.
    """
    minimos = [F.min(c) for c in columnas]
    maximos = [F.max(c) for c in columnas]
    fila = df.select(
        (minimos[0] if len(minimos) == 1 else F.least(*minimos)).alias("minimo"),
        (maximos[0] if len(maximos) == 1 else F.greatest(*maximos)).alias("maximo"),
    ).first()
    hoy = date.today()
    minimo = fila["minimo"] or hoy
    maximo = fila["maximo"] or hoy
    return date(minimo.year - 1, 1, 1), date(maximo.year + 1, 12, 31)


def clave_fecha(fecha: str | Column) -> Column:
    """Clave de dim_fecha: la fecha como entero yyyymmdd. La usan dim_fecha y los dos roles de fecha del hecho."""
    columna = F.col(fecha) if isinstance(fecha, str) else fecha
    return F.year(columna) * 10000 + F.month(columna) * 100 + F.dayofmonth(columna)


def dim_fecha(spark: SparkSession, desde: date, hasta: date) -> DataFrame:
    """Un día por fila entre desde y hasta (inclusive). fecha_sk = yyyymmdd; lunes = 1 y domingo = 7 (ISO)."""
    dias = spark.createDataFrame([(desde, hasta)], "desde DATE, hasta DATE").select(
        F.explode(F.sequence("desde", "hasta")).alias("fecha")
    )
    dia_semana = F.expr("weekday(fecha) + 1")
    return alinear(
        dias.select(
            clave_fecha("fecha").alias("fecha_sk"),
            "fecha",
            F.year("fecha").alias("anio"),
            F.quarter("fecha").alias("trimestre"),
            F.month("fecha").alias("mes"),
            F.element_at(F.array(*[F.lit(m) for m in MESES]), F.month("fecha")).alias("nombre_mes"),
            F.dayofmonth("fecha").alias("dia"),
            dia_semana.alias("dia_semana"),
            F.element_at(F.array(*[F.lit(d) for d in DIAS]), dia_semana).alias("nombre_dia"),
            (dia_semana >= 6).alias("es_fin_de_semana"),
        ),
        "dim_fecha",
    )


def dim_estado(spark: SparkSession) -> DataFrame:
    """Las 5 filas fijas de dim_estado, con los ids del OLTP. El orden de presentación sigue al id."""
    filas = [(estado_sk, estado, es_final, estado_sk) for estado_sk, estado, es_final in ESTADOS]
    return alinear(spark.createDataFrame(filas, "estado_sk INT, estado STRING, es_final BOOLEAN, orden INT"), "dim_estado")
