"""Validación de los registros crudos y cuarentena con motivo (E2-5).

El crudo se lee con todos los campos como texto (esquemas.CRUDO). Aquí se convierte cada campo a su tipo con
try_cast, que devuelve NULL en vez de fallar, y se decide el destino de cada registro en Spark, sin recorrer filas:
  - válido: sigue a la normalización (hechos.normalizar);
  - rechazado: va a wh.cuarentena con un motivo, una clase, el registro crudo completo y su lote. Nunca se descarta
    sin rastro ("descartarlos sin dejar rastro impide explicar las diferencias").

Clases:
  - INVALIDO: el registro está mal por sí mismo (mal formado, falta un campo, fecha o versión ilegibles).
  - CONFLICTO: el registro está bien, pero choca con otro dato: con las dimensiones (CLINICA_INCONSISTENTE) o con
    otra versión de la misma cita (CONFLICTO_VERSION, que decide fusion).

Una referencia a una dimensión que todavía no se conoce NO es un rechazo: la resuelve un miembro inferido.
"""

from __future__ import annotations

from functools import reduce

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

from medicitas_olap import catalogo
from medicitas_olap.esquemas import COLUMNA_CORRUPTA, ENTIDADES
from medicitas_olap.transformacion.dimensiones import ESTADOS, alinear

INVALIDO = "INVALIDO"
CONFLICTO = "CONFLICTO"

REGISTRO_MALFORMADO = "REGISTRO_MALFORMADO"
CAMPO_OBLIGATORIO = "CAMPO_OBLIGATORIO"
ESTADO_INVALIDO = "ESTADO_INVALIDO"
FECHA_INVALIDA = "FECHA_INVALIDA"
PERIODO_INVALIDO = "PERIODO_INVALIDO"
VERSION_INVALIDA = "VERSION_INVALIDA"
CLINICA_INCONSISTENTE = "CLINICA_INCONSISTENTE"
CONFLICTO_VERSION = "CONFLICTO_VERSION"

# Columna auxiliar que viaja con cada cita válida hasta la fusión: si pierde un conflicto de versión, su registro
# crudo es lo que se guarda en cuarentena. No forma parte del hecho.
REGISTRO = "_registro_json"

# Tipo de cada campo de la cita, con los nombres del crudo.
TIPOS_CITA: dict[str, str] = {
    "clinica_id": "INT",
    "cita_id": "BIGINT",
    "profesional_id": "INT",
    "servicio_id": "INT",
    "estado": "STRING",
    "atencion_inicio": "TIMESTAMP",
    "atencion_fin": "TIMESTAMP",
    "creada_en": "TIMESTAMP",
    "cancelada_en": "TIMESTAMP",
    "cita_origen_id": "BIGINT",
    "actualizada_en": "TIMESTAMP",
    "version": "BIGINT",
    "change_seq": "BIGINT",
}
OBLIGATORIOS = ("clinica_id", "cita_id", "profesional_id", "servicio_id", "estado", "atencion_inicio", "atencion_fin",
                "creada_en", "version")
IDENTIFICADORES = ("clinica_id", "cita_id", "profesional_id", "servicio_id", "cita_origen_id", "change_seq")
FECHAS = ("atencion_inicio", "atencion_fin", "creada_en", "cancelada_en", "actualizada_en")


def convertir(campo: str, tipo: str) -> Column:
    """El campo de texto convertido a su tipo; NULL si no se puede (try_cast no falla, aunque ANSI esté activo)."""
    return F.expr(f"try_cast(`{campo}` AS {tipo})")


def _tipado(campo: str) -> Column:
    return F.col(f"_t_{campo}")


def _ilegible(campo: str) -> Column:
    """El campo trae un valor, pero no se puede convertir a su tipo."""
    return F.col(campo).isNotNull() & _tipado(campo).isNull()


def _registro_crudo(columnas: tuple[str, ...]) -> Column:
    """El registro tal como llegó: el texto corrupto, o el JSON de sus campos (con los nulos explícitos)."""
    return F.coalesce(
        F.col(COLUMNA_CORRUPTA),
        F.to_json(F.struct(*columnas), {"ignoreNullFields": "false"}),
    )


def _primer_motivo(reglas: list[tuple[Column, str]]) -> Column:
    """El motivo de la primera regla que se cumple; NULL si el registro es válido."""
    return reduce(lambda expresion, regla: expresion.when(regla[0], regla[1]), reglas[1:],
                  F.when(reglas[0][0], reglas[0][1]))


def a_cuarentena(
    df: DataFrame,
    entidad: str,
    motivo: Column,
    clase: Column,
    clinica_id: Column,
    cita_id: Column,
    registro: Column,
    lote: Column,
) -> DataFrame:
    """Filas de wh.cuarentena, con las columnas y tipos del DDL."""
    return alinear(
        df.select(
            F.lit(entidad).alias("entidad"),
            motivo.alias("motivo"),
            clase.alias("clase"),
            clinica_id.alias("clinica_id"),
            cita_id.alias("cita_id"),
            registro.alias("registro_json"),
            F.current_timestamp().alias("detectado_en"),
            lote.alias("lote"),
        ),
        "cuarentena",
    )


