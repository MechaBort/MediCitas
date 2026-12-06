"""Publicación recuperable con compuerta (Etapa 8, E2-8 y CA4): del staging al warehouse sin que nadie lea a medias.

El protocolo, paso a paso (ver docs/etapa2/publicacion-recuperacion.md):
  1. validar_staging (Spark): revisa lo que de verdad quedó escrito en staging/p000017/. Si falla, la publicación
     queda FALLIDA y se borra su staging: no hubo efectos visibles. Si pasa, queda PREPARADA.
  2. cerrar_compuerta: la publicación pasa a PUBLICANDO y cada vista bi se reemplaza por su definición BLOQUEADA
     (mismas columnas y tipos; toda consulta falla con "publicación en curso"). Se invalida la caché de Superset y se
     espera a que terminen las consultas que ya estaban corriendo en Thrift (drenaje).
  3. aplicar_particiones: cada partición se renombra de staging a su carpeta de versión (os.rename, atómico en el
     mismo volumen) y el metastore pasa a apuntar a ella. Cada paso queda en la bitácora (ctl.publicacion_particion).
  4. verificar_y_abrir: recuenta en una sesión nueva de Thrift, agrega la fila de meta_carga, restaura las vistas,
     marca COMPLETADA y vuelve a invalidar la caché.

Si el proceso muere entre 2 y 4, las vistas quedan bloqueadas en el metastore (sobreviven a reinicios) hasta que
recuperacion.recuperar() complete el cambio o lo revierta. Las carpetas de versión son inmutables: un lector que ya
estaba leyendo una versión anterior la termina de leer igual.

La validación usa Spark. Todo lo demás va por PyHive hacia Thrift y por el sistema de archivos, sin arrancar una JVM.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
import urllib.request
from datetime import datetime, timezone
from functools import reduce
from pathlib import Path

from medicitas_olap import catalogo, superset_cache, thrift
from medicitas_olap.bloqueo import exclusion_etl
from medicitas_olap.config import Entorno, nombre_publicacion, uri
from medicitas_olap.ctl import Control
from medicitas_olap.fallas import punto_de_falla

MENSAJE = "MediCitas: publicación en curso (pub {pub}); reintente en unos minutos"
DRENAJE_MAXIMO_S = 60
OBLIGATORIOS = ("clinica_id", "cita_id", "clinica_sk", "servicio_sk", "profesional_sk", "fecha_atencion_sk",
                "fecha_creacion_sk", "estado_sk", "estado", "version_aplicada", "mes_atencion")
# Columna del hecho -> (dimensión, su SK): toda SK del hecho debe existir en su dimensión.
REFERENCIAS = {
    "clinica_sk": ("dim_clinica", "clinica_sk"),
    "servicio_sk": ("dim_servicio", "servicio_sk"),
    "profesional_sk": ("dim_profesional", "profesional_sk"),
    "fecha_atencion_sk": ("dim_fecha", "fecha_sk"),
    "fecha_creacion_sk": ("dim_fecha", "fecha_sk"),
    "estado_sk": ("dim_estado", "estado_sk"),
}
_VERSION = re.compile(r"v\d{6}")


class ValidacionFallida(RuntimeError):
    """El staging no cumple alguna regla: no se publica."""


class PublicacionNoPreparada(RuntimeError):
    """Se pidió publicar algo que no está PREPARADA."""


class StagingDanado(RuntimeError):
    """Falta una carpeta del staging o de una versión ya movida: hay que revertir."""


class VerificacionFallida(RuntimeError):
    """Lo que ve una sesión nueva de Thrift no coincide con la bitácora: la compuerta sigue cerrada."""


# --- 1. Validación del staging (Spark) --------------------------------------------------------------------------


def validar_staging(spark, control: Control, entorno: Entorno, pub: int) -> None:
    """Valida el staging de la publicación. Si pasa, queda PREPARADA; si no, FALLIDA y sin staging.

    Lanza ValidacionFallida con todas las reglas que fallaron, cada una con su primer ejemplo.
    """
    try:
        errores = errores_staging(spark, control, entorno, pub)
    except Exception:
        descartar(control, entorno, pub)
        raise
    if errores:
        descartar(control, entorno, pub)
        raise ValidacionFallida(f"publicación {pub}: " + "; ".join(errores))
    control.estado_publicacion(pub, "PREPARADA")
    print(f"validar_staging: publicación {pub} PREPARADA")


def errores_staging(spark, control: Control, entorno: Entorno, pub: int) -> list[str]:
    """Las reglas que no se cumplen, con su primer ejemplo. Vacía si el staging es publicable."""
    from pyspark.sql import functions as F

    from medicitas_olap.transformacion import claves, scd2
    from medicitas_olap.transformacion.dimensiones import DIMENSIONES

    partes = control.particiones(pub)
    errores: list[str] = []

    def leer(tabla: str, particion: str, ruta: str):
        """Una partición (o una tabla sin particiones), con su columna de partición agregada desde el nombre."""
        columnas = catalogo.columnas(tabla)
        if not particion:
            return spark.read.schema(_esquema(columnas)).parquet(uri(ruta))
        columna, valor = particion.split("=", 1)
        sin_particion = [(n, t) for n, t in columnas if n != columna]
        return spark.read.schema(_esquema(sin_particion)).parquet(uri(ruta)).withColumn(
            columna, F.lit(valor).cast(dict(columnas)[columna])
        )

    def primero(df, descripcion: str) -> None:
        fila = df.limit(1).collect()
        if fila:
            errores.append(f"{descripcion}: {fila[0].asDict()}")

    # Conteos: lo escrito en staging coincide con lo que la transformación registró en ctl.
    if partes:
        escritas = reduce(lambda a, b: a.unionByName(b), [
            leer(p["tabla"], p["particion"], entorno.ruta_staging(pub, p["tabla"], p["particion"]))
            .select(F.lit(p["tabla"]).alias("tabla"), F.lit(p["particion"]).alias("particion"))
            for p in partes
        ])
        contadas = {(f["tabla"], f["particion"]): f["count"] for f in escritas.groupBy("tabla", "particion").count().collect()}
        for p in partes:
            escritas_parte = contadas.get((p["tabla"], p["particion"]), 0)
            if escritas_parte != p["filas"]:
                errores.append(f"conteo: {p['tabla']} {p['particion']} tiene {escritas_parte} filas y ctl dice {p['filas']}")

    # Lo que quedaría publicado: cada partición desde staging si la publicación la trae; si no, la vigente
    # DEL MISMO ENTORNO (ctl es compartido entre wh y wh_perf; filtrar por dir_base evita cruzar entornos).
    def resultante(tabla: str):
        rutas = {**_vigentes_entorno(control, entorno, tabla),
                 **{p["particion"]: entorno.ruta_staging(pub, tabla, p["particion"]) for p in partes if p["tabla"] == tabla}}
        if not rutas:
            return spark.createDataFrame([], _esquema(catalogo.columnas(tabla)))
        return reduce(lambda a, b: a.unionByName(b), [leer(tabla, particion, ruta) for particion, ruta in rutas.items()])

    hecho = resultante("fact_cita").cache()
    dims = {tabla: resultante(tabla).cache()
            for tabla in ("dim_clinica", "dim_servicio", "dim_profesional", "dim_fecha", "dim_estado")}
    try:
        primero(hecho.groupBy("clinica_id", "cita_id").count().where("count > 1"), "cita repetida en el hecho")
        primero(hecho.where(reduce(lambda a, b: a | b, [F.col(c).isNull() for c in OBLIGATORIOS]))
                .select("clinica_id", "cita_id", "mes_atencion"), "campo obligatorio nulo")
        for columna, (dim, sk) in REFERENCIAS.items():
            primero(hecho.join(dims[dim], hecho[columna] == dims[dim][sk], "left_anti").select("cita_id", columna),
                    f"{columna} sin fila en {dim}")
        try:
            claves.validar_unicidad([
                (d.tabla, dims[d.tabla], d.sk, [*d.clave, "vigente_desde"] if d.scd2 else list(d.clave))
                for d in DIMENSIONES.values()
            ])
            scd2.validar_vigencias(dims["dim_profesional"])
        except Exception as error:  # ColisionSK o VigenciaInvalida: se informa junto con las demás reglas
            errores.append(f"{type(error).__name__}: {error}")
        version = dims["dim_profesional"].select("profesional_sk", "vigente_desde", "vigente_hasta")
        cubre = (F.col("vigente_desde") <= F.col("creada_en_utc")) & (F.col("creada_en_utc") < F.col("vigente_hasta"))
        primero(hecho.join(version, "profesional_sk", "left").where(~F.coalesce(cubre, F.lit(False)))
                .select("cita_id", "profesional_sk", "creada_en_utc"), "la versión del profesional no cubre la creación")

        # Conservación: toda cita que ya estaba publicada en un mes que se reemplaza sigue en el hecho, sin
        # retroceder de versión. Una cita que cambió de mes sigue presente (en el otro mes), así que también cumple.
        vigentes = _vigentes_entorno(control, entorno, "fact_cita")
        reemplazados = [p["particion"] for p in partes if p["tabla"] == "fact_cita" and p["particion"] in vigentes]
        if reemplazados:
            previas = reduce(lambda a, b: a.unionByName(b), [leer("fact_cita", m, vigentes[m]) for m in reemplazados])
            nuevas = hecho.select("clinica_id", "cita_id", F.col("version_aplicada").alias("version_nueva"))
            primero(previas.join(nuevas, ["clinica_id", "cita_id"], "left")
                    .where(F.col("version_nueva").isNull() | (F.col("version_nueva") < F.col("version_aplicada")))
                    .select("clinica_id", "cita_id", "mes_atencion", "version_aplicada", "version_nueva"),
                    "conservación: una cita publicada desaparece o retrocede de versión")
    finally:
        hecho.unpersist()
        for df in dims.values():
            df.unpersist()
    return errores


def _esquema(columnas: list[tuple[str, str]]) -> str:
    return ", ".join(f"`{nombre}` {tipo}" for nombre, tipo in columnas)


def descartar(control: Control, entorno: Entorno, pub: int) -> None:
    """La publicación no llegó a tocar el warehouse: se borra su staging y queda FALLIDA."""
    shutil.rmtree(Path(entorno.staging) / nombre_publicacion(pub), ignore_errors=True)
    control.estado_publicacion(pub, "FALLIDA")


# --- 2 a 4. Publicación (PyHive y sistema de archivos) ---------------------------------------------------------


def publicar(control: Control, entorno: Entorno, pub: int | None = None) -> int:
    """Publica la publicación PREPARADA (o la indicada): compuerta, particiones, verificación y apertura."""
    with exclusion_etl(control):
        datos = control.publicacion(pub) if pub else control.publicacion_en_curso()
        if datos is None or datos["estado"] != "PREPARADA":
            raise PublicacionNoPreparada(f"no hay una publicación PREPARADA ({datos and datos['estado']})")
        pub = datos["publicacion_id"]
        cerrar_compuerta(control, entorno, pub)
        aplicar_particiones(control, entorno, pub)
        verificar_y_abrir(control, entorno, pub)
    return pub


def cerrar_compuerta(control: Control, entorno: Entorno, pub: int) -> None:
    """PUBLICANDO, vistas bloqueadas, caché de Superset invalidada y consultas en curso terminadas (o 60 s)."""
    control.estado_publicacion(pub, "PUBLICANDO")
    bloquear_vistas(entorno, pub)
    superset_cache.invalidar()
    drenar()


def bloquear_vistas(entorno: Entorno, pub: int) -> None:
    for vista in catalogo.vistas():
        thrift.ejecutar(catalogo.vista_bloqueada(vista, entorno, MENSAJE.format(pub=pub)))
    print(f"publicar: compuerta cerrada en {entorno.base_bi} (publicación {pub})")


def abrir_vistas(entorno: Entorno) -> None:
    for vista in catalogo.vistas():
        thrift.ejecutar(catalogo.vista_normal(vista, entorno))


def drenar(maximo_s: float = DRENAJE_MAXIMO_S) -> bool:
    """Espera a que Thrift no tenga consultas RUNNING, según la API REST de su UI. True si quedó vacío a tiempo.

    No es indispensable para la corrección: las versiones viejas no se borran al publicar, así que una consulta que
    ya estaba corriendo termina de leer la suya. Sirve para que nadie lea a medias el cambio de las particiones.
    """
    base = os.environ.get("THRIFT_UI_URL", f"http://{thrift.HOST}:4040").rstrip("/")
    try:
        aplicacion = _json(f"{base}/api/v1/applications")[0]["id"]
    except (OSError, ValueError, IndexError, KeyError) as error:
        print(f"publicar: no se pudo consultar la UI de Thrift ({error}); se sigue sin drenaje")
        return False
    limite = time.monotonic() + maximo_s
    while True:
        ejecuciones = _json(f"{base}/api/v1/applications/{aplicacion}/sql?details=false&offset=0&length=100000")
        en_curso = [e["id"] for e in ejecuciones if e.get("status") == "RUNNING"]
        if not en_curso:
            return True
        if time.monotonic() > limite:
            print(f"publicar: siguen {len(en_curso)} consultas en Thrift tras {maximo_s} s; se sigue igual")
            return False
        time.sleep(1)


def _json(url: str):
    with urllib.request.urlopen(url, timeout=10) as respuesta:
        return json.load(respuesta)


def _vigentes_entorno(control: Control, entorno: Entorno, tabla: str) -> dict[str, str]:
    """Ubicaciones vigentes en ctl del entorno indicado (wh o wh_perf). El filtro lo hace la consulta, antes de elegir
    la última publicación de cada partición (ver Control.ubicaciones_vigentes)."""
    return control.ubicaciones_vigentes(tabla, prefijo=f"{entorno.dir_base}/")


def ubicacion_vigente(control: Control, entorno: Entorno, tabla: str, particion: str) -> str | None:
    """Dónde está publicada hoy la partición: None si es nueva. Una tabla sin particiones nunca publicada apunta a
    su propia carpeta (la ubicación con que la creó el catálogo)."""
    vigente = _vigentes_entorno(control, entorno, tabla).get(particion)
    if vigente is None and not particion:
        return f"{entorno.dir_base}/{tabla}"
    return vigente


def aplicar_particiones(control: Control, entorno: Entorno, pub: int) -> None:
    """Mueve y aplica cada partición PENDIENTE o MOVIDA. Idempotente: retoma donde quedó."""
    pendientes = [p for p in control.particiones(pub) if p["estado"] in ("PENDIENTE", "MOVIDA")]
    for indice, parte in enumerate(pendientes):
        tabla, particion, destino = parte["tabla"], parte["particion"], Path(parte["ubicacion_nueva"])
        if parte["estado"] == "PENDIENTE":
            control.anotar_anterior(pub, tabla, particion, ubicacion_vigente(control, entorno, tabla, particion))
            origen = Path(entorno.ruta_staging(pub, tabla, particion))
            if origen.is_dir():
                destino.parent.mkdir(parents=True, exist_ok=True)
                os.rename(origen, destino)
            elif not destino.is_dir():  # ni en staging ni movida: se perdió
                raise StagingDanado(f"publicación {pub}: falta {origen}")
            control.marcar_particion(pub, tabla, particion, "MOVIDA")
        apuntar(entorno, tabla, particion, str(destino))
        control.marcar_particion(pub, tabla, particion, "APLICADA")
        if indice == 0:
            punto_de_falla("publicacion.tras_primera_particion")


def apuntar(entorno: Entorno, tabla: str, particion: str, ubicacion: str | None) -> None:
    """El metastore pasa a leer la tabla o la partición desde ubicacion. None borra la partición (no existía)."""
    nombre = f"{entorno.base_hive}.{tabla}"
    if not particion:
        thrift.ejecutar(f"ALTER TABLE {nombre} SET LOCATION '{uri(ubicacion)}'")
        return
    columna, valor = particion.split("=", 1)
    especificacion = f"{columna}='{valor}'"
    if ubicacion is None:
        thrift.ejecutar(f"ALTER TABLE {nombre} DROP IF EXISTS PARTITION ({especificacion})")
        return
    thrift.ejecutar(f"ALTER TABLE {nombre} ADD IF NOT EXISTS PARTITION ({especificacion}) LOCATION '{uri(ubicacion)}'")
    thrift.ejecutar(f"ALTER TABLE {nombre} PARTITION ({especificacion}) SET LOCATION '{uri(ubicacion)}'")


def verificar_y_abrir(control: Control, entorno: Entorno, pub: int) -> None:
    """Recuenta en una sesión nueva, registra meta_carga y meta_ejecucion, abre la compuerta y marca COMPLETADA."""
    partes = control.particiones(pub)
    contadas = recontar(entorno, partes)
    distintas = [f"{p['tabla']} {p['particion']}: {contadas.get((p['tabla'], p['particion']), 0)} != {p['filas']}"
                 for p in partes if contadas.get((p["tabla"], p["particion"]), 0) != p["filas"]]
    if distintas:
        raise VerificacionFallida(f"publicación {pub}: " + "; ".join(distintas))
    for parte in partes:
        control.marcar_particion(pub, parte["tabla"], parte["particion"], "VERIFICADA")

    registrar_meta(control, entorno, pub)
    punto_de_falla("publicacion.antes_abrir")
    abrir_vistas(entorno)
    control.estado_publicacion(pub, "COMPLETADA")
    control.marcar_lotes_aplicados(pub)
    shutil.rmtree(Path(entorno.staging) / nombre_publicacion(pub), ignore_errors=True)
    superset_cache.invalidar()  # si falla, falla la tarea: los tableros seguirían mostrando datos viejos
    print(f"publicar: publicación {pub} COMPLETADA; compuerta abierta en {entorno.base_bi}")


def recontar(entorno: Entorno, partes: list[dict]) -> dict[tuple[str, str], int]:
    """Filas por (tabla, partición) de la publicación, en UNA consulta y en una sesión nueva de Thrift."""
    consultas = []
    for tabla in sorted({p["tabla"] for p in partes}):
        nombre = f"{entorno.base_hive}.{tabla}"
        columna = (catalogo.particion(tabla) or [None])[0]
        if columna is None:
            consultas.append(f"SELECT '{tabla}', '', count(*) FROM {nombre}")
            continue
        valores = ", ".join(f"'{p['particion'].split('=', 1)[1]}'" for p in partes if p["tabla"] == tabla)
        consultas.append(
            f"SELECT '{tabla}', concat('{columna}=', CAST({columna} AS STRING)), count(*) FROM {nombre} "
            f"WHERE CAST({columna} AS STRING) IN ({valores}) GROUP BY {columna}"
        )
    if not consultas:
        return {}
    return {(tabla, particion): filas for tabla, particion, filas in thrift.consultar(" UNION ALL ".join(consultas))}


def registrar_meta(control: Control, entorno: Entorno, pub: int) -> None:
    """Escribe la partición publicacion_id=<pub> de meta_carga y de meta_ejecucion y la registra en el metastore.

    Se escribe con pyarrow (sin Spark) en el contenedor de los jobs; Thrift no puede hacer INSERT porque monta el
    volumen de solo lectura. Reescribirla da lo mismo: la recuperación puede repetir este paso.
    """
    datos = control.publicacion(pub)
    lotes = control.lotes_de(pub)
    del_oltp = [lote for lote in lotes if lote["modo"] != "inyeccion" and lote["hasta_seq"] is not None]
    corte = max(del_oltp, key=lambda lote: lote["hasta_seq"]) if del_oltp else None
    metricas = control.metricas(datos["run_id"]) if datos["run_id"] else []
    exitosa = [m for m in metricas if m["tarea"] == "transformar" and m["estado"] == "EXITOSA"]
    transformacion = exitosa[-1] if exitosa else {}
    conteos = ("leidos", "aplicados", "sin_cambio", "duplicados", "obsoletos", "conflictos", "cuarentena", "inferidos")
    carga = {
        "lotes": ",".join(str(lote["lote_id"]) for lote in lotes),
        "corte_hasta_seq": corte["hasta_seq"] if corte else None,
        "corte_en": corte["corte_en"] if corte else None,
        "completada_en": datetime.now(timezone.utc),
        **{c: transformacion.get(c) for c in conteos},
    }
    ejecucion = [
        {**{c: m[c] for c in ("run_id", "tarea", "intento", "inicio", "fin", "leidos", "aplicados", "cuarentena",
                               "estado")},
         "duracion_s": (m["fin"] - m["inicio"]).total_seconds()}
        for m in metricas
    ]
    for tabla, filas in (("meta_carga", [carga]), ("meta_ejecucion", ejecucion)):
        carpeta = Path(entorno.dir_base, tabla, f"publicacion_id={pub}")
        _escribir_parquet(tabla, filas, carpeta / "parte-0.parquet")
        apuntar(entorno, tabla, f"publicacion_id={pub}", str(carpeta))


_TIPOS_ARROW = {"BIGINT": "int64", "INT": "int32", "DOUBLE": "float64", "STRING": "string"}


def _escribir_parquet(tabla: str, filas: list[dict], destino: Path) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    particion = catalogo.particion(tabla)
    campos = [
        pa.field(nombre, pa.timestamp("us", tz="UTC") if tipo == "TIMESTAMP" else getattr(pa, _TIPOS_ARROW[tipo])())
        for nombre, tipo in catalogo.columnas(tabla) if nombre not in particion
    ]
    tabla_arrow = pa.Table.from_pylist([{c.name: fila.get(c.name) for c in campos} for fila in filas],
                                       schema=pa.schema(campos))
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_suffix(".tmp")
    pq.write_table(tabla_arrow, temporal)
    os.replace(temporal, destino)  # el archivo aparece completo o no aparece


# --- Retención de versiones ------------------------------------------------------------------------------------


def limpiar_versiones(entorno: Entorno, conservar: int = 3) -> list[Path]:
    """Borra las carpetas de versión viejas: deja las `conservar` más nuevas de cada tabla o partición y, siempre, la
    que el metastore tiene vigente. Devuelve las borradas.

    Se pregunta al metastore (y no a ctl) qué está vigente: es lo que de verdad leen las consultas.
    """
    vigentes = {u.removeprefix("file:").rstrip("/") for u in ubicaciones_metastore(entorno)}
    borradas: list[Path] = []
    for carpeta_tabla in sorted(p for p in Path(entorno.dir_base).iterdir() if p.is_dir()):
        contenedores = [carpeta_tabla, *(c for c in carpeta_tabla.iterdir() if c.is_dir() and "=" in c.name)]
        for contenedor in contenedores:
            versiones = sorted((v for v in contenedor.iterdir() if v.is_dir() and _VERSION.fullmatch(v.name)),
                               reverse=True)
            for version in versiones[conservar:]:
                if str(version) not in vigentes:
                    shutil.rmtree(version)
                    borradas.append(version)
    print(f"limpiar_versiones: {len(borradas)} carpetas borradas en {entorno.dir_base}")
    return borradas


def ubicaciones_metastore(entorno: Entorno) -> list[str]:
    """La ubicación de cada tabla y de cada partición de la base, según el metastore."""
    ubicaciones = []
    for tabla in catalogo.tablas():
        nombre = f"{entorno.base_hive}.{tabla}"
        ubicaciones.append(catalogo.describir(tabla, entorno.base_hive).detalle["Location"])
        if catalogo.particion(tabla):
            for (particion,) in thrift.consultar(f"SHOW PARTITIONS {nombre}"):
                columna, valor = particion.split("=", 1)
                filas = thrift.consultar(f"DESCRIBE FORMATTED {nombre} PARTITION ({columna}='{valor}')")
                ubicaciones += [f[1].strip() for f in filas if (f[0] or "").strip() == "Location"]
    return ubicaciones
