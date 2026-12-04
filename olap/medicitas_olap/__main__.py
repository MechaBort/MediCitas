"""CLI de la capa analítica: python -m medicitas_olap <comando> ...

Cada etapa del plan agrega sus subcomandos (extraer, transformar, publicar, ...).
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone


def _argumentos(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="medicitas_olap")
    sub = parser.add_subparsers(dest="comando", required=True)

    sub.add_parser("inicializar", help="Arranque (olap-init): migra la base de control y crea el catálogo")

    ctl = sub.add_parser("ctl", help="Base de control del ETL")
    ctl.add_argument("--migrar", action="store_true", required=True, help="Aplica las migraciones pendientes")

    catalogo = sub.add_parser("catalogo", help="Catálogo Hive del warehouse")
    catalogo.add_argument("--crear", action="store_true", required=True, help="Crea las bases y las tablas si no existen")

    diccionario = sub.add_parser("diccionario", help="Imprime en Markdown el diccionario del warehouse (desde el catálogo)")
    diccionario.add_argument("--entorno", choices=["principal", "perf"], default="principal")

    extraer = sub.add_parser("extraer", help="Extrae un lote crudo del OLTP (queda escrito, sin validar)")
    extraer.add_argument("--modo", choices=["inicial", "incremental"], default="incremental")
    extraer.add_argument("--run-id", default=None, help="Corrida de Airflow (por defecto: manual-<fecha>)")

    validar = sub.add_parser("validar-crudo", help="Valida un lote contra su manifiesto y avanza el checkpoint")
    validar.add_argument("--lote", type=int, default=None, help="Por defecto: el lote escrito más reciente sin validar")
    validar.add_argument("--run-id", default=None)

    humo = sub.add_parser("humo", help="Prueba de humo de la pila (scripts/etapa2/humo.sh)")
    humo_sub = humo.add_subparsers(dest="accion", required=True)
    escribir = humo_sub.add_parser("escribir")
    escribir.add_argument("--version", required=True)
    escribir.add_argument("--filas", type=int, required=True)
    registrar = humo_sub.add_parser("registrar")
    registrar.add_argument("--version", required=True)
    humo_sub.add_parser("contar")
    humo_sub.add_parser("limpiar")

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _argumentos(sys.argv[1:] if argv is None else argv)

    if args.comando in ("inicializar", "ctl"):
        from medicitas_olap import ctl

        aplicadas = ctl.migrar()
        print(f"ctl: migraciones aplicadas: {', '.join(aplicadas) or 'ninguna pendiente'}")
    if args.comando in ("inicializar", "catalogo"):
        from medicitas_olap import catalogo

        catalogo.crear()
    if args.comando == "diccionario":
        from medicitas_olap import catalogo

        sys.stdout.write(catalogo.diccionario(args.entorno))
    run_id = getattr(args, "run_id", None) or f"manual-{datetime.now(timezone.utc):%Y%m%dT%H%M%S}"
    if args.comando == "extraer":
        from pathlib import Path

        from medicitas_olap.config import ENTORNOS
        from medicitas_olap.ctl import Control
        from medicitas_olap.extraccion import extraer
        from medicitas_olap.sesion import crear_sesion

        spark = crear_sesion("medicitas-extraer")
        try:
            extraer(spark, Control(), run_id, args.modo, Path(ENTORNOS["principal"].raw))
        finally:
            spark.stop()
    if args.comando == "validar-crudo":
        from medicitas_olap.ctl import Control
        from medicitas_olap.extraccion import validar_lote_crudo

        control = Control()
        lote = args.lote or control.ultimo_lote_escrito()
        if lote is None:
            print("validar-crudo: no hay lotes escritos pendientes de validar")
            return 1
        validar_lote_crudo(control, run_id, lote)
    if args.comando == "humo":
        from medicitas_olap import humo

        if args.accion == "escribir":
            humo.escribir(args.version, args.filas)
        elif args.accion == "registrar":
            humo.registrar(args.version)
        elif args.accion == "contar":
            humo.contar()
        else:
            humo.limpiar()
    return 0


if __name__ == "__main__":
    sys.exit(main())
