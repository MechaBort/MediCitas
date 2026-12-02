"""Base de control del ETL: punto de control, lotes y métricas (olap-db, base medicitas_ctl).

Dos estados separados, como pide el enunciado (E2-2):
  - EXTRACCIÓN: el punto de control (ctl.checkpoint) solo avanza cuando un lote crudo está completo y validado, en la
    misma transacción que lo marca LISTO. Si algo falla antes, el checkpoint no se mueve y la próxima extracción
    vuelve a pedir la misma ventana: puede releer, pero nunca pierde cambios.
  - APLICACIÓN al warehouse: un lote LISTO queda pendiente (aplicado_en_pub NULL) hasta que una publicación lo aplica;
    si la publicación falla, el lote sigue pendiente y se reintenta.
"""

from __future__ import annotations

import os
import re
from dataclasses import asdict
from datetime import datetime
from importlib import resources
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from medicitas_olap.fallas import punto_de_falla
from medicitas_olap.metricas import Conteos

DSN = os.environ.get("OLAP_CTL_DSN", "postgresql://olap_ctl:olap_ctl_dev@olap-db:5432/medicitas_ctl")
FUENTE_CITAS = "citas"
# Modos que corresponden a una ventana real del OLTP y mueven el punto de control. Los lotes inyectados (conjunto de
# control, demostraciones) y los de rendimiento no salen del OLTP: se aplican, pero no tocan el checkpoint.
MODOS_CON_VENTANA = ("inicial", "incremental")
_ESQUEMA_VALIDO = re.compile(r"^[a-z_][a-z0-9_]*$")


class LoteInvalido(RuntimeError):
    """El lote no puede pasar a LISTO (no existe, no está cerrado, ya se procesó o su ventana no es contigua)."""


def _validar_esquema(esquema: str) -> str:
    if not _ESQUEMA_VALIDO.match(esquema):
        raise ValueError(f"nombre de esquema inválido: {esquema!r}")
    return esquema


def migrar(dsn: str = DSN, esquema: str = "ctl") -> list[str]:
    """Aplica las migraciones pendientes (medicitas_olap/migraciones/V*.sql), una vez cada una. Devuelve las aplicadas.

    Idempotente: olap-init la ejecuta en cada arranque. Un bloqueo advisory evita que dos procesos migren a la vez.
    """
    esquema = _validar_esquema(esquema)
    archivos = sorted(
        (f for f in resources.files("medicitas_olap").joinpath("migraciones").iterdir() if f.name.endswith(".sql")),
        key=lambda f: f.name,
    )
    aplicadas: list[str] = []
    with psycopg.connect(dsn) as conexion:
        for archivo in archivos:
            with conexion.transaction():
                conexion.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"migrar:{esquema}",))
                conexion.execute(f"CREATE SCHEMA IF NOT EXISTS {esquema}")
                conexion.execute(f"SET LOCAL search_path TO {esquema}")
                conexion.execute(
                    "CREATE TABLE IF NOT EXISTS migracion (version TEXT PRIMARY KEY, aplicada_en TIMESTAMPTZ NOT NULL DEFAULT now())"
                )
                version = archivo.name.removesuffix(".sql")
                if conexion.execute("SELECT 1 FROM migracion WHERE version = %s", (version,)).fetchone():
                    continue
                conexion.execute(archivo.read_text(encoding="utf-8"))
                conexion.execute("INSERT INTO migracion (version) VALUES (%s)", (version,))
                aplicadas.append(version)
    return aplicadas


