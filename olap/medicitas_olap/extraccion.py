"""Extracción por lotes desde el OLTP (E2-1, E2-2, E2-3, E2-4).

Un lote = una ventana (checkpoint, corte] de cambios de citas + una instantánea completa de las dimensiones
(clínicas, profesionales, servicios), escritas como JSON Lines comprimido en raw/loteNNNNNN/ con su manifiesto.

Pasos y por qué cada uno:
  1. Registrar el lote (EXTRAYENDO) bajo el bloqueo de exclusión: ninguna otra corrida extrae a la vez.
  2. Corte: olap.registrar_corte() en su propia transacción, confirmada enseguida (la pausa de las reservas dura ms).
  3. Spark lee por JDBC change_seq en (desde, hasta]. Una cita modificada DESPUÉS del corte ya tiene un change_seq
     mayor que hasta: no entra en este lote y entra en el siguiente con su estado final. Nada se pierde.
  4. Se escribe en raw/_tmp/... y se renombra a raw/loteNNNNNN/: el directorio aparece completo o no aparece.
  5. El manifiesto se escribe al final. El checkpoint NO avanza aquí: avanza en validar_lote_crudo(), después de
     comprobar el lote contra su manifiesto (Etapa 3, en la misma transacción que lo marca LISTO).
"""

from __future__ import annotations

import os
import shutil
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict
from pyspark.sql import DataFrame, SparkSession

from medicitas_olap import manifiesto
from medicitas_olap.bloqueo import exclusion_etl
from medicitas_olap.ctl import Control
from medicitas_olap.esquemas import ENTIDADES, FORMATO_TIMESTAMP, VERSION_ESQUEMA
from medicitas_olap.fallas import punto_de_falla
from medicitas_olap.metricas import Conteos

OLTP_DSN = os.environ.get("MEDICITAS_OLTP_DSN", "")
PARTICIONES_JDBC = 4


class LoteRechazado(RuntimeError):
    """El lote crudo no coincide con su manifiesto: se descarta y su ventana se vuelve a extraer."""


def nombre_lote(lote_id: int) -> str:
    return f"lote{lote_id:06d}"


def registrar_corte(oltp_dsn: str) -> tuple[int, datetime]:
    """Corte consistente en una transacción READ COMMITTED propia, confirmada de inmediato (libera el bloqueo SHARE)."""
    with psycopg.connect(oltp_dsn) as conexion:
        hasta, corte_en = conexion.execute("SELECT hasta_change_seq, corte_en FROM olap.registrar_corte()").fetchone()
    return hasta, corte_en


def _opciones_jdbc(oltp_dsn: str) -> dict[str, str]:
    partes = conninfo_to_dict(oltp_dsn)
    return {
        "url": f"jdbc:postgresql://{partes['host']}:{partes.get('port', 5432)}/{partes['dbname']}",
        "user": str(partes["user"]),
        "password": str(partes["password"]),
        "driver": "org.postgresql.Driver",
        "fetchsize": "10000",
    }


def _leer(spark: SparkSession, oltp_dsn: str, entidad: str, desde: int, hasta: int) -> DataFrame:
    vista, columnas = ENTIDADES[entidad]
    lista = ", ".join(columnas)
    lector = spark.read.format("jdbc").options(**_opciones_jdbc(oltp_dsn))
    if entidad != "citas":
        return lector.option("dbtable", f"(SELECT {lista} FROM {vista}) AS t").load()
    consulta = f"(SELECT {lista} FROM {vista} WHERE change_seq > {int(desde)} AND change_seq <= {int(hasta)}) AS t"
    if hasta > desde:
        # Lectura en paralelo por rangos de change_seq (columna única e indexada).
        lector = (
            lector.option("partitionColumn", "change_seq")
            .option("lowerBound", str(desde + 1))
            .option("upperBound", str(hasta + 1))
            .option("numPartitions", str(PARTICIONES_JDBC))
        )
    return lector.option("dbtable", consulta).load()


def extraer(
    spark: SparkSession,
    control: Control,
    run_id: str,
    modo: str,
    raiz_raw: Path,
    oltp_dsn: str = OLTP_DSN,
    al_cortar: Callable[[], None] | None = None,
) -> int:
    """Extrae un lote y lo deja escrito con su manifiesto (todavía EXTRAYENDO). Devuelve el lote_id.

    al_cortar: solo para pruebas; se llama entre el corte y la lectura de Spark, para simular un cambio en ese hueco.
    """
    inicio = datetime.now(timezone.utc)
    try:
        return _extraer(spark, control, run_id, modo, raiz_raw, oltp_dsn, al_cortar)
    except Exception as error:
        control.registrar_metrica(run_id, "extraer", Conteos(), inicio, datetime.now(timezone.utc), "FALLIDA",
                                  detalle=f"{type(error).__name__}: {error}"[:2000])
        raise


