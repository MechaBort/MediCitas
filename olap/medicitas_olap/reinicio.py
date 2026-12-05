"""Reinicio de la capa analítica principal, sin tocar el OLTP (Etapa 10: scripts/etapa2/control.sh).

Deja el warehouse como recién levantado: borra las bases wh y bi del metastore (son externas: DROP solo quita los
metadatos), borra sus carpetas y las del crudo y el staging principales, vacía ctl y recrea el catálogo. Después, la
próxima corrida del DAG en modo inicial vuelve a cargar todo desde el OLTP.

Para qué: el conjunto de control necesita partir de un estado conocido, y repetirlo no debe exigir bajar la pila ni
borrar los volúmenes (eso también borraría el OLTP, Airflow y Superset).

Qué no toca: el entorno perf (sus carpetas y su base); pero ctl es uno solo, así que sus lotes y publicaciones también
se vacían y habría que regenerarlo. Toma el candado del ETL: no corre en medio de una carga.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from medicitas_olap import catalogo, thrift
from medicitas_olap.bloqueo import exclusion_etl
from medicitas_olap.config import ENTORNOS, RAIZ_WAREHOUSE
from medicitas_olap.ctl import Control

TABLAS_CTL = ("metrica_tarea", "ejecucion", "publicacion_particion", "publicacion", "lote", "checkpoint")


def reiniciar(control: Control) -> list[str]:
    """Reinicia el entorno principal. Devuelve las carpetas borradas."""
    entorno = ENTORNOS["principal"]
    borradas = []
    with exclusion_etl(control):
        for base in (entorno.base_bi, entorno.base_hive):  # primero las vistas, que dependen de las tablas
            thrift.ejecutar(f"DROP DATABASE IF EXISTS {base} CASCADE")
        for carpeta in (entorno.raw, entorno.staging, f"{RAIZ_WAREHOUSE}/{entorno.base_hive}.db",
                        f"{RAIZ_WAREHOUSE}/{entorno.base_bi}.db"):
            if Path(carpeta).exists():
                shutil.rmtree(carpeta)
                borradas.append(carpeta)
        with control.conectar() as conexion:
            conexion.execute(f"TRUNCATE {', '.join(TABLAS_CTL)} RESTART IDENTITY")
    catalogo.crear("principal")
    print(f"reiniciar: borradas {borradas}; ctl vacía; catálogo recreado")
    return borradas
