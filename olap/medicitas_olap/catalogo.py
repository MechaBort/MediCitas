"""Catálogo Hive del warehouse.

Etapa 1: crea las bases. Las tablas y vistas se agregan en las Etapas 5 y 8. La operación es
idempotente: olap-init la ejecuta en cada "docker compose up".
"""

from __future__ import annotations

from medicitas_olap import thrift
from medicitas_olap.config import BASE_BI, ENTORNOS, RAIZ_WAREHOUSE, uri

BASES: dict[str, str] = {
    ENTORNOS["principal"].base_hive: "Warehouse de MediCitas: hechos y dimensiones en Parquet (interno; consumir por bi)",
    ENTORNOS["perf"].base_hive: "Warehouse aislado para el experimento de rendimiento (datos sintéticos)",
    BASE_BI: "Vistas de consumo para Superset e indicadores, detrás de la compuerta de publicación",
}


def crear() -> None:
    for base, comentario in BASES.items():
        ubicacion = uri(f"{RAIZ_WAREHOUSE}/{base}.db")
        thrift.ejecutar(f"CREATE DATABASE IF NOT EXISTS {base} COMMENT '{comentario}' LOCATION '{ubicacion}'")
        print(f"catalogo: base {base} lista en {ubicacion}")
