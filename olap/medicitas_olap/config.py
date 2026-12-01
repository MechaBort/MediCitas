"""Rutas y bases del warehouse.

Todos los contenedores montan el volumen compartido en la MISMA ruta (/data/medicitas): una ubicación
guardada en el metastore por un job de Airflow tiene que significar lo mismo para el Thrift Server.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

RAIZ_DATOS = os.environ.get("MEDICITAS_RAIZ_DATOS", "/data/medicitas")
RAIZ_WAREHOUSE = f"{RAIZ_DATOS}/warehouse"


@dataclass(frozen=True)
class Entorno:
    """Un juego de rutas y una base Hive.

    "principal" es el warehouse real. "perf" está aislado para el experimento de rendimiento, y así
    sus datos sintéticos no contaminan los tableros.
    """

    nombre: str
    base_hive: str
    raiz: str

    @property
    def raw(self) -> str:
        return f"{self.raiz}/raw"

    @property
    def staging(self) -> str:
        return f"{self.raiz}/staging"

    @property
    def dir_base(self) -> str:
        """Directorio de la base Hive dentro del warehouse."""
        return f"{RAIZ_WAREHOUSE}/{self.base_hive}.db"


ENTORNOS: dict[str, Entorno] = {
    "principal": Entorno("principal", "wh", RAIZ_DATOS),
    "perf": Entorno("perf", "wh_perf", f"{RAIZ_DATOS}/perf"),
}

# Base de solo vistas: lo único que leen Superset y los indicadores (detrás de la compuerta de publicación).
BASE_BI = "bi"


def uri(ruta: str) -> str:
    """Ubicación explícita con esquema file:. Sin el esquema, Hive la resolvería contra su propio sistema de archivos."""
    return ruta if ruta.startswith("file:") else f"file:{ruta}"
