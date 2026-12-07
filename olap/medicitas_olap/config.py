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
    base_bi: str = "bi"  # vistas de consumo sobre base_hive, detrás de la compuerta de publicación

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

    def ruta_staging(self, publicacion: int, tabla: str, particion: str = "") -> str:
        """Dónde escribe la transformación: staging/p000017/<tabla>[/<particion>]."""
        return "/".join([self.staging, nombre_publicacion(publicacion), tabla, *([particion] if particion else [])])

    def ruta_publicada(self, publicacion: int, tabla: str, particion: str = "") -> str:
        """Dónde queda al publicar: warehouse/<base>.db/<tabla>[/<particion>]/v000017. Cada versión es una carpeta
        nueva e inmutable; la tabla o la partición pasan a apuntar a ella."""
        return "/".join([self.dir_base, tabla, *([particion] if particion else []), nombre_version(publicacion)])


ENTORNOS: dict[str, Entorno] = {
    "principal": Entorno("principal", "wh", RAIZ_DATOS),
    "perf": Entorno("perf", "wh_perf", f"{RAIZ_DATOS}/perf", "bi_perf"),
}

# Base de solo vistas del warehouse principal: lo único que leen Superset y los indicadores (detrás de la compuerta).
BASE_BI = ENTORNOS["principal"].base_bi


def nombre_publicacion(publicacion: int) -> str:
    """Carpeta de staging de una publicación. Sin '=' ni '_' o '.' al inicio, para que Spark no la tome por una
    partición ni la ignore."""
    return f"p{publicacion:06d}"


def nombre_version(publicacion: int) -> str:
    """Carpeta de una versión publicada, con las mismas reglas que nombre_publicacion."""
    return f"v{publicacion:06d}"


def uri(ruta: str) -> str:
    """Ubicación explícita con esquema file:. Sin el esquema, Hive la resolvería contra su propio sistema de archivos."""
    return ruta if ruta.startswith("file:") else f"file:{ruta}"
