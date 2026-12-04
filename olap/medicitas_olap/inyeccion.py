"""Inyección de lotes crudos que no salen del OLTP (pendiente de la Etapa 4, hecho en la Etapa 6).

Sirve para lo que el OLTP no puede producir: el conjunto de control con anomalías (líneas mal formadas, versiones
viejas, conflictos), los datos sintéticos de rendimiento y las demostraciones de la defensa (repetir un lote).

Un directorio con <entidad>.jsonl (citas, clinicas, profesionales, servicios; los que falten quedan vacíos) se
convierte en un lote igual a uno extraído: raw/loteNNNNNN/<entidad>/part-00000.json.gz con su manifiesto. Las líneas
se copian tal cual, sin interpretarlas: una línea rota llega rota a la transformación, que la manda a cuarentena.

El lote pasa por la misma validación (manifiesto y paso a LISTO), pero los modos "inyeccion" y "perf" no son una
ventana del OLTP: no mueven el punto de control.
"""

from __future__ import annotations

import gzip
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from medicitas_olap import manifiesto
from medicitas_olap.bloqueo import exclusion_etl
from medicitas_olap.ctl import Control
from medicitas_olap.esquemas import ENTIDADES, FORMATO_TIMESTAMP, VERSION_ESQUEMA
from medicitas_olap.extraccion import nombre_lote, validar_lote_crudo

MODOS = ("inyeccion", "perf")


def inyectar_lote(dir_jsonl: Path | str, control: Control, run_id: str, raiz_raw: Path | str,
                  modo: str = "inyeccion") -> int:
    """Crea un lote LISTO a partir de archivos JSON Lines. Devuelve el lote_id."""
    if modo not in MODOS:
        raise ValueError(f"modo de inyección inválido: {modo!r} (use {' o '.join(MODOS)})")
    origen, raiz_raw = Path(dir_jsonl), Path(raiz_raw)
    if not (origen / "citas.jsonl").is_file():
        raise FileNotFoundError(f"{origen} no tiene citas.jsonl")
    with exclusion_etl(control):
        lote_id, desde = control.crear_lote(modo, run_id)
        temporal = raiz_raw / "_tmp" / f"{nombre_lote(lote_id)}-{uuid.uuid4().hex[:8]}"
        entidades: dict[str, dict] = {}
        for entidad in ENTIDADES:
            carpeta = temporal / entidad
            carpeta.mkdir(parents=True)
            destino = carpeta / "part-00000.json.gz"
            fuente = origen / f"{entidad}.jsonl"
            with gzip.open(destino, "wb") as salida:
                if fuente.is_file():
                    with open(fuente, "rb") as entrada:
                        shutil.copyfileobj(entrada, salida)
            filas, sha = manifiesto.describir_archivo(destino)
            entidades[entidad] = {
                "vista": ENTIDADES[entidad][0],
                "filas": filas,
                "archivos": [{"ruta": f"{entidad}/{destino.name}", "filas": filas, "sha256": sha}],
                "origen": str(fuente) if fuente.is_file() else None,
            }
        final = raiz_raw / nombre_lote(lote_id)
        os.rename(temporal, final)
        manifiesto.escribir_atomico(final, {
            "lote_id": lote_id,
            "modo": modo,
            "ventana": None,  # no sale del OLTP
            "corte_en": None,
            "esquema_version": VERSION_ESQUEMA,
            "formato": {"tipo": "jsonl", "compresion": "gzip", "timestamp": FORMATO_TIMESTAMP},
            "entidades": entidades,
            "estado": "COMPLETO",
            "run_id": run_id,
            "generado_en": datetime.now(timezone.utc).isoformat(),
        })
        filas = {entidad: datos["filas"] for entidad, datos in entidades.items()}
        control.cerrar_lote(lote_id, desde, None, filas, str(final))
        validar_lote_crudo(control, run_id, lote_id)
    print(f"inyeccion: lote {lote_id} ({modo}) desde {origen}: {filas}")
    return lote_id
