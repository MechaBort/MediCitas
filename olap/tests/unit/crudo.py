"""Lotes crudos de prueba para la transformación (Etapa 6), tal como los escribe la extracción: todo como texto.

Las pruebas arman cada lote con createDataFrame sobre el mismo esquema de lectura que usa el job (esquemas.CRUDO),
más la columna lote. Así prueban la transformación completa (ejecutar.aplicar) sin servicios.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from pyspark.sql import functions as F

from medicitas_olap.esquemas import COLUMNA_CORRUPTA, CRUDO
from medicitas_olap.transformacion import ejecutar

CLINICAS = [
    {"clinica_id": "1", "codigo": "CR-SJ-001", "nombre": "Clínica San José", "zona_horaria": "America/Costa_Rica",
     "activa": "true", "actualizada_en": "2025-01-01T00:00:00.000000Z"},
    {"clinica_id": "3", "codigo": "CO-BO-001", "nombre": "Clínica Bogotá", "zona_horaria": "America/Bogota",
     "activa": "true", "actualizada_en": "2025-01-01T00:00:00.000000Z"},
]
PROFESIONALES = [
    {"profesional_id": "100", "clinica_id": "1", "nombre_mostrado": "Ana Mora", "especialidades": "Medicina general",
     "activo": "true", "cambio_en": "2025-01-01T00:00:00.000000Z"},
    {"profesional_id": "300", "clinica_id": "3", "nombre_mostrado": "Luis Gómez", "especialidades": "Odontología",
     "activo": "true", "cambio_en": "2025-01-01T00:00:00.000000Z"},
]
SERVICIOS = [
    {"servicio_id": "10", "clinica_id": "1", "nombre": "Consulta general", "duracion_min": "30", "especialidad_id": "1",
     "especialidad": "Medicina general", "activo": "true", "actualizada_en": "2025-01-01T00:00:00.000000Z"},
    {"servicio_id": "30", "clinica_id": "3", "nombre": "Limpieza dental", "duracion_min": "45", "especialidad_id": "3",
     "especialidad": "Odontología", "activo": "true", "actualizada_en": "2025-01-01T00:00:00.000000Z"},
]
# Profesional y servicio de cada clínica de prueba.
DE_LA_CLINICA = {1: ("100", "10"), 3: ("300", "30")}


def cita(
    cita_id: int,
    version: int | str = 1,
    estado: str | None = "reservada",
    clinica_id: int = 1,
    inicio: str = "2025-03-10T15:00:00.000000Z",
    creada: str = "2025-03-01T12:00:00.000000Z",
    **campos,
) -> dict:
    """Una cita cruda válida de 30 minutos. campos reemplaza cualquier columna del crudo (por ejemplo atencion_fin)."""
    profesional, servicio = DE_LA_CLINICA.get(clinica_id, ("100", "10"))
    fin = (datetime.fromisoformat(inicio.replace("Z", "+00:00")) + timedelta(minutes=30)).isoformat(timespec="microseconds")
    registro = {
        "clinica_id": str(clinica_id), "cita_id": str(cita_id), "profesional_id": profesional, "servicio_id": servicio,
        "estado": estado, "atencion_inicio": inicio, "atencion_fin": fin, "creada_en": creada, "cancelada_en": None,
        "cita_origen_id": None, "actualizada_en": creada, "version": str(version), "change_seq": str(cita_id * 100),
    }
    registro.update(campos)
    return registro


def malformado(texto: str = '{"cita_id": 7, "estado": ') -> dict:
    """Una línea que no es JSON: Spark la deja en la columna del registro corrupto."""
    return {COLUMNA_CORRUPTA: texto}


def crudo(spark, entidad: str, filas: list[dict], lote: int = 1):
    esquema = CRUDO[entidad]
    tuplas = [tuple(fila.get(campo.name) for campo in esquema.fields) for fila in filas]
    return spark.createDataFrame(tuplas, esquema).withColumn("lote", F.lit(lote).cast("bigint"))


def lote(spark, citas: list[dict], numero: int = 1, clinicas=CLINICAS, profesionales=PROFESIONALES, servicios=SERVICIOS):
    """(citas crudas, dimensiones crudas) de un lote, como las lee ejecutar.transformar."""
    dims = {
        "clinicas": crudo(spark, "clinicas", clinicas, numero),
        "profesionales": crudo(spark, "profesionales", profesionales, numero),
        "servicios": crudo(spark, "servicios", servicios, numero),
    }
    return crudo(spark, "citas", citas, numero), dims


def aplicar(spark, previo, citas: list[dict], numero: int = 1, **dims):
    """Aplica un lote sobre el estado previo y devuelve (estado publicado, resultado de la corrida)."""
    citas_crudas, dims_crudas = lote(spark, citas, numero, **dims)
    resultado = ejecutar.aplicar(spark, citas_crudas, dims_crudas, previo)
    return ejecutar.publicado(previo, resultado), resultado


def vacio(spark):
    return ejecutar.Estado.vacio(spark)


def filas_por_cita(df) -> dict:
    return {fila["cita_id"]: fila for fila in df.collect()}
