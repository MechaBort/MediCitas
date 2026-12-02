"""CLI de la capa analítica: python -m medicitas_olap <comando> ...

Cada etapa del plan agrega sus subcomandos (extraer, transformar, publicar, ...).
"""

from __future__ import annotations

import argparse
import sys


def _argumentos(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="medicitas_olap")
    sub = parser.add_subparsers(dest="comando", required=True)

    sub.add_parser("inicializar", help="Arranque (olap-init): migra la base de control y crea el catálogo")

    ctl = sub.add_parser("ctl", help="Base de control del ETL")
    ctl.add_argument("--migrar", action="store_true", required=True, help="Aplica las migraciones pendientes")

    catalogo = sub.add_parser("catalogo", help="Catálogo Hive del warehouse")
    catalogo.add_argument("--crear", action="store_true", required=True, help="Crea las bases si no existen")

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