def validar_citas(crudas: DataFrame, dims: dict[str, DataFrame]) -> tuple[DataFrame, DataFrame]:
    """(válidas, rechazadas). dims trae dim_profesional y dim_servicio ya conocidos (sin los inferidos).

    Las válidas salen con los campos convertidos (mismos nombres del crudo), el lote y el registro crudo (REGISTRO).
    Las rechazadas salen con las columnas de wh.cuarentena.
    """
    _, columnas = ENTIDADES["citas"]
    # Clínica de cada profesional y servicio conocido. Un miembro inferido no cuenta: su clínica salió de una cita.
    clinica_profesional = dims["dim_profesional"].where(~F.col("es_inferido")).groupBy("profesional_id").agg(
        F.max("clinica_id").alias("_clinica_profesional")
    ).withColumnRenamed("profesional_id", "_profesional")
    clinica_servicio = dims["dim_servicio"].where(~F.col("es_inferido")).groupBy("servicio_id").agg(
        F.max("clinica_id").alias("_clinica_servicio")
    ).withColumnRenamed("servicio_id", "_servicio")

    tipadas = crudas.select(
        "*", *[convertir(campo, tipo).alias(f"_t_{campo}") for campo, tipo in TIPOS_CITA.items()]
    )
    con_clinicas = (
        tipadas.join(F.broadcast(clinica_profesional), _tipado("profesional_id") == F.col("_profesional"), "left")
        .join(F.broadcast(clinica_servicio), _tipado("servicio_id") == F.col("_servicio"), "left")
    )
    otra_clinica = (
        (F.col("_clinica_profesional").isNotNull() & (F.col("_clinica_profesional") != _tipado("clinica_id")))
        | (F.col("_clinica_servicio").isNotNull() & (F.col("_clinica_servicio") != _tipado("clinica_id")))
    )
    reglas = [(F.col(COLUMNA_CORRUPTA).isNotNull(), REGISTRO_MALFORMADO)]
    reglas += [(F.col(campo).isNull(), f"{CAMPO_OBLIGATORIO}:{campo}") for campo in OBLIGATORIOS]
    reglas += [(_ilegible(campo), REGISTRO_MALFORMADO) for campo in IDENTIFICADORES]
    reglas += [(~F.col("estado").isin([nombre for _, nombre, _ in ESTADOS]), ESTADO_INVALIDO)]
    reglas += [(_ilegible(campo), FECHA_INVALIDA) for campo in FECHAS]
    reglas += [
        (_tipado("atencion_fin") <= _tipado("atencion_inicio"), PERIODO_INVALIDO),
        (_tipado("version").isNull() | (_tipado("version") < 1), VERSION_INVALIDA),
        (otra_clinica, CLINICA_INCONSISTENTE),
    ]
    marcadas = con_clinicas.select(
        "*", _primer_motivo(reglas).alias("_motivo"), _registro_crudo(columnas).alias(REGISTRO)
    )

    validas = marcadas.where(F.col("_motivo").isNull()).select(
        *[_tipado(campo).alias(campo) for campo in TIPOS_CITA], "lote", REGISTRO
    )
    rechazadas = a_cuarentena(
        marcadas.where(F.col("_motivo").isNotNull()),
        "citas",
        motivo=F.col("_motivo"),
        clase=F.when(F.col("_motivo") == CLINICA_INCONSISTENTE, CONFLICTO).otherwise(INVALIDO),
        clinica_id=_tipado("clinica_id"),
        cita_id=_tipado("cita_id"),
        registro=F.col(REGISTRO),
        lote=F.col("lote"),
    )
    return validas, rechazadas


def validar_dimension(
    crudas: DataFrame, entidad: str, tabla: str, clave: str, marcas_de_tiempo: tuple[str, ...] = ()
) -> tuple[DataFrame, DataFrame]:
    """(válidas, rechazadas) de la instantánea de una dimensión.

    Las válidas traen los campos que la tabla también tiene, ya convertidos a los tipos del DDL, y el lote. Se
    rechaza un registro mal formado o sin clave: sin clave no se puede ubicar en la dimensión.

    marcas_de_tiempo: campos del crudo que la tabla no guarda pero la transformación necesita, obligatorios y de tipo
    TIMESTAMP. dim_profesional usa cambio_en como inicio de una versión nueva (SCD2, Etapa 7).
    """
    tipos = dict(catalogo.columnas(tabla)) | dict.fromkeys(marcas_de_tiempo, "TIMESTAMP")
    _, columnas = ENTIDADES[entidad]
    comunes = [campo for campo in columnas if campo in tipos]
    tipadas = crudas.select("*", *[convertir(campo, tipos[campo]).alias(f"_t_{campo}") for campo in comunes])
    motivo = _primer_motivo([
        (F.col(COLUMNA_CORRUPTA).isNotNull(), REGISTRO_MALFORMADO),
        (F.col(clave).isNull(), f"{CAMPO_OBLIGATORIO}:{clave}"),
        (_tipado(clave).isNull(), REGISTRO_MALFORMADO),
        *[(F.col(campo).isNull(), f"{CAMPO_OBLIGATORIO}:{campo}") for campo in marcas_de_tiempo],
        *[(_ilegible(campo), FECHA_INVALIDA) for campo in marcas_de_tiempo],
    ])
    marcadas = tipadas.select("*", motivo.alias("_motivo"))
    validas = marcadas.where(F.col("_motivo").isNull()).select(
        *[_tipado(campo).alias(campo) for campo in comunes], "lote"
    )
    rechazadas = a_cuarentena(
        marcadas.where(F.col("_motivo").isNotNull()),
        entidad,
        motivo=F.col("_motivo"),
        clase=F.lit(INVALIDO),
        clinica_id=_tipado("clinica_id") if "clinica_id" in comunes else F.lit(None),
        cita_id=F.lit(None),
        registro=_registro_crudo(columnas),
        lote=F.col("lote"),
    )
    return validas, rechazadas