def _extraer(
    spark: SparkSession,
    control: Control,
    run_id: str,
    modo: str,
    raiz_raw: Path,
    oltp_dsn: str,
    al_cortar: Callable[[], None] | None,
) -> int:
    inicio = datetime.now(timezone.utc)
    with exclusion_etl(control):
        # Un intento anterior que murió a mitad de camino deja su lote en EXTRAYENDO y quizá una carpeta temporal:
        # el lote se descarta (su ventana se vuelve a pedir ahora) y la carpeta se borra.
        for previo in control.lotes_en_extraccion():
            control.descartar_lote(previo, "extracción interrumpida; la ventana se vuelve a extraer")
        shutil.rmtree(raiz_raw / "_tmp", ignore_errors=True)

        lote_id, desde = control.crear_lote(modo, run_id)
        hasta, corte_en = registrar_corte(oltp_dsn)
        if al_cortar:
            al_cortar()

        temporal = raiz_raw / "_tmp" / f"{nombre_lote(lote_id)}-{uuid.uuid4().hex[:8]}"
        entidades: dict[str, dict] = {}
        for entidad in ENTIDADES:
            df = _leer(spark, oltp_dsn, entidad, desde, hasta)
            (
                df.write.mode("error")
                .option("compression", "gzip")
                .option("timestampFormat", FORMATO_TIMESTAMP)
                # Spark omite los campos nulos por defecto; aquí se escriben, así el crudo muestra el contrato completo
                # y un campo ausente se distingue de uno nulo.
                .option("ignoreNullFields", "false")
                .json(f"file:{temporal / entidad}")
            )
            archivos = []
            for ruta in manifiesto.archivos_de_datos(temporal / entidad):
                filas, sha = manifiesto.describir_archivo(ruta)
                archivos.append({"ruta": f"{entidad}/{ruta.name}", "filas": filas, "sha256": sha})
            entidades[entidad] = {
                "vista": ENTIDADES[entidad][0],
                "filas": sum(a["filas"] for a in archivos),
                "archivos": archivos,
                "esquema": df.schema.simpleString(),
            }
            punto_de_falla("extraccion.durante_escritura")

        destino = raiz_raw / nombre_lote(lote_id)
        os.rename(temporal, destino)  # atómico dentro del volumen
        punto_de_falla("extraccion.antes_manifiesto")
        manifiesto.escribir_atomico(
            destino,
            {
                "lote_id": lote_id,
                "modo": modo,
                "ventana": {"desde_excl": desde, "hasta_incl": hasta},
                "corte_en": corte_en.isoformat(),
                "esquema_version": VERSION_ESQUEMA,
                "formato": {"tipo": "jsonl", "compresion": "gzip", "timestamp": FORMATO_TIMESTAMP},
                "entidades": entidades,
                "estado": "COMPLETO",
                "run_id": run_id,
                "generado_en": datetime.now(timezone.utc).isoformat(),
            },
        )
        filas = {e: d["filas"] for e, d in entidades.items()}
        control.cerrar_lote(lote_id, hasta, corte_en, filas, str(destino))
        control.registrar_metrica(
            run_id, "extraer", Conteos(leidos=filas["citas"], aplicados=filas["citas"]),
            inicio, datetime.now(timezone.utc), "EXITOSA", detalle=f"lote {lote_id}: ({desde}, {hasta}] {filas}",
        )
    print(f"extraccion: lote {lote_id} ({modo}) ventana ({desde}, {hasta}] filas {filas} en {destino}")
    return lote_id


def validar_lote_crudo(control: Control, run_id: str, lote_id: int) -> dict[str, int]:
    """Comprueba el lote contra su manifiesto. Si está bien: LISTO + avance del checkpoint. Si no: DESCARTADO."""
    inicio = datetime.now(timezone.utc)
    datos = control.lote(lote_id)
    if datos is None or datos["ruta"] is None:
        raise LoteRechazado(f"el lote {lote_id} no existe o no terminó de escribirse")
    resultado = manifiesto.validar(Path(datos["ruta"]))
    if not resultado.valido:
        control.descartar_lote(lote_id, "; ".join(resultado.errores)[:2000])
        raise LoteRechazado(f"lote {lote_id} descartado: {resultado.errores}")
    control.marcar_lote_listo_y_avanzar(lote_id)
    control.registrar_metrica(
        run_id, "validar_lote_crudo", Conteos(leidos=resultado.filas["citas"], aplicados=resultado.filas["citas"]),
        inicio, datetime.now(timezone.utc), "EXITOSA", detalle=f"lote {lote_id} LISTO",
    )
    print(f"extraccion: lote {lote_id} validado; checkpoint en {control.checkpoint()}")
    return resultado.filas
