"""Recuperación de una publicación interrumpida (Etapa 8, CA4). Es la primera tarea de cada corrida del DAG.

Mira la publicación en curso (como mucho hay una) y decide con la bitácora de ctl:
  - ninguna en curso: NADA;
  - PREPARANDO o PREPARADA: todavía no tocó el warehouse. Se borra su staging y queda FALLIDA (DESCARTADA). Sus
    lotes siguen pendientes y la corrida los vuelve a transformar;
  - PUBLICANDO con todo su staging en su lugar: se termina el cambio (roll-forward), repitiendo los pasos que
    faltan. Cada paso es idempotente, así que repetir uno ya hecho no cambia nada (COMPLETADA);
  - PUBLICANDO con el staging dañado (falta una carpeta que todavía no se movió, o una ya movida): no se puede
    terminar. Se vuelve cada partición aplicada a su ubicacion_anterior, se abre la compuerta y queda REVERTIDA. Sus
    lotes siguen pendientes.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Literal

from medicitas_olap import publicacion
from medicitas_olap.bloqueo import exclusion_etl
from medicitas_olap.config import Entorno, nombre_publicacion
from medicitas_olap.ctl import Control

Resultado = Literal["NADA", "COMPLETADA", "REVERTIDA", "DESCARTADA"]


def recuperar(control: Control, entorno: Entorno) -> Resultado:
    with exclusion_etl(control):
        datos = control.publicacion_en_curso()
        if datos is None:
            return "NADA"
        pub = datos["publicacion_id"]
        if datos["estado"] in ("PREPARANDO", "PREPARADA"):
            publicacion.descartar(control, entorno, pub)
            print(f"recuperar: publicación {pub} DESCARTADA (no había tocado el warehouse)")
            return "DESCARTADA"
        if staging_integro(control, entorno, pub):
            publicacion.bloquear_vistas(entorno, pub)  # por si la caída fue antes de cerrar la compuerta
            publicacion.aplicar_particiones(control, entorno, pub)
            publicacion.verificar_y_abrir(control, entorno, pub)
            print(f"recuperar: publicación {pub} COMPLETADA (roll-forward)")
            return "COMPLETADA"
        revertir(control, entorno, pub)
        print(f"recuperar: publicación {pub} REVERTIDA (staging dañado)")
        return "REVERTIDA"


def staging_integro(control: Control, entorno: Entorno, pub: int) -> bool:
    """Cada partición está donde su estado dice: en staging si sigue PENDIENTE y en su versión si ya se movió."""
    for parte in control.particiones(pub):
        if parte["estado"] == "PENDIENTE":
            carpeta = Path(entorno.ruta_staging(pub, parte["tabla"], parte["particion"]))
        else:
            carpeta = Path(parte["ubicacion_nueva"])
        if not carpeta.is_dir():
            return False
    return True


def revertir(control: Control, entorno: Entorno, pub: int) -> None:
    """Vuelve el metastore a lo que había antes, borra lo movido y el staging, abre la compuerta y marca REVERTIDA."""
    publicacion.bloquear_vistas(entorno, pub)
    for parte in control.particiones(pub):
        if parte["estado"] in ("APLICADA", "VERIFICADA"):
            publicacion.apuntar(entorno, parte["tabla"], parte["particion"], parte["ubicacion_anterior"])
        if parte["estado"] != "PENDIENTE":
            shutil.rmtree(parte["ubicacion_nueva"], ignore_errors=True)  # ya nadie la referencia
    shutil.rmtree(Path(entorno.staging) / nombre_publicacion(pub), ignore_errors=True)
    publicacion.abrir_vistas(entorno)
    control.estado_publicacion(pub, "REVERTIDA")
