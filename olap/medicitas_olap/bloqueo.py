"""Exclusión entre corridas del ETL (E2-6: "evitar ejecuciones solapadas que corrompan la carga").

Airflow ya limita el DAG a una corrida activa (max_active_runs=1), pero un job también puede lanzarse a mano o
desde las pruebas. Este bloqueo vale para todos: es un bloqueo advisory de PostgreSQL en la base de control.

Se toma con pg_try_advisory_lock (no espera: si otro proceso lo tiene, falla de inmediato) y pertenece a la SESIÓN:
si el proceso muere, PostgreSQL cierra la conexión y lo libera solo. Nunca queda un bloqueo huérfano, como pasaría
con un archivo de bloqueo en el volumen.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg

from medicitas_olap.ctl import Control


class EjecucionSolapada(RuntimeError):
    """Otra corrida del ETL tiene el bloqueo."""


@contextmanager
def exclusion_etl(control: Control, nombre: str = "etl") -> Iterator[int]:
    """Mantiene el bloqueo mientras dura el bloque. Devuelve el pid de la sesión que lo tiene."""
    clave = f"{control.esquema}:{nombre}"
    conexion = psycopg.connect(control.dsn, autocommit=True)
    try:
        if not conexion.execute("SELECT pg_try_advisory_lock(hashtext(%s))", (clave,)).fetchone()[0]:
            raise EjecucionSolapada(f"otra corrida del ETL tiene el bloqueo '{clave}'")
        yield conexion.info.backend_pid
    finally:
        conexion.close()  # cerrar la sesión libera el bloqueo
