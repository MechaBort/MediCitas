"""Experimento de optimización medida: poda de particiones en Spark SQL sobre wh_perf (Etapa 12, E2-12, CA8, R6).

Compara dos variantes equivalentes del indicador a) (citas por estado y mes local) sobre un rango de 3 meses:
  - Variante A (sin poda): filtra solo por `fecha_atencion BETWEEN DATE '…' AND DATE '…'`.
    Spark no puede podar la columna de partición `mes_atencion` (`PartitionFilters: []`) y escanea las 36 particiones.
  - Variante B (con poda): añade `mes_atencion BETWEEN '…' AND '…'`.
    Spark aplica `PartitionFilters` sobre `mes_atencion` y lee únicamente las 3 particiones del trimestre.

Condiciones controladas:
  - Una sesión Spark independiente por variante (evita contaminación de caché/JIT entre A y B).
  - `CLEAR CACHE` antes de cada ejecución.
  - Mismas filas, mismo hardware y verificación obligatoria de equivalencia por hash SHA-256 del resultado ordenado.
"""

from __future__ import annotations

import argparse
import calendar
import csv
import hashlib
import json
import statistics
import time
from pathlib import Path


def _rango_fechas(desde: str, hasta: str) -> tuple[str, str]:
    a1, m1 = (int(x) for x in desde.split("-"))
    a2, m2 = (int(x) for x in hasta.split("-"))
    ultimo_dia = calendar.monthrange(a2, m2)[1]
    return f"{a1:04d}-{m1:02d}-01", f"{a2:04d}-{m2:02d}-{ultimo_dia:02d}"


def construir_sql(
    variante: str,
    *,
    tabla: str = "bi_perf.v_citas",
    clinica: str = "PERF-01",
    desde: str = "2024-01",
    hasta: str = "2024-03",
) -> str:
    """Devuelve la consulta Spark SQL para la variante A (sin poda) o B (con poda por mes_atencion)."""
    if variante not in ("A", "B"):
        raise ValueError(f"variante inválida: {variante!r} (use 'A' o 'B')")
    fecha_desde, fecha_hasta = _rango_fechas(desde, hasta)
    poda = f"\n  AND mes_atencion BETWEEN '{desde}' AND '{hasta}'" if variante == "B" else ""
    return (
        f"SELECT mes_atencion, estado, count(*) AS citas\n"
        f"FROM {tabla}\n"
        f"WHERE clinica_codigo = '{clinica}'\n"
        f"  AND fecha_atencion BETWEEN DATE '{fecha_desde}' AND DATE '{fecha_hasta}'{poda}\n"
        f"GROUP BY mes_atencion, estado\n"
        f"ORDER BY mes_atencion, estado"
    )


def hash_filas(filas: list) -> str:
    """Hash SHA-256 determinista del resultado ordenado (mes_atencion, estado, citas)."""
    canonicas = sorted((str(f[0]), str(f[1]), int(f[2])) for f in filas)
    return hashlib.sha256(json.dumps(canonicas, ensure_ascii=False).encode("utf-8")).hexdigest()


def explicar(spark, sql: str) -> str:
    """Devuelve el plan formateado (`EXPLAIN FORMATTED`) de la consulta."""
    return spark.sql(f"EXPLAIN FORMATTED {sql}").collect()[0][0]


def _extraer_metricas_scan(df) -> dict[str, int]:
    """Recorre el plan físico ejecutado (desenvolviendo AQE/QueryStage) para leer numFiles, filesSize y particiones."""
    plan = df._jdf.queryExecution().executedPlan()
    num_files = 0
    files_size = 0
    num_partitions = 0
    visitados: set[int] = set()

    def _visitar(nodo) -> None:
        nonlocal num_files, files_size, num_partitions
        ident = System.identityHashCode(nodo) if System else id(nodo)
        if ident in visitados:
            return
        visitados.add(ident)

        nombre = nodo.nodeName()
        if nombre == "AdaptiveSparkPlan":
            _visitar(nodo.finalPhysicalPlan())
            return
        if "QueryStage" in nombre:
            _visitar(nodo.plan())
            return

        if "Scan" in nombre and "fact_cita" in str(nodo.toString()):
            metricas = nodo.metrics()
            for clave in ("numFiles", "filesSize", "numPartitions", "numOutputRows"):
                if metricas.contains(clave):
                    val = int(metricas.apply(clave).value())
                    if clave == "numFiles":
                        num_files += val
                    elif clave == "filesSize":
                        files_size += val
                    elif clave == "numPartitions":
                        num_partitions += val

        hijos = nodo.children()
        for i in range(hijos.size()):
            _visitar(hijos.apply(i))

    System = getattr(df._sc._jvm.java.lang, "System", None)
    _visitar(plan)
    return {
        "num_files": num_files,
        "files_size_bytes": files_size,
        "particiones_leidas": num_partitions,
    }


