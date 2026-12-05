"""Etapa 5: claves sustitutas deterministas, SCD tipo 1, miembros inferidos y las dimensiones de fecha y estado.

Corren con Spark local (fixture spark), sin servicios: el DDL se lee del paquete, no del metastore.
"""

from __future__ import annotations

from datetime import date

import pytest

from medicitas_olap import catalogo
from medicitas_olap.transformacion import claves, dimensiones
from medicitas_olap.transformacion.dimensiones import DIMENSIONES

SERVICIOS = [
    (10, 1, "Consulta general", 30, 1, "Medicina general", True),
    (11, 1, "Control", 20, 1, "Medicina general", True),
    (20, 2, "Ortodoncia", 45, 3, "Odontología", True),
]
COLUMNAS_SERVICIO = (
    "servicio_id INT, clinica_id INT, nombre STRING, duracion_min INT, especialidad_id INT, especialidad STRING, "
    "activo BOOLEAN"
)


def instantanea_servicios(spark, filas=SERVICIOS):
    return spark.createDataFrame(filas, COLUMNAS_SERVICIO)


def dim_servicio(spark, filas=SERVICIOS, previa=None):
    return dimensiones.construir_scd1(instantanea_servicios(spark, filas), previa, "servicio_id", "servicio_sk")


def por_clave(df, clave: str, columna: str) -> dict:
    return {fila[clave]: fila[columna] for fila in df.collect()}


def tipos(df) -> list[tuple[str, str]]:
    return [(campo.name, campo.dataType.simpleString()) for campo in df.schema.fields]


def tipos_ddl(tabla: str) -> list[tuple[str, str]]:
    return [(nombre, tipo.lower()) for nombre, tipo in catalogo.columnas(tabla)]


@pytest.mark.req("E2-7")
def test_sk_deterministas_entre_reconstrucciones(spark):
    """La misma instantánea, en otro orden y con otro particionamiento, produce las mismas SK."""
    primera = dim_servicio(spark)
    segunda = dimensiones.construir_scd1(
        instantanea_servicios(spark, list(reversed(SERVICIOS))).repartition(3), None, "servicio_id", "servicio_sk"
    )
    sk = por_clave(primera, "servicio_id", "servicio_sk")
    assert sk == por_clave(segunda, "servicio_id", "servicio_sk")
    assert len(set(sk.values())) == len(SERVICIOS)
    claves.validar_unicidad_sk(primera, "servicio_sk", ["servicio_id"])

    # La SK depende solo de la clave de negocio: la misma expresión sobre cualquier DataFrame da el mismo valor.
    suelta = spark.createDataFrame([(10,)], "servicio_id INT").select(claves.sk("servicio_id").alias("sk")).first()
    assert suelta["sk"] == sk[10]

    # En una clave compuesta, un nulo no se confunde con un valor ni cambia de posición.
    compuestas = spark.createDataFrame([(1, None), (None, 1), (1, 1)], "a INT, b INT").select(claves.sk("a", "b"))
    assert compuestas.distinct().count() == 3


@pytest.mark.req("E2-7")
def test_colision_de_sk_se_detecta(spark):
    """validar_unicidad_sk falla si una misma SK corresponde a dos claves de negocio distintas."""
    df = spark.createDataFrame([(1, 7), (2, 7), (3, 8)], "servicio_id INT, servicio_sk BIGINT")
    with pytest.raises(claves.ColisionSK):
        claves.validar_unicidad_sk(df, "servicio_sk", ["servicio_id"])
    claves.validar_unicidad_sk(df.where("servicio_id <> 2"), "servicio_sk", ["servicio_id"])


@pytest.mark.req("E2-7")
def test_inferido_se_reemplaza_sin_cambiar_sk(spark):
    """Un miembro inferido tiene la SK que tendrá la fila real; al llegar el dato se sobrescribe en su lugar."""
    faltantes = spark.createDataFrame([(99, 2)], "servicio_id INT, clinica_id INT")
    inferido = dimensiones.miembros_inferidos(faltantes, DIMENSIONES["servicio"]).first()
    assert inferido["es_inferido"] is True
    assert inferido["nombre"] == dimensiones.PENDIENTE
    assert inferido["clinica_id"] == 2

    previa = dimensiones.alinear(dim_servicio(spark), "dim_servicio").unionByName(
        dimensiones.miembros_inferidos(faltantes, DIMENSIONES["servicio"])
    )
    nueva = dim_servicio(spark, SERVICIOS + [(99, 2, "Endodoncia", 60, 3, "Odontología", True)], previa)
    filas = nueva.where("servicio_id = 99").collect()
    assert len(filas) == 1
    assert filas[0]["es_inferido"] is False
    assert filas[0]["nombre"] == "Endodoncia"
    assert filas[0]["servicio_sk"] == inferido["servicio_sk"]

    # En la dimensión SCD2, el inferido es la versión inicial (1900-01-01, abierta), con la SK de esa versión.
    profesional = dimensiones.miembros_inferidos(
        spark.createDataFrame([(7, 1)], "profesional_id INT, clinica_id INT"), DIMENSIONES["profesional"]
    ).first()
    assert str(profesional["vigente_desde"]) == "1900-01-01 00:00:00"
    assert str(profesional["vigente_hasta"]) == "9999-12-31 00:00:00"
    assert profesional["es_actual"] is True
    version_inicial = spark.sql("SELECT 7 AS profesional_id, TIMESTAMP'1900-01-01 00:00:00' AS vigente_desde")
    assert version_inicial.select(claves.sk("profesional_id", "vigente_desde")).first()[0] == profesional["profesional_sk"]


