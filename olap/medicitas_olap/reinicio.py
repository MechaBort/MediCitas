"""Reinicio de la capa analítica principal, sin tocar el OLTP (Etapa 10: scripts/etapa2/control.sh).

Deja el warehouse como recién levantado: borra las bases wh y bi del metastore (son externas: DROP solo quita los
metadatos), borra sus carpetas y las del crudo y el staging principales, vacía ctl y recrea el catálogo. Después, la
próxima corrida del DAG en modo inicial vuelve a cargar todo desde el OLTP.

Para qué: el conjunto de control necesita partir de un estado conocido, y repetirlo no debe exigir bajar la pila ni
borrar los volúmenes (eso también borraría el OLTP, Airflow y Superset).

Qué no toca: el entorno perf (sus carpetas y su base); pero ctl es uno solo, así que sus lotes y publicaciones también
se vacían y habría que regenerarlo. Toma el candado del ETL: no corre en medio de una carga.

reiniciar_perf hace lo mismo con el entorno perf (scripts/etapa2/rendimiento.sh, antes de generar), pero de ctl borra
solo los lotes "perf" y las publicaciones de wh_perf: el warehouse principal sigue intacto. Sin él, una corrida con
otros parámetros (la rápida de probar.sh) dejaba en dim_profesional profesionales con la clínica de esa corrida, y la
siguiente mandaba a cuarentena (CLINICA_INCONSISTENTE) las citas de esos profesionales.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from medicitas_olap import catalogo, thrift
from medicitas_olap.bloqueo import exclusion_etl
from medicitas_olap.config import ENTORNOS, RAIZ_WAREHOUSE, Entorno
from medicitas_olap.ctl import Control

TABLAS_CTL = ("metrica_tarea", "ejecucion", "publicacion_particion", "publicacion", "lote", "checkpoint")


def _borrar(entorno: Entorno) -> list[str]:
    """Borra las bases del entorno en el metastore y sus carpetas (crudo, staging, wh y bi). Devuelve las borradas."""
    for base in (entorno.base_bi, entorno.base_hive):  # primero las vistas, que dependen de las tablas
        thrift.ejecutar(f"DROP DATABASE IF EXISTS {base} CASCADE")
    borradas = []
    for carpeta in (entorno.raw, entorno.staging, f"{RAIZ_WAREHOUSE}/{entorno.base_hive}.db",
                    f"{RAIZ_WAREHOUSE}/{entorno.base_bi}.db"):
        if Path(carpeta).exists():
            shutil.rmtree(carpeta)
            borradas.append(carpeta)
    return borradas


def reiniciar(control: Control) -> list[str]:
    """Reinicia el entorno principal. Devuelve las carpetas borradas."""
    with exclusion_etl(control):
        borradas = _borrar(ENTORNOS["principal"])
        with control.conectar() as conexion:
            conexion.execute(f"TRUNCATE {', '.join(TABLAS_CTL)} RESTART IDENTITY")
    catalogo.crear("principal")
    print(f"reiniciar: borradas {borradas}; ctl vacía; catálogo recreado")
    return borradas


def reiniciar_perf(control: Control) -> list[str]:
    """Reinicia el entorno perf sin tocar el principal. Devuelve las carpetas borradas."""
    entorno = ENTORNOS["perf"]
    with exclusion_etl(control):
        borradas = _borrar(entorno)
        olvidados = control.olvidar_entorno(f"{entorno.dir_base}/", ("perf",))
    catalogo.crear("perf")
    print(f"reiniciar: entorno perf; borradas {borradas}; de ctl, {len(olvidados['lotes'])} lotes y "
          f"{len(olvidados['publicaciones'])} publicaciones; catálogo recreado")
    return borradas