def ejecutar_variante(
    variante: str,
    *,
    tabla: str,
    clinica: str,
    desde: str,
    hasta: str,
    repeticiones: int,
    calentamiento: int,
    salida: Path,
) -> dict:
    """Ejecuta `calentamiento + repeticiones` corridas de la variante en una sesión Spark limpia."""
    from medicitas_olap import sesion

    salida.mkdir(parents=True, exist_ok=True)
    sql = construir_sql(variante, tabla=tabla, clinica=clinica, desde=desde, hasta=hasta)
    spark = sesion.crear_sesion(f"medicitas-bench-{variante}")
    try:
        plan_texto = explicar(spark, sql)
        (salida / f"plan_{variante}.txt").write_text(plan_texto, encoding="utf-8")

        csv_path = salida / "mediciones.csv"
        existe_csv = csv_path.is_file() and csv_path.stat().st_size > 0
        campos = [
            "variante",
            "corrida",
            "es_calentamiento",
            "tiempo_s",
            "filas_resultado",
            "num_files",
            "files_size_bytes",
            "particiones_leidas",
            "hash_resultado",
        ]

        tiempos_medidos: list[float] = []
        hash_final = ""
        filas_final: list[tuple[str, str, int]] = []
        scan_ultimo: dict[str, int] = {}

        with open(csv_path, "a", encoding="utf-8", newline="") as f_csv:
            writer = csv.DictWriter(f_csv, fieldnames=campos)
            if not existe_csv:
                writer.writeheader()

            total_corridas = calentamiento + repeticiones
            for i in range(1, total_corridas + 1):
                es_warm = i <= calentamiento
                spark.sql("CLEAR CACHE")
                t0 = time.perf_counter()
                df = spark.sql(sql)
                filas = df.collect()
                dt = time.perf_counter() - t0

                h = hash_filas(filas)
                scan = _extraer_metricas_scan(df)
                if hash_final:
                    assert h == hash_final, f"Hash cambió entre corridas de {variante}: {h} != {hash_final}"
                hash_final = h
                filas_final = sorted((str(r[0]), str(r[1]), int(r[2])) for r in filas)
                scan_ultimo = scan

                if not es_warm:
                    tiempos_medidos.append(dt)

                writer.writerow({
                    "variante": variante,
                    "corrida": i,
                    "es_calentamiento": str(es_warm).lower(),
                    "tiempo_s": f"{dt:.4f}",
                    "filas_resultado": len(filas),
                    "num_files": scan["num_files"],
                    "files_size_bytes": scan["files_size_bytes"],
                    "particiones_leidas": scan["particiones_leidas"],
                    "hash_resultado": h,
                })
                print(
                    f"bench [{variante}] corrida {i}/{total_corridas} "
                    f"({'calentamiento' if es_warm else 'medida'}): {dt:.4f}s | "
                    f"files={scan['num_files']} bytes={scan['files_size_bytes']} hash={h[:12]}"
                )

        resumen_v = {
            "variante": variante,
            "sql": sql,
            "calentamiento": calentamiento,
            "repeticiones": repeticiones,
            "tiempos_s": [round(t, 4) for t in tiempos_medidos],
            "media_s": round(statistics.mean(tiempos_medidos), 4),
            "desviacion_s": round(statistics.stdev(tiempos_medidos), 4) if len(tiempos_medidos) > 1 else 0.0,
            "min_s": round(min(tiempos_medidos), 4),
            "max_s": round(max(tiempos_medidos), 4),
            "hash_resultado": hash_final,
            "filas_resultado": filas_final,
            "scan": scan_ultimo,
        }
        (salida / f"resultado_{variante}.json").write_text(
            json.dumps(resumen_v, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return resumen_v
    finally:
        spark.stop()


def comparar(salida: Path) -> dict:
    """Verifica equivalencia exacta de resultados entre A y B y genera resumen.json."""
    res_a = json.loads((salida / "resultado_A.json").read_text(encoding="utf-8"))
    res_b = json.loads((salida / "resultado_B.json").read_text(encoding="utf-8"))

    equivalentes = res_a["hash_resultado"] == res_b["hash_resultado"]
    if not equivalentes:
        raise RuntimeError(
            f"Optimización inválida: hash_A={res_a['hash_resultado']} != hash_B={res_b['hash_resultado']}"
        )

    speedup = round(res_a["media_s"] / res_b["media_s"], 2) if res_b["media_s"] > 0 else 0.0
    reduccion_pct = round((1.0 - res_b["media_s"] / res_a["media_s"]) * 100.0, 2) if res_a["media_s"] > 0 else 0.0

    resumen = {
        "resultados_equivalentes": equivalentes,
        "hash_resultado": res_a["hash_resultado"],
        "A": res_a,
        "B": res_b,
        "speedup": speedup,
        "reduccion_tiempo_pct": reduccion_pct,
    }
    (salida / "resumen.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"bench [comparacion]: equivalentes={equivalentes} | "
        f"A={res_a['media_s']}s (±{res_a['desviacion_s']}s) vs "
        f"B={res_b['media_s']}s (±{res_b['desviacion_s']}s) | "
        f"speedup={speedup}x ({reduccion_pct}% menos tiempo)"
    )
    return resumen


def main() -> None:
    parser = argparse.ArgumentParser(description="Experimento de poda de particiones en Spark SQL (Etapa 12).")
    parser.add_argument("--variante", choices=("A", "B"))
    parser.add_argument("--comparar", action="store_true")
    parser.add_argument("--tabla", default="bi_perf.v_citas")
    parser.add_argument("--clinica", default="PERF-01")
    parser.add_argument("--desde", default="2024-01")
    parser.add_argument("--hasta", default="2024-03")
    parser.add_argument("--repeticiones", type=int, default=5)
    parser.add_argument("--calentamiento", type=int, default=1)
    parser.add_argument("--salida", default="/data/medicitas/bench/resultados")
    args = parser.parse_args()

    salida = Path(args.salida)
    if args.variante:
        ejecutar_variante(
            args.variante,
            tabla=args.tabla,
            clinica=args.clinica,
            desde=args.desde,
            hasta=args.hasta,
            repeticiones=args.repeticiones,
            calentamiento=args.calentamiento,
            salida=salida,
        )
    if args.comparar:
        comparar(salida)


if __name__ == "__main__":
    main()