@pytest.mark.req("E2-7")
def test_scd1_conserva_filas_ausentes(spark):
    """Tipo 1: los atributos se sobrescriben con la fuente y una fila que ya no viene en la instantánea no se borra."""
    previa = dim_servicio(spark)
    nueva = dim_servicio(
        spark,
        [
            (10, 1, "Consulta general (renombrada)", 30, 1, "Medicina general", False),
            (20, 2, "Ortodoncia", 45, 3, "Odontología", True),
        ],
        previa,
    )
    nombres = por_clave(nueva, "servicio_id", "nombre")
    assert set(nombres) == {10, 11, 20}
    assert nombres[10] == "Consulta general (renombrada)"
    assert por_clave(nueva, "servicio_id", "activo")[10] is False  # activo según la fuente
    assert nombres[11] == "Control"  # ausente en la instantánea: se conserva igual
    assert por_clave(nueva, "servicio_id", "servicio_sk") == por_clave(previa, "servicio_id", "servicio_sk")


def test_dim_fecha_cubre_rango_de_datos(spark):
    """El rango sale de los datos (años completos, uno antes y uno después) y la clave es yyyymmdd."""
    datos = spark.createDataFrame(
        [(date(2025, 3, 10), date(2025, 4, 2)), (date(2024, 12, 30), date(2026, 7, 1))],
        "fecha_creacion DATE, fecha_atencion DATE",
    )
    desde, hasta = dimensiones.rango_fechas(datos, ["fecha_creacion", "fecha_atencion"])
    assert (desde, hasta) == (date(2023, 1, 1), date(2027, 12, 31))

    dim = dimensiones.dim_fecha(spark, desde, hasta)
    assert dim.count() == (hasta - desde).days + 1
    assert dim.select("fecha_sk").distinct().count() == dim.count()

    filas = {fila["fecha"]: fila for fila in dim.where("fecha IN (DATE'2025-03-10', DATE'2026-07-04')").collect()}
    lunes = filas[date(2025, 3, 10)]
    assert (lunes["fecha_sk"], lunes["anio"], lunes["trimestre"], lunes["mes"], lunes["dia"]) == (20250310, 2025, 1, 3, 10)
    assert (lunes["nombre_mes"], lunes["dia_semana"], lunes["nombre_dia"], lunes["es_fin_de_semana"]) == (
        "marzo", 1, "lunes", False,
    )
    sabado = filas[date(2026, 7, 4)]
    assert (sabado["trimestre"], sabado["nombre_mes"], sabado["dia_semana"], sabado["nombre_dia"]) == (
        3, "julio", 6, "sábado",
    )
    assert sabado["es_fin_de_semana"] is True


def test_dim_estado_cinco_filas(spark):
    """dim_estado tiene los 5 estados con los mismos ids que agenda.appointment_statuses del OLTP."""
    filas = {fila["estado_sk"]: (fila["estado"], fila["es_final"]) for fila in dimensiones.dim_estado(spark).collect()}
    assert filas == {
        1: ("reservada", False),
        2: ("atendida", True),
        3: ("ausente", True),
        4: ("cancelada", True),
        5: ("reprogramada", True),
    }


def test_ddl_declara_las_tablas_del_modelo():
    """El DDL del paquete declara la estrella completa, con la partición de cada tabla."""
    assert catalogo.tablas() == [
        "dim_clinica", "dim_servicio", "dim_profesional", "dim_fecha", "dim_estado",
        "fact_cita", "cuarentena", "meta_carga", "meta_ejecucion",
    ]
    assert catalogo.particion("fact_cita") == ["mes_atencion"]
    assert catalogo.particion("cuarentena") == ["lote"]
    assert catalogo.particion("meta_carga") == catalogo.particion("meta_ejecucion") == ["publicacion_id"]
    assert catalogo.particion("dim_clinica") == []
    assert catalogo.columnas("fact_cita")[-1] == ("mes_atencion", "STRING")


def test_salidas_coinciden_con_ddl(spark):
    """Cada DataFrame que construye este módulo tiene exactamente las columnas y tipos del DDL de su tabla."""
    assert tipos(dimensiones.dim_estado(spark)) == tipos_ddl("dim_estado")
    assert tipos(dimensiones.dim_fecha(spark, date(2025, 1, 1), date(2025, 1, 31))) == tipos_ddl("dim_fecha")
    assert tipos(dimensiones.alinear(dim_servicio(spark), "dim_servicio")) == tipos_ddl("dim_servicio")
    for dim in DIMENSIONES.values():
        columnas = dict.fromkeys([*dim.clave, "clinica_id"])
        faltantes = spark.createDataFrame([tuple(1 for _ in columnas)], ", ".join(f"{c} INT" for c in columnas))
        assert tipos(dimensiones.miembros_inferidos(faltantes, dim)) == tipos_ddl(dim.tabla)
