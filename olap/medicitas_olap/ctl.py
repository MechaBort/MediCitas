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


class PublicacionEnCurso(RuntimeError):
    """Hay otra publicación sin terminar: primero hay que completarla o descartarla (recuperación, Etapa 8)."""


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

    def lotes_pendientes(self, modos: tuple[str, ...] | None = None) -> list[int]:
        """Lotes LISTO que todavía no llegaron al warehouse, en el orden en que se extrajeron.

        modos filtra por el origen del lote: el warehouse principal no toma los lotes "perf", que van a wh_perf.
        """
        with self.conectar() as conexion:
            filas = conexion.execute(
                """SELECT lote_id FROM lote
                    WHERE estado = 'LISTO' AND aplicado_en_pub IS NULL AND (%s::text[] IS NULL OR modo = ANY (%s::text[]))
                    ORDER BY lote_id""",
                (list(modos) if modos else None, list(modos) if modos else None),
            ).fetchall()
        return [f[0] for f in filas]

    # --- Publicaciones ---------------------------------------------------------------------------------------
    # Una publicación lleva lotes LISTO al warehouse. La transformación (Etapa 6) la crea, escribe el staging y
    # registra cada partición en PENDIENTE; la publicación (Etapa 8) mueve las particiones y la completa.

    def crear_publicacion(self, run_id: str, lotes: list[int]) -> int:
        """Crea la publicación en PREPARANDO. Falla si ya hay otra en curso (índice único ux_publicacion_en_curso)."""
        try:
            with self.conectar() as conexion:
                return conexion.execute(
                    "INSERT INTO publicacion (run_id, lotes) VALUES (%s, %s::bigint[]) RETURNING publicacion_id",
                    (run_id, list(lotes)),
                ).fetchone()[0]
        except psycopg.errors.UniqueViolation as error:
            en_curso = self.publicacion_en_curso()
            raise PublicacionEnCurso(
                f"la publicación {en_curso and en_curso['publicacion_id']} sigue en curso "
                f"({en_curso and en_curso['estado']}): hay que completarla o descartarla antes"
            ) from error

    def publicacion(self, publicacion_id: int) -> dict[str, Any] | None:
        with self.conectar() as conexion, conexion.cursor(row_factory=dict_row) as cursor:
            return cursor.execute("SELECT * FROM publicacion WHERE publicacion_id = %s", (publicacion_id,)).fetchone()

    def publicacion_en_curso(self) -> dict[str, Any] | None:
        """La publicación PREPARANDO, PREPARADA o PUBLICANDO, si hay una (como mucho hay una)."""
        with self.conectar() as conexion, conexion.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(
                "SELECT * FROM publicacion WHERE estado IN ('PREPARANDO', 'PREPARADA', 'PUBLICANDO')"
            ).fetchone()

    def estado_publicacion(self, publicacion_id: int, estado: str) -> None:
        with self.conectar() as conexion:
            cambiadas = conexion.execute(
                """UPDATE publicacion SET estado = %s, actualizada_en = now(),
                          completada_en = CASE WHEN %s = 'COMPLETADA' THEN now() ELSE completada_en END
                    WHERE publicacion_id = %s""",
                (estado, estado, publicacion_id),
            ).rowcount
        if cambiadas != 1:
            raise ValueError(f"la publicación {publicacion_id} no existe")

    def registrar_particion(
        self, publicacion_id: int, tabla: str, particion: str, anterior: str | None, nueva: str, filas: int
    ) -> None:
        """Registra (o vuelve a registrar) una partición de la publicación en PENDIENTE. particion '' = tabla entera."""
        with self.conectar() as conexion:
            conexion.execute(
                """INSERT INTO publicacion_particion (publicacion_id, tabla, particion, ubicacion_anterior,
                                                      ubicacion_nueva, filas)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (publicacion_id, tabla, particion) DO UPDATE
                      SET ubicacion_anterior = EXCLUDED.ubicacion_anterior, ubicacion_nueva = EXCLUDED.ubicacion_nueva,
                          filas = EXCLUDED.filas, estado = 'PENDIENTE', actualizada_en = now()""",
                (publicacion_id, tabla, particion, anterior, nueva, filas),
            )

    def marcar_particion(self, publicacion_id: int, tabla: str, particion: str, estado: str) -> None:
        with self.conectar() as conexion:
            conexion.execute(
                """UPDATE publicacion_particion SET estado = %s, actualizada_en = now()
                    WHERE publicacion_id = %s AND tabla = %s AND particion = %s""",
                (estado, publicacion_id, tabla, particion),
            )

    def particiones(self, publicacion_id: int) -> list[dict[str, Any]]:
        with self.conectar() as conexion, conexion.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(
                "SELECT * FROM publicacion_particion WHERE publicacion_id = %s ORDER BY tabla, particion",
                (publicacion_id,),
            ).fetchall()

    def ubicaciones_vigentes(self, tabla: str, prefijo: str) -> dict[str, str]:
        """{partición: ubicación} de lo publicado hoy: la de la última publicación COMPLETADA que tocó cada partición.

        Es lo que el metastore debe tener. La publicación la anota como ubicacion_anterior antes de mover, para poder
        revertir, y validar_staging la lee para comparar contra lo que había.

        `prefijo` es la carpeta de la base del entorno (`…/wh.db/`). ctl es uno solo para wh y wh_perf y las
        particiones se llaman igual en los dos (las dimensiones usan ''), así que el filtro va ANTES del DISTINCT ON:
        filtrar después dejaba a un entorno sin su ubicación cuando el otro había publicado la misma partición más
        tarde.
        """
        with self.conectar() as conexion:
            filas = conexion.execute(
                """SELECT DISTINCT ON (pp.particion) pp.particion, pp.ubicacion_nueva
                     FROM publicacion_particion pp JOIN publicacion p USING (publicacion_id)
                    WHERE p.estado = 'COMPLETADA' AND pp.tabla = %s AND starts_with(pp.ubicacion_nueva, %s)
                    ORDER BY pp.particion, pp.publicacion_id DESC""",
                (tabla, prefijo),
            ).fetchall()
        return dict(filas)

    def olvidar_entorno(self, prefijo: str, modos: tuple[str, ...]) -> dict[str, list[int]]:
        """Borra de ctl los lotes de esos modos y las publicaciones de un entorno (las que llevan esos lotes o escriben
        bajo `prefijo`, la carpeta de su base). Lo usa reinicio.reiniciar_perf: ctl es uno solo para wh y wh_perf, y
        vaciarlo entero (como hace el reinicio principal) borraría también el estado del warehouse principal.

        Devuelve {"lotes": [...], "publicaciones": [...]} con los ids borrados.
        """
        with self.conectar() as conexion:
            lotes = [f[0] for f in conexion.execute(
                "SELECT lote_id FROM lote WHERE modo = ANY (%s::text[]) ORDER BY lote_id", (list(modos),)
            ).fetchall()]
            publicaciones = [f[0] for f in conexion.execute(
                """SELECT publicacion_id FROM publicacion p
                    WHERE p.lotes && %s::bigint[]
                       OR EXISTS (SELECT 1 FROM publicacion_particion pp
                                   WHERE pp.publicacion_id = p.publicacion_id AND starts_with(pp.ubicacion_nueva, %s))
                    ORDER BY publicacion_id""",
                (lotes, prefijo),
            ).fetchall()]
            conexion.execute("DELETE FROM publicacion_particion WHERE publicacion_id = ANY (%s)", (publicaciones,))
            conexion.execute("DELETE FROM publicacion WHERE publicacion_id = ANY (%s)", (publicaciones,))
            conexion.execute("DELETE FROM lote WHERE lote_id = ANY (%s)", (lotes,))
        return {"lotes": lotes, "publicaciones": publicaciones}

    def anotar_anterior(self, publicacion_id: int, tabla: str, particion: str, anterior: str | None) -> None:
        with self.conectar() as conexion:
            conexion.execute(
                """UPDATE publicacion_particion SET ubicacion_anterior = %s, actualizada_en = now()
                    WHERE publicacion_id = %s AND tabla = %s AND particion = %s""",
                (anterior, publicacion_id, tabla, particion),
            )

    def lotes_de(self, publicacion_id: int) -> list[dict[str, Any]]:
        """Los lotes de la publicación, con su ventana y su corte."""
        with self.conectar() as conexion, conexion.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(
                """SELECT * FROM lote
                    WHERE lote_id = ANY ((SELECT lotes FROM publicacion WHERE publicacion_id = %s)::bigint[])
                    ORDER BY lote_id""",
                (publicacion_id,),
            ).fetchall()

    def metricas(self, run_id: str) -> list[dict[str, Any]]:
        """Las métricas de las tareas de una corrida."""
        with self.conectar() as conexion, conexion.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(
                "SELECT * FROM metrica_tarea WHERE run_id = %s ORDER BY inicio, tarea, intento", (run_id,)
            ).fetchall()

    def lotes_aplicados(self, modos: tuple[str, ...] | None = None) -> list[int]:
        """Lotes que ya llegaron al warehouse, en orden: el crudo del que se reconstruye un mes al reprocesar."""
        with self.conectar() as conexion:
            filas = conexion.execute(
                """SELECT lote_id FROM lote
                    WHERE estado = 'LISTO' AND aplicado_en_pub IS NOT NULL
                      AND (%s::text[] IS NULL OR modo = ANY (%s::text[]))
                    ORDER BY lote_id""",
                (list(modos) if modos else None, list(modos) if modos else None),
            ).fetchall()
        return [f[0] for f in filas]

    def marcar_lotes_aplicados(self, publicacion_id: int) -> None:
        """Los lotes de la publicación ya están en el warehouse: dejan de estar pendientes."""
        with self.conectar() as conexion:
            conexion.execute(
                """UPDATE lote SET aplicado_en_pub = %s
                    WHERE lote_id = ANY ((SELECT lotes FROM publicacion WHERE publicacion_id = %s)::bigint[])
                      AND aplicado_en_pub IS NULL""",
                (publicacion_id, publicacion_id),
            )

    # --- Ejecuciones -------------------------------------------------------------------------------------------
    # Una fila por corrida del DAG: la abre recuperar_publicacion y la cierra registrar_ejecucion (Etapa 9).

    def iniciar_ejecucion(self, run_id: str, modo: str) -> None:
        """Abre la ejecución en EN_CURSO. Si la corrida se vuelve a lanzar (clear), la reabre."""
        with self.conectar() as conexion:
            conexion.execute(
                """INSERT INTO ejecucion (run_id, modo, estado) VALUES (%s, %s, 'EN_CURSO')
                   ON CONFLICT (run_id) DO UPDATE SET modo = EXCLUDED.modo, estado = 'EN_CURSO', fin = NULL""",
                (run_id, modo),
            )

    def cerrar_ejecucion(self, run_id: str, estado: str | None = None) -> str:
        """Cierra la ejecución y devuelve su estado.

        Sin estado explícito: FALLIDA si el último intento de alguna tarea falló, si no EXITOSA. Una ejecución que
        ya quedó FALLIDA (la marca el vigilante) no vuelve a EXITOSA, sea cual sea el orden en que terminen.
        """
        with self.conectar() as conexion:
            return conexion.execute(
                """WITH ultimos AS (
                       SELECT DISTINCT ON (tarea) estado FROM metrica_tarea WHERE run_id = %(run_id)s
                        ORDER BY tarea, intento DESC),
                   calculado AS (
                       SELECT coalesce(%(estado)s,
                              CASE WHEN EXISTS (SELECT 1 FROM ultimos WHERE estado <> 'EXITOSA')
                                   THEN 'FALLIDA' ELSE 'EXITOSA' END) AS estado)
                   INSERT INTO ejecucion AS e (run_id, estado, fin)
                   SELECT %(run_id)s, estado, now() FROM calculado
                   ON CONFLICT (run_id) DO UPDATE
                      SET estado = CASE WHEN e.estado = 'FALLIDA' THEN 'FALLIDA' ELSE EXCLUDED.estado END,
                          fin = EXCLUDED.fin
                   RETURNING estado""",
                {"run_id": run_id, "estado": estado},
            ).fetchone()[0]

    def ejecucion(self, run_id: str) -> dict[str, Any] | None:
        with self.conectar() as conexion, conexion.cursor(row_factory=dict_row) as cursor:
            return cursor.execute("SELECT * FROM ejecucion WHERE run_id = %s", (run_id,)).fetchone()

    # --- Métricas ---------------------------------------------------------------------------------------------

    def registrar_metrica(
        self,
        run_id: str,
        tarea: str,
        conteos: Conteos,
        inicio: datetime,
        fin: datetime,
        estado: str,
        intento: int | None = None,
        detalle: str | None = None,
    ) -> None:
        """Registra cantidades y tiempos de una tarea. Una tarea exitosa debe tener conteos consistentes.

        Sin intento explícito se toma el de Airflow (AIRFLOW_CTX_TRY_NUMBER, que el BashOperator pone en el entorno
        de los jobs Spark); fuera de Airflow es 1. Así un reintento no pisa la métrica del intento anterior.
        """
        if intento is None:
            intento = int(os.environ.get("AIRFLOW_CTX_TRY_NUMBER") or 1)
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