class Control:
    def __init__(self, dsn: str = DSN, esquema: str = "ctl") -> None:
        self.dsn = dsn
        self.esquema = _validar_esquema(esquema)

    def conectar(self) -> psycopg.Connection:
        return psycopg.connect(self.dsn, options=f"-c search_path={self.esquema}")

    # --- Punto de control ------------------------------------------------------------------------------------

    def checkpoint(self, fuente: str = FUENTE_CITAS) -> int:
        with self.conectar() as conexion:
            fila = conexion.execute("SELECT ultimo_change_seq FROM checkpoint WHERE fuente = %s", (fuente,)).fetchone()
        return fila[0] if fila else 0

    # --- Lotes ------------------------------------------------------------------------------------------------

    def crear_lote(self, modo: str, run_id: str | None = None, fuente: str = FUENTE_CITAS) -> tuple[int, int]:
        """Registra un lote nuevo en estado EXTRAYENDO. Devuelve (lote_id, desde_seq).

        La ventana empieza en el punto de control actual. La carga inicial solo se permite con el checkpoint en 0:
        repetirla sobre un warehouse ya cargado se hace con un reproceso, no con otra carga inicial.
        """
        with self.conectar() as conexion:
            desde = 0
            if modo in MODOS_CON_VENTANA:
                fila = conexion.execute(
                    "SELECT ultimo_change_seq FROM checkpoint WHERE fuente = %s", (fuente,)
                ).fetchone()
                desde = fila[0] if fila else 0
                if modo == "inicial" and desde > 0:
                    raise LoteInvalido(f"ya hubo una carga inicial (checkpoint en {desde}); use modo incremental o reproceso")
            lote_id = conexion.execute(
                "INSERT INTO lote (modo, desde_seq, run_id) VALUES (%s, %s, %s) RETURNING lote_id", (modo, desde, run_id)
            ).fetchone()[0]
        return lote_id, desde

    def cerrar_lote(self, lote_id: int, hasta_seq: int, corte_en: datetime | None, filas: dict[str, int], ruta: str) -> None:
        """Anota el corte y lo escrito (aún EXTRAYENDO: falta validar el manifiesto)."""
        with self.conectar() as conexion:
            cambiadas = conexion.execute(
                """UPDATE lote SET hasta_seq = %s, corte_en = %s, filas = %s, ruta = %s
                    WHERE lote_id = %s AND estado = 'EXTRAYENDO'""",
                (hasta_seq, corte_en, Jsonb(filas), ruta, lote_id),
            ).rowcount
        if cambiadas != 1:
            raise LoteInvalido(f"el lote {lote_id} no existe o ya no está en EXTRAYENDO")

    def marcar_lote_listo_y_avanzar(self, lote_id: int, fuente: str = FUENTE_CITAS) -> None:
        """Marca el lote LISTO y, si es una ventana del OLTP, avanza el punto de control. Todo o nada.

        Exige que la ventana sea contigua: el lote debe empezar exactamente donde está el checkpoint. Así dos lotes
        nunca dejan un hueco entre ellos ni se aplican fuera de orden.
        """
        with self.conectar() as conexion, conexion.transaction():
            fila = conexion.execute(
                "SELECT estado, modo, desde_seq, hasta_seq, ruta FROM lote WHERE lote_id = %s FOR UPDATE", (lote_id,)
            ).fetchone()
            if fila is None:
                raise LoteInvalido(f"el lote {lote_id} no existe")
            estado, modo, desde, hasta, ruta = fila
            if estado != "EXTRAYENDO":
                raise LoteInvalido(f"el lote {lote_id} está en {estado}")
            if hasta is None or ruta is None:
                raise LoteInvalido(f"el lote {lote_id} no está cerrado (falta corte o ruta)")
            if modo in MODOS_CON_VENTANA:
                actual = conexion.execute(
                    "SELECT ultimo_change_seq FROM checkpoint WHERE fuente = %s FOR UPDATE", (fuente,)
                ).fetchone()
                actual = actual[0] if actual else 0
                if desde != actual:
                    raise LoteInvalido(f"ventana no contigua: el lote {lote_id} empieza en {desde} y el checkpoint está en {actual}")
            conexion.execute("UPDATE lote SET estado = 'LISTO', validado_en = now() WHERE lote_id = %s", (lote_id,))
            punto_de_falla("ctl.entre_lote_y_checkpoint")
            if modo in MODOS_CON_VENTANA:
                conexion.execute(
                    """INSERT INTO checkpoint (fuente, ultimo_change_seq, lote_id) VALUES (%s, %s, %s)
                       ON CONFLICT (fuente) DO UPDATE
                          SET ultimo_change_seq = EXCLUDED.ultimo_change_seq, lote_id = EXCLUDED.lote_id,
                              actualizado_en = now()""",
                    (fuente, hasta, lote_id),
                )

    def descartar_lote(self, lote_id: int, motivo: str) -> None:
        """Un lote incompleto o inválido no se aplica nunca; queda registrado con su motivo (y su ventana se re-extrae)."""
        with self.conectar() as conexion:
            conexion.execute(
                "UPDATE lote SET estado = 'DESCARTADO', motivo_descarte = %s WHERE lote_id = %s AND estado = 'EXTRAYENDO'",
                (motivo, lote_id),
            )

    def lotes_en_extraccion(self) -> list[int]:
        """Lotes que quedaron en EXTRAYENDO: una extracción que murió antes de terminar."""
        with self.conectar() as conexion:
            return [f[0] for f in conexion.execute("SELECT lote_id FROM lote WHERE estado = 'EXTRAYENDO' ORDER BY lote_id")]

    def ultimo_lote_escrito(self) -> int | None:
        """El lote más reciente que terminó de escribirse (tiene corte y ruta) y espera validación."""
        with self.conectar() as conexion:
            fila = conexion.execute(
                """SELECT max(lote_id) FROM lote WHERE estado = 'EXTRAYENDO' AND hasta_seq IS NOT NULL AND ruta IS NOT NULL"""
            ).fetchone()
        return fila[0]

    def lote(self, lote_id: int) -> dict[str, Any] | None:
        with self.conectar() as conexion, conexion.cursor(row_factory=dict_row) as cursor:
            return cursor.execute("SELECT * FROM lote WHERE lote_id = %s", (lote_id,)).fetchone()

    def lotes_pendientes(self) -> list[int]:
        """Lotes LISTO que todavía no llegaron al warehouse, en el orden en que se extrajeron."""
        with self.conectar() as conexion:
            filas = conexion.execute(
                "SELECT lote_id FROM lote WHERE estado = 'LISTO' AND aplicado_en_pub IS NULL ORDER BY lote_id"
            ).fetchall()
        return [f[0] for f in filas]

    # --- Métricas ---------------------------------------------------------------------------------------------

    def registrar_metrica(
        self,
        run_id: str,
        tarea: str,
        conteos: Conteos,
        inicio: datetime,
        fin: datetime,
        estado: str,
        intento: int = 1,
        detalle: str | None = None,
    ) -> None:
        """Registra cantidades y tiempos de una tarea. Una tarea exitosa debe tener conteos consistentes."""
        if estado == "EXITOSA":
            conteos.verificar()
        valores = asdict(conteos)
        columnas = ", ".join(valores)
        marcadores = ", ".join(f"%({c})s" for c in valores)
        with self.conectar() as conexion:
            conexion.execute(
                f"""INSERT INTO metrica_tarea (run_id, tarea, intento, {columnas}, inicio, fin, estado, detalle)
                    VALUES (%(run_id)s, %(tarea)s, %(intento)s, {marcadores}, %(inicio)s, %(fin)s, %(estado)s, %(detalle)s)
                    ON CONFLICT (run_id, tarea, intento) DO UPDATE
                       SET {", ".join(f"{c} = EXCLUDED.{c}" for c in (*valores, "inicio", "fin", "estado", "detalle"))}""",
                {**valores, "run_id": run_id, "tarea": tarea, "intento": intento, "inicio": inicio, "fin": fin,
                 "estado": estado, "detalle": detalle},
            )
