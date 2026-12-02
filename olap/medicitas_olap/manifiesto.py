"""Manifiesto de un lote crudo (E2-3: "identificador de lote, ventana o corte, esquema, cantidad de registros y estado
de finalización").

_MANIFIESTO.json se escribe AL FINAL, cuando todos los archivos ya están en su lugar, y de forma atómica (archivo
temporal + os.replace, que en un mismo sistema de archivos es todo o nada). Un directorio de lote sin manifiesto es
una escritura incompleta: nunca se considera un lote listo.

La validación vuelve a contar las filas y a calcular el SHA-256 de cada archivo: detecta archivos truncados,
alterados, faltantes o sobrantes antes de que el punto de control avance.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

NOMBRE = "_MANIFIESTO.json"


def escribir_atomico(dir_lote: Path, contenido: dict[str, Any]) -> Path:
    destino = dir_lote / NOMBRE
    temporal = dir_lote / f".{NOMBRE}.tmp"
    with open(temporal, "w", encoding="utf-8") as archivo:
        json.dump(contenido, archivo, ensure_ascii=False, indent=2, default=str)
        archivo.flush()
        os.fsync(archivo.fileno())
    os.replace(temporal, destino)
    return destino


def leer(dir_lote: Path) -> dict[str, Any]:
    with open(dir_lote / NOMBRE, encoding="utf-8") as archivo:
        return json.load(archivo)


def describir_archivo(ruta: Path) -> tuple[int, str]:
    """(filas, sha256) de un archivo JSON Lines comprimido con gzip."""
    sha = hashlib.sha256()
    with open(ruta, "rb") as crudo:
        for bloque in iter(lambda: crudo.read(1 << 20), b""):
            sha.update(bloque)
    with gzip.open(ruta, "rb") as texto:
        filas = sum(1 for linea in texto if linea.strip())
    return filas, sha.hexdigest()


def archivos_de_datos(dir_entidad: Path) -> list[Path]:
    """Archivos de datos que escribió Spark (ignora _SUCCESS y los .crc ocultos)."""
    return sorted(p for p in dir_entidad.glob("part-*") if p.is_file())


@dataclass
class ResultadoValidacion:
    errores: list[str] = field(default_factory=list)
    filas: dict[str, int] = field(default_factory=dict)

    @property
    def valido(self) -> bool:
        return not self.errores


def validar(dir_lote: Path) -> ResultadoValidacion:
    resultado = ResultadoValidacion()
    if not (dir_lote / NOMBRE).is_file():
        resultado.errores.append(f"{dir_lote} no tiene {NOMBRE}: escritura incompleta")
        return resultado
    manifiesto = leer(dir_lote)
    if manifiesto.get("estado") != "COMPLETO":
        resultado.errores.append(f"estado del manifiesto: {manifiesto.get('estado')!r}")
    for entidad, datos in manifiesto.get("entidades", {}).items():
        declarados = {a["ruta"]: a for a in datos["archivos"]}
        presentes = {str(p.relative_to(dir_lote)) for p in archivos_de_datos(dir_lote / entidad)}
        for sobrante in sorted(presentes - declarados.keys()):
            resultado.errores.append(f"{sobrante}: archivo no declarado en el manifiesto")
        total = 0
        for ruta, archivo in declarados.items():
            if ruta not in presentes:
                resultado.errores.append(f"{ruta}: falta el archivo")
                continue
            filas, sha = describir_archivo(dir_lote / ruta)
            if filas != archivo["filas"]:
                resultado.errores.append(f"{ruta}: {filas} filas, el manifiesto dice {archivo['filas']}")
            if sha != archivo["sha256"]:
                resultado.errores.append(f"{ruta}: el SHA-256 no coincide (archivo alterado)")
            total += filas
        if total != datos["filas"]:
            resultado.errores.append(f"{entidad}: {total} filas en total, el manifiesto dice {datos['filas']}")
        resultado.filas[entidad] = total
    return resultado
