"""Matriz requisito–prueba–evidencia de la Etapa 2, generada desde los resultados de las pruebas (nunca a mano).

Entradas:
  - el JSON que escribe tests/conftest.py (variable MEDICITAS_RESULTADOS) con cada prueba de pytest, sus códigos
    @pytest.mark.req(...) y su resultado;
  - opcional (--scripts), el JSON que escribe scripts/etapa2/probar.sh con las verificaciones en shell (reinicio,
    red de Superset, regresión de la Etapa 1, experimento). Cada una trae además "evidencia": su registro.
Salida: tabla Markdown entre las marcas <!-- matriz:inicio --> y <!-- matriz:fin --> del documento indicado. Solo usa
la biblioteca estándar: corre también en el host.

Una prueba saltada no cuenta como falla, pero tampoco como evidencia: un requisito con todas sus pruebas saltadas
nunca queda en verde.

Uso: python3 olap/tests/herramientas/matriz.py resultados.json [--scripts resultados-scripts.json] \
        --write docs/etapa2/matriz-trazabilidad.md --evidencia evidencias/junit-olap.xml
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

REQUISITOS: dict[str, str] = {
    "E2-1": "Datos de origen: esquema de extracción, versión monotónica por cita, sin borrado físico",
    "E2-2": "Selección incremental y punto de control sin huecos ni empates",
    "E2-3": "Lotes crudos recuperables con manifiesto",
    "E2-4": "Carga inicial e incremental con corte definido",
    "E2-5": "Transformaciones PySpark: esquema explícito, validación, zonas horarias, deduplicación, cuarentena",
    "E2-6": "DAG de Airflow: tareas, reintentos, parámetros, sin solapes, métricas por ejecución",
    "E2-7": "Warehouse: estrella en Parquet catalogada en Hive Metastore",
    "E2-8": "Actualizaciones idempotentes y publicación recuperable por particiones",
    "E2-9": "Cuatro indicadores en Spark SQL y dashboard en Superset",
    "E2-10": "Aislamiento por clínica y privacidad",
    "E2-11": "Ejecución local reproducible con un solo comando",
    "E2-12": "Optimización medida",
    "CA1": "Instalación limpia y persistencia tras reiniciar",
    "CA2": "Recorrido real desde la API hasta el warehouse",
    "CA3": "Repetición: duplicados y el mismo lote dos veces no cambian el resultado",
    "CA4": "Recuperación ante fallas de extracción, tarea y publicación",
    "CA5": "Calidad y orden: cuarentena con motivo, versión vieja no revierte",
    "CA6": "Conciliación de los indicadores con el conjunto de control",
    "CA7": "Aislamiento entre clínicas en Superset",
    "CA8": "Regresión de la Etapa 1 y medición reproducible",
    "SCD2": "Dimensión profesional SCD tipo 2 (módulo de grupos de tres)",
}
SIMBOLO = {"passed": "✅", "failed": "❌", "skipped": "⏭️", "no ejecutada": "—"}
SIN_EJECUTAR = ("skipped", "no ejecutada")


def resumen(casos: list[dict]) -> str:
    """'pasan/ejecutadas ✅' (más '· k ⏭️' si alguna se saltó), ❌ si alguna falló, o solo ⏭️ si ninguna corrió."""
    pasan = sum(1 for c in casos if c["resultado"] == "passed")
    saltadas = sum(1 for c in casos if c["resultado"] in SIN_EJECUTAR)
    ejecutadas = len(casos) - saltadas
    if ejecutadas == 0:
        return f"{saltadas} ⏭️ sin ejecutar"
    texto = f"{pasan}/{ejecutadas} {'✅' if pasan == ejecutadas else '❌'}"
    return f"{texto} · {saltadas} ⏭️" if saltadas else texto


def _archivo(prueba: str) -> str:
    return prueba.split("::")[0].removeprefix("tests/")


def generar(pruebas: list[dict], evidencia: str) -> str:
    por_requisito: dict[str, list[dict]] = defaultdict(list)
    for prueba in pruebas:
        for codigo in prueba["codigos"]:
            por_requisito[codigo].append(prueba)

    lineas = [
        "| Requisito | Qué exige | Pruebas | Resultado | Evidencia |",
        "|---|---|---|---|---|",
    ]
    for codigo, descripcion in REQUISITOS.items():
        casos = por_requisito.get(codigo, [])
        if casos:
            archivos = sorted({_archivo(c["prueba"]) for c in casos})
            prueba_txt = f"{len(casos)} en " + ", ".join(f"`{a}`" for a in archivos)
            enlaces = [f"[JUnit]({evidencia})"] if any("evidencia" not in c for c in casos) else []
            enlaces += [
                f"[{Path(c['evidencia']).name}]({c['evidencia']})"
                for c in sorted(casos, key=lambda c: c["prueba"])
                if "evidencia" in c
            ]
            resultado, evid = resumen(casos), " · ".join(enlaces)
        else:
            resultado, prueba_txt, evid = "pendiente", "—", "—"
        lineas.append(f"| {codigo} | {descripcion} | {prueba_txt} | {resultado} | {evid} |")

    desconocidos = sorted(set(por_requisito) - set(REQUISITOS))
    sin_prueba = [c for c in REQUISITOS if c not in por_requisito]
    lineas += ["", f"**Requisitos sin prueba todavía:** {', '.join(sin_prueba) or 'ninguno'}."]
    if desconocidos:
        lineas.append(f"**Códigos desconocidos en las pruebas (revisar):** {', '.join(desconocidos)}.")

    lineas += ["", "### Detalle por prueba", "", "| Prueba | Requisitos | Resultado | Qué verifica |", "|---|---|---|---|"]
    for prueba in sorted(pruebas, key=lambda p: p["prueba"]):
        nombre = prueba["prueba"].removeprefix("tests/")
        lineas.append(
            f"| `{nombre}` | {', '.join(prueba['codigos']) or '—'} | {SIMBOLO.get(prueba['resultado'], prueba['resultado'])} "
            f"| {prueba['descripcion']} |"
        )
    return "\n".join(lineas)


def escribir(destino: Path, bloque: str) -> None:
    inicio, fin = "<!-- matriz:inicio -->", "<!-- matriz:fin -->"
    texto = destino.read_text(encoding="utf-8")
    antes, resto = texto.split(inicio, 1)
    _, despues = resto.split(fin, 1)
    destino.write_text(f"{antes}{inicio}\n{bloque}\n{fin}{despues}", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("resultados", type=Path)
    parser.add_argument("--scripts", type=Path, help="JSON de probar.sh con las verificaciones en shell")
    parser.add_argument("--write", type=Path, help="Documento con las marcas matriz:inicio/fin a reemplazar")
    parser.add_argument("--evidencia", default="evidencias/junit-olap.xml", help="Ruta del reporte JUnit (relativa al documento)")
    args = parser.parse_args()
    pruebas = json.loads(args.resultados.read_text(encoding="utf-8"))
    if args.scripts:
        pruebas += json.loads(args.scripts.read_text(encoding="utf-8"))
    bloque = generar(pruebas, args.evidencia)
    if args.write:
        escribir(args.write, bloque)
        print(f"matriz escrita en {args.write}")
    else:
        print(bloque)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
