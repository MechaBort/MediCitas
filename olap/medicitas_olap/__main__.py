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

    transformar = sub.add_parser(
        "transformar", help="Transforma los lotes pendientes y deja la publicación escrita en staging (PREPARANDO)"
    )
    transformar.add_argument("--entorno", choices=["principal", "perf"], default="principal")
    transformar.add_argument("--lotes", default=None, help="Lotes separados por coma (por defecto: los pendientes)")
    transformar.add_argument("--meses", default=None,
                             help="Reproceso: meses YYYY-MM separados por coma, reconstruidos desde el crudo aplicado")
    transformar.add_argument("--run-id", default=None)

    validar_staging = sub.add_parser(
        "validar-staging", help="Valida el staging de la publicación en PREPARANDO y la deja PREPARADA (Spark)"
    )
    publicar = sub.add_parser(
        "publicar", help="Publica la publicación PREPARADA: compuerta, particiones, verificación y apertura"
    )
    recuperar = sub.add_parser(
        "recuperar", help="Completa, revierte o descarta una publicación interrumpida (primera tarea de cada corrida)"
    )
    limpiar = sub.add_parser("limpiar-versiones", help="Borra las carpetas de versión que ya nadie usa")
    limpiar.add_argument("--conservar", type=int, default=3, help="Versiones a conservar por tabla o partición")
    for comando in (validar_staging, publicar, recuperar, limpiar):
        comando.add_argument("--entorno", choices=["principal", "perf"], default="principal")
    validar_staging.add_argument("--run-id", default=None)
    publicar.add_argument("--publicacion", type=int, default=None, help="Por defecto: la que está PREPARADA")

    inyectar = sub.add_parser(
        "inyectar", help="Crea un lote LISTO desde un directorio con <entidad>.jsonl (no mueve el checkpoint)"
    )
    inyectar.add_argument("directorio")
    inyectar.add_argument("--modo", choices=["inyeccion", "perf"], default="inyeccion")
    inyectar.add_argument("--entorno", choices=["principal", "perf"], default="principal")
    inyectar.add_argument("--run-id", default=None)

    rastrear = sub.add_parser("rastrear", help="Recorrido de una cita: OLTP, lotes, cuarentena, hecho, SCD2 y bi")
    rastrear.add_argument("--clinica", required=True, help="Código de la clínica, por ejemplo CTRL-A")
    rastrear.add_argument("--cita", type=int, required=True)
    rastrear.add_argument("--entorno", choices=["principal", "perf"], default="principal")

    reiniciar = sub.add_parser(
        "reiniciar", help="Borra wh, bi, el crudo, el staging y ctl del entorno (no el OLTP); recrea el catálogo. Con "
        "--entorno perf, de ctl borra solo lo de perf"
    )
    reiniciar.add_argument("--entorno", choices=["principal", "perf"], default="principal")
    reiniciar.add_argument("--confirmar", action="store_true", required=True, help="Obligatorio: borra datos")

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
    if args.comando == "transformar":
        from medicitas_olap.config import ENTORNOS
        from medicitas_olap.ctl import Control
        from medicitas_olap.sesion import crear_sesion
        from medicitas_olap.transformacion.ejecutar import transformar

        lotes = [int(lote) for lote in args.lotes.split(",")] if args.lotes else None
        meses = [mes.strip() for mes in args.meses.split(",")] if args.meses else None
        spark = crear_sesion("medicitas-transformar")
        try:
            transformar(spark, Control(), run_id, ENTORNOS[args.entorno], lotes, meses)
        finally:
            spark.stop()
    if args.comando == "validar-staging":
        from medicitas_olap.config import ENTORNOS
        from medicitas_olap.ctl import Control
        from medicitas_olap.publicacion import validar_staging
        from medicitas_olap.sesion import crear_sesion

        control = Control()
        datos = control.publicacion_en_curso()
        if datos is None or datos["estado"] != "PREPARANDO":
            print(f"validar-staging: no hay una publicación en PREPARANDO ({datos and datos['estado']})")
            return 0
        from medicitas_olap.metricas import Conteos

        inicio, estado = datetime.now(timezone.utc), "FALLIDA"
        spark = crear_sesion("medicitas-validar-staging")
        try:
            validar_staging(spark, control, ENTORNOS[args.entorno], datos["publicacion_id"])
            estado = "EXITOSA"
        finally:
            spark.stop()
            control.registrar_metrica(run_id, "validar_staging", Conteos(), inicio, datetime.now(timezone.utc), estado,
                                      detalle=f"publicación {datos['publicacion_id']}")
    if args.comando == "publicar":
        from medicitas_olap.config import ENTORNOS
        from medicitas_olap.ctl import Control
        from medicitas_olap.publicacion import publicar

        publicar(Control(), ENTORNOS[args.entorno], args.publicacion)
    if args.comando == "recuperar":
        from medicitas_olap.config import ENTORNOS
        from medicitas_olap.ctl import Control
        from medicitas_olap.recuperacion import recuperar

        print(f"recuperar: {recuperar(Control(), ENTORNOS[args.entorno])}")
    if args.comando == "limpiar-versiones":
        from medicitas_olap.config import ENTORNOS
        from medicitas_olap.publicacion import limpiar_versiones

        limpiar_versiones(ENTORNOS[args.entorno], args.conservar)
    if args.comando == "inyectar":
        from pathlib import Path

        from medicitas_olap.config import ENTORNOS
        from medicitas_olap.ctl import Control
        from medicitas_olap.inyeccion import inyectar_lote

        inyectar_lote(Path(args.directorio), Control(), run_id, Path(ENTORNOS[args.entorno].raw), args.modo)
    if args.comando == "rastrear":
        from medicitas_olap import rastreo

        rastreo.imprimir(args.clinica, args.cita, rastreo.rastrear(args.clinica, args.cita, args.entorno))
    if args.comando == "reiniciar":
        from medicitas_olap.ctl import Control
        from medicitas_olap.reinicio import reiniciar, reiniciar_perf

        (reiniciar_perf if args.entorno == "perf" else reiniciar)(Control())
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
