"""Publicación MÍNIMA y TEMPORAL (Etapa 6): lleva al warehouse una publicación PREPARADA por la transformación.

Solo existe para la carga inicial de la Etapa 6. La Etapa 8 la reemplaza por el protocolo completo: validación del
staging, compuerta en las vistas bi, invalidación de la caché de Superset, drenaje, bitácora por paso, recuperación
y meta_carga. Esta versión ya usa el mismo esquema de carpetas, para que la Etapa 8 cambie el protocolo y no las rutas:
  - cada partición (y cada tabla sin particiones) se renombra de staging/p000017/... a una carpeta de versión nueva,
    warehouse/<base>.db/<tabla>[/<partición>]/v000017 (os.rename: mismo volumen, es atómico);
  - después el metastore pasa a apuntar a esa carpeta (ALTER TABLE ... SET LOCATION), vía Thrift.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from medicitas_olap import thrift
from medicitas_olap.config import ENTORNOS, Entorno, nombre_publicacion, uri
from medicitas_olap.ctl import Control


class PublicacionNoPreparada(RuntimeError):
    """No hay una publicación PREPARADA para publicar."""


def publicar_minimo(control: Control, entorno: Entorno = ENTORNOS["principal"], publicacion: int | None = None) -> int:
    """Publica la publicación PREPARADA (o la indicada). Devuelve su id. Sin compuerta: es temporal."""
    datos = control.publicacion(publicacion) if publicacion else control.publicacion_en_curso()
    if datos is None or datos["estado"] != "PREPARADA":
        raise PublicacionNoPreparada(f"no hay una publicación PREPARADA ({datos and datos['estado']})")
    publicacion = datos["publicacion_id"]
    control.estado_publicacion(publicacion, "PUBLICANDO")
    for parte in control.particiones(publicacion):
        tabla, particion = parte["tabla"], parte["particion"]
        destino = Path(parte["ubicacion_nueva"])
        destino.parent.mkdir(parents=True, exist_ok=True)
        os.rename(entorno.ruta_staging(publicacion, tabla, particion), destino)
        control.marcar_particion(publicacion, tabla, particion, "MOVIDA")
        nombre = f"{entorno.base_hive}.{tabla}"
        ubicacion = uri(str(destino))
        if particion:
            columna, valor = particion.split("=", 1)
            especificacion = f"{columna}='{valor}'"
            thrift.ejecutar(f"ALTER TABLE {nombre} ADD IF NOT EXISTS PARTITION ({especificacion}) LOCATION '{ubicacion}'")
            thrift.ejecutar(f"ALTER TABLE {nombre} PARTITION ({especificacion}) SET LOCATION '{ubicacion}'")
        else:
            thrift.ejecutar(f"ALTER TABLE {nombre} SET LOCATION '{ubicacion}'")
        control.marcar_particion(publicacion, tabla, particion, "APLICADA")
    control.marcar_lotes_aplicados(publicacion)
    control.estado_publicacion(publicacion, "COMPLETADA")
    shutil.rmtree(Path(entorno.staging) / nombre_publicacion(publicacion), ignore_errors=True)
    print(f"publicar: publicación {publicacion} COMPLETADA (mínima, sin compuerta)")
    return publicacion
