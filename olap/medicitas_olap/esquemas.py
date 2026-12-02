"""Contrato de los lotes crudos: qué columnas se extraen de cada vista del OLTP y con qué esquema se leen después.

La extracción pide las columnas POR NOMBRE (nunca SELECT *): si mañana una vista del esquema olap gana una columna,
no aparece sola en el crudo. La transformación (Etapa 6) lee el crudo con el esquema explícito CRUDO[entidad]:
todos los campos como texto más _registro_corrupto, para que un valor mal formado llegue a la cuarentena con su motivo
en lugar de convertirse en NULL en silencio.
"""

from __future__ import annotations

from pyspark.sql.types import StringType, StructField, StructType

VERSION_ESQUEMA = 1
COLUMNA_CORRUPTA = "_registro_corrupto"

# Entidad del lote -> (vista del contrato, columnas en orden).
ENTIDADES: dict[str, tuple[str, tuple[str, ...]]] = {
    "citas": (
        "olap.v_citas",
        (
            "clinica_id", "cita_id", "profesional_id", "servicio_id", "estado", "atencion_inicio", "atencion_fin",
            "creada_en", "cancelada_en", "cita_origen_id", "actualizada_en", "version", "change_seq",
        ),
    ),
    "clinicas": ("olap.v_clinicas", ("clinica_id", "codigo", "nombre", "zona_horaria", "activa", "actualizada_en")),
    "profesionales": (
        "olap.v_profesionales",
        ("profesional_id", "clinica_id", "nombre_mostrado", "especialidades", "activo", "cambio_en"),
    ),
    "servicios": (
        "olap.v_servicios",
        ("servicio_id", "clinica_id", "nombre", "duracion_min", "especialidad_id", "especialidad", "activo",
         "actualizada_en"),
    ),
}

# Formato de las marcas de tiempo en el crudo: ISO 8601 con MICROsegundos y zona. El formato JSON por defecto de
# Spark solo guarda milisegundos, y dos cambios de una cita en el mismo milisegundo quedarían indistinguibles.
FORMATO_TIMESTAMP = "yyyy-MM-dd'T'HH:mm:ss.SSSSSSXXX"


def esquema_crudo(entidad: str) -> StructType:
    """Esquema explícito de lectura del crudo: todo como texto más la columna del registro corrupto."""
    _, columnas = ENTIDADES[entidad]
    return StructType([StructField(c, StringType()) for c in columnas] + [StructField(COLUMNA_CORRUPTA, StringType())])


CRUDO: dict[str, StructType] = {entidad: esquema_crudo(entidad) for entidad in ENTIDADES}
