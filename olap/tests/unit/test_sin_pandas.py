"""Etapa 6: la transformación corre en Spark (E2-5). Análisis estático del código de transformacion/."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import medicitas_olap.transformacion as transformacion

# Lo que sacaría los datos de Spark o recorrería filas en Python.
PROHIBIDOS = {"toPandas", "pandas_udf", "udf", "rdd", "foreach", "foreachPartition", "iterrows", "toLocalIterator"}


def hallazgos(ruta: Path) -> list[str]:
    arbol = ast.parse(ruta.read_text(encoding="utf-8"), filename=str(ruta))
    encontrados = []
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            modulos = [alias.name for alias in nodo.names]
        elif isinstance(nodo, ast.ImportFrom):
            modulos = [nodo.module or ""] + [alias.name for alias in nodo.names]
        else:
            modulos = []
        encontrados += [f"{ruta.name}:{nodo.lineno} importa {m}" for m in modulos if m.split(".")[0] == "pandas"]
        nombre = nodo.attr if isinstance(nodo, ast.Attribute) else nodo.id if isinstance(nodo, ast.Name) else None
        if nombre in PROHIBIDOS:
            encontrados.append(f"{ruta.name}:{nodo.lineno} usa {nombre}")
    return encontrados


@pytest.mark.req("E2-5")
def test_sin_pandas():
    """transformacion/ no importa pandas ni usa toPandas, UDF, RDD o recorridos por fila."""
    archivos = sorted(Path(transformacion.__file__).parent.glob("*.py"))
    assert {"validacion.py", "hechos.py", "fusion.py", "ejecutar.py"} <= {a.name for a in archivos}
    assert [h for archivo in archivos for h in hallazgos(archivo)] == []
