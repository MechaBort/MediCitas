"""Indicadores del enunciado (Etapa 10, E2-9) en Spark SQL sobre bi.v_citas, por el Thrift Server.

Cada indicador es un archivo de sql/indicadores/ con parámetros nombrados (:clinica_codigo, :desde, :hasta y
:desglose). Aquí se convierten al formato de PyHive (%(nombre)s), que escapa cada valor: nunca se pega texto del
usuario dentro del SQL. El desglose no puede ser un parámetro de identificador (no se parametriza un nombre de
columna), así que las consultas eligen la columna con CASE :desglose.

Lo calcula el Thrift Server, el mismo que consulta Superset: el resultado es el que ve el tablero.
Detalle de cada fórmula y de los nulos en docs/etapa2/indicadores.md.
"""

from __future__ import annotations

import contextlib
import re
from functools import cache
from importlib import resources
from typing import Any

from medicitas_olap import thrift
from medicitas_olap.config import ENTORNOS

NOMBRES = ("estados", "ausentismo", "cancelacion", "anticipacion")
DESGLOSES = ("ninguno", "profesional", "servicio")
_MES = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_PARAMETRO = re.compile(r":([a-z_]+)\b")


@cache
def consulta(nombre: str) -> str:
    """El SQL del indicador, sin comentarios (los comentarios tienen dos puntos que no son parámetros)."""
    if nombre not in NOMBRES:
        raise ValueError(f"indicador desconocido: {nombre!r} (use {', '.join(NOMBRES)})")
    texto = (resources.files("medicitas_olap") / "sql" / "indicadores" / f"{nombre}.sql").read_text(encoding="utf-8")
    return "\n".join(linea for linea in texto.splitlines() if not linea.lstrip().startswith("--")).strip()


def sql(nombre: str, entorno: str = "principal") -> str:
    """El SQL listo para PyHive: la base bi del entorno y los parámetros en formato %(nombre)s."""
    return _PARAMETRO.sub(r"%(\1)s", consulta(nombre).replace("${bi}", ENTORNOS[entorno].base_bi))


def calcular(
    nombre: str,
    clinica_codigo: str,
    desde: str,
    hasta: str,
    desglose: str = "ninguno",
    entorno: str = "principal",
) -> list[dict[str, Any]]:
    """Las filas del indicador, como diccionarios: mes_atencion, grupo, grupo_nombre y valor (o estado y citas).

    desde y hasta son meses YYYY-MM, inclusivos. Un grupo sin citas no aparece; un valor None es "sin datos" (el
    denominador era 0).
    """
    if desglose not in DESGLOSES:
        raise ValueError(f"desglose inválido: {desglose!r} (use {', '.join(DESGLOSES)})")
    for mes in (desde, hasta):
        if not _MES.match(mes):
            raise ValueError(f"mes inválido: {mes!r} (use YYYY-MM)")
    texto = sql(nombre, entorno)  # un indicador desconocido falla aquí, antes de abrir la sesión
    parametros = {"clinica_codigo": clinica_codigo, "desde": desde, "hasta": hasta, "desglose": desglose}
    with contextlib.closing(thrift.conectar()) as conexion, contextlib.closing(conexion.cursor()) as cursor:
        cursor.execute(texto, parametros)
        columnas = [descripcion[0].split(".")[-1] for descripcion in cursor.description]
        return [dict(zip(columnas, fila)) for fila in cursor.fetchall()]
