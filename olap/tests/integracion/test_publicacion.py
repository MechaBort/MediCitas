"""Etapa 8: publicación con compuerta, bitácora por partición y recuperación (E2-8, CA4).

Corre contra el metastore y el Thrift Server reales, con bases Hive propias de cada prueba (wh_p<id> y bi_p<id>) en el
volumen compartido, para no tocar wh ni bi. El staging lo arma preparar(): hace a mano lo que haría la transformación
(Etapa 6), que es escribir particiones COMPLETAS del hecho y todas las dimensiones y registrarlas en ctl. Así cada
prueba ejercita solo el protocolo de publicación y dura segundos, no minutos.
    docker compose --profile test run --rm olap-tests tests/integracion/test_publicacion.py

test_bloqueo_persiste_tras_reinicio no corre sola: la orquesta scripts/etapa2/reinicio-ca1.sh, que reinicia el
metastore y el Thrift Server entre sus dos fases.
"""

from __future__ import annotations

import json
import os
import shutil
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

import psycopg
import pytest

from medicitas_olap import catalogo, ctl, publicacion, recuperacion, thrift
from medicitas_olap.config import RAIZ_DATOS, RAIZ_WAREHOUSE, Entorno, nombre_version
from medicitas_olap.ctl import Control
from medicitas_olap.fallas import FallaInyectada
from medicitas_olap.inyeccion import inyectar_lote
from medicitas_olap.transformacion import dimensiones
from medicitas_olap.transformacion.ejecutar import esquema, transformar
from tests.conftest import CTL_DSN
from tests.unit.crudo import cita

BLOQUEADA = "publicación en curso"
ESTADO_SK = {estado: sk for sk, estado, _ in dimensiones.ESTADOS}


# --- Entorno y datos ------------------------------------------------------------------------------------------


def nuevo_entorno(sufijo: str) -> Entorno:
    return Entorno("prueba", f"wh_p{sufijo}", f"{RAIZ_DATOS}/pruebas/{sufijo}", f"bi_p{sufijo}")


def borrar_entorno(entorno: Entorno) -> None:
    """Borra primero las carpetas (son del usuario de las pruebas) y después las bases: el metastore no puede borrar
    nada en el volumen, que monta de solo lectura."""
    shutil.rmtree(entorno.raiz, ignore_errors=True)
    shutil.rmtree(entorno.dir_base, ignore_errors=True)
    shutil.rmtree(f"{RAIZ_WAREHOUSE}/{entorno.base_bi}.db", ignore_errors=True)
    for base in (entorno.base_bi, entorno.base_hive):
        thrift.ejecutar(f"DROP DATABASE IF EXISTS {base} CASCADE")


@pytest.fixture
def entorno():
    entorno = nuevo_entorno(uuid.uuid4().hex[:8])
    catalogo.crear(entorno)
    yield entorno
    borrar_entorno(entorno)


def hecho(cita_id: int, mes: str, version: int = 1, estado: str = "reservada") -> dict:
    """Una fila de fact_cita válida, el día 10 del mes, del único profesional, servicio y clínica de las pruebas."""
    anio, numero = (int(x) for x in mes.split("-"))
    dia = date(anio, numero, 10)
    inicio = datetime(anio, numero, 10, 15, 0)
    creada = datetime(2024, 12, 1, 12, 0)
    fila = {nombre: None for nombre, _ in catalogo.columnas("fact_cita")}
    fila.update(
        clinica_id=1, cita_id=cita_id, profesional_id=100, servicio_id=10, clinica_sk=11, servicio_sk=21,
        profesional_sk=31, fecha_atencion_sk=int(dia.strftime("%Y%m%d")), fecha_creacion_sk=20241201,
        estado_sk=ESTADO_SK[estado], estado=estado, atencion_inicio_utc=inicio,
        atencion_fin_utc=inicio + timedelta(minutes=30), atencion_inicio_local=inicio - timedelta(hours=6),
        fecha_atencion=dia, creada_en_utc=creada, fecha_creacion=creada.date(), es_originada_por_reprogramacion=0,
        anticipacion_horas=(inicio - creada).total_seconds() / 3600, version_aplicada=version,
        hash_contenido=f"h{cita_id}-{version}", lote_aplicado=1, mes_atencion=mes,
        **{f"es_{e}": int(e == estado) for e in ESTADO_SK},
    )
    return fila


DIMENSIONES = {
    "dim_clinica": [dict(clinica_sk=11, clinica_id=1, codigo="CR-SJ-001", nombre="Clínica San José",
                         zona_horaria="America/Costa_Rica", activa=True, es_inferido=False)],
    "dim_servicio": [dict(servicio_sk=21, servicio_id=10, clinica_id=1, nombre="Consulta general", duracion_min=30,
                          especialidad_id=1, especialidad="Medicina general", activo=True, es_inferido=False)],
    "dim_profesional": [dict(profesional_sk=31, profesional_id=100, clinica_id=1, nombre_mostrado="Dra. Ana Mora",
                             especialidades="Medicina general", activo=True, atributos_hash=1,
                             vigente_desde=datetime(1900, 1, 1), vigente_hasta=datetime(9999, 12, 31),
                             es_actual=True, es_inferido=False)],
}


def preparar(spark, control: Control, entorno: Entorno, hechos: list[dict], meses: list[str] | None = None) -> int:
    """Deja una publicación con su staging escrito, como la deja la transformación (en PREPARANDO).

    hechos son las filas COMPLETAS de los meses afectados (meses: los de hechos si no se indican; un mes sin filas
    queda como carpeta vacía). Las dimensiones se escriben siempre, enteras, igual que en la transformación.
    """
    pub = control.crear_publicacion(f"prueba-{uuid.uuid4().hex[:6]}", [])
    meses = sorted({h["mes_atencion"] for h in hechos}) if meses is None else meses
    registro: list[tuple[str, str, int]] = []
    if meses:
        df = spark.createDataFrame(hechos, esquema("fact_cita"))
        df.write.partitionBy("mes_atencion").parquet(f"file:{entorno.ruta_staging(pub, 'fact_cita')}")
        for mes in meses:
            Path(entorno.ruta_staging(pub, "fact_cita", f"mes_atencion={mes}")).mkdir(parents=True, exist_ok=True)
            registro.append(("fact_cita", f"mes_atencion={mes}", sum(h["mes_atencion"] == mes for h in hechos)))
    tablas = {nombre: spark.createDataFrame(filas, esquema(nombre)) for nombre, filas in DIMENSIONES.items()}
    tablas["dim_fecha"] = dimensiones.dim_fecha(spark, date(2024, 1, 1), date(2026, 12, 31))
    tablas["dim_estado"] = dimensiones.dim_estado(spark)
    for nombre, df in tablas.items():
        df.coalesce(1).write.parquet(f"file:{entorno.ruta_staging(pub, nombre)}")
        registro.append((nombre, "", df.count()))
    for tabla, particion, filas in registro:
        control.registrar_particion(pub, tabla, particion, None, entorno.ruta_publicada(pub, tabla, particion), filas)
    return pub


def publicar(spark, control: Control, entorno: Entorno, hechos: list[dict], meses: list[str] | None = None) -> int:
    """Prepara, valida y publica: lo que hará el DAG con transformar, validar_staging y publicar."""
    pub = preparar(spark, control, entorno, hechos, meses)
    publicacion.validar_staging(spark, control, entorno, pub)
    publicacion.publicar(control, entorno, pub)
    return pub


def citas(entorno: Entorno) -> list[tuple]:
    """Lo que ve un lector en bi.v_citas, ordenado: (cita_id, mes, estado)."""
    return sorted(thrift.consultar(f"SELECT cita_id, mes_atencion, estado FROM {entorno.base_bi}.v_citas"))


def ubicacion(entorno: Entorno, particion: str) -> str:
    columna, valor = particion.split("=")
    filas = thrift.consultar(f"DESCRIBE FORMATTED {entorno.base_hive}.fact_cita PARTITION ({columna}='{valor}')")
    return next(fila[1].strip() for fila in filas if (fila[0] or "").strip() == "Location")


def bloqueada(entorno: Entorno, consulta: str = "SELECT count(*) FROM {bi}.v_citas") -> bool:
    try:
        thrift.consultar(consulta.format(bi=entorno.base_bi))
    except Exception as error:  # PyHive envuelve el error del servidor
        assert BLOQUEADA in str(error), error
        return True
    return False


# Tres meses publicados (A, B y C) y una segunda publicación que toca A y B: agrega la cita 5 a A y cancela la 3 en B.
INICIAL = [hecho(1, "2025-01"), hecho(2, "2025-01"), hecho(3, "2025-02"), hecho(4, "2025-03")]
SEGUNDA = [hecho(1, "2025-01"), hecho(2, "2025-01"), hecho(5, "2025-01"), hecho(3, "2025-02", 2, "cancelada")]
ESPERADO_SEGUNDA = [(1, "2025-01", "reservada"), (2, "2025-01", "reservada"), (3, "2025-02", "cancelada"),
                    (4, "2025-03", "reservada"), (5, "2025-01", "reservada")]


# --- Pruebas --------------------------------------------------------------------------------------------------


@pytest.mark.req("E2-8")
def test_publicacion_normal_actualiza_y_abre(spark, control, entorno):
    """Publicar mueve cada partición a su versión, verifica, registra meta_carga y deja las vistas abiertas."""
    pub1 = publicar(spark, control, entorno, INICIAL)
    pub2 = publicar(spark, control, entorno, SEGUNDA)

    assert citas(entorno) == ESPERADO_SEGUNDA
    assert control.publicacion(pub2)["estado"] == "COMPLETADA"
    partes = control.particiones(pub2)
    assert all(p["estado"] == "VERIFICADA" for p in partes)
    anterior = {p["particion"]: p["ubicacion_anterior"] for p in partes if p["tabla"] == "fact_cita"}
    assert anterior == {
        "mes_atencion=2025-01": entorno.ruta_publicada(pub1, "fact_cita", "mes_atencion=2025-01"),
        "mes_atencion=2025-02": entorno.ruta_publicada(pub1, "fact_cita", "mes_atencion=2025-02"),
    }
    assert ubicacion(entorno, "mes_atencion=2025-01").endswith(nombre_version(pub2))
    assert ubicacion(entorno, "mes_atencion=2025-03").endswith(nombre_version(pub1)), "un mes no tocado no se mueve"
    assert not Path(entorno.staging, f"p{pub2:06d}").exists(), "el staging se borra al completar"
    cargas = thrift.consultar(
        f"SELECT publicacion_id, completada_en IS NOT NULL FROM {entorno.base_hive}.meta_carga ORDER BY publicacion_id"
    )
    assert cargas == [(pub1, True), (pub2, True)]
    assert thrift.consultar(f"SELECT DISTINCT publicacion_id FROM {entorno.base_bi}.v_ultima_carga") == [(pub2,)]


@pytest.mark.req("E2-8")
def test_vista_bloqueada_falla_en_toda_forma_de_consulta(spark, control, entorno):
    """Con la compuerta cerrada falla toda consulta a bi (también con el hecho vacío) y DESCRIBE no cambia."""
    antes = {v: thrift.consultar(f"DESCRIBE {entorno.base_bi}.{v}") for v in catalogo.vistas()}
    pub = preparar(spark, control, entorno, [])
    publicacion.validar_staging(spark, control, entorno, pub)

    publicacion.cerrar_compuerta(control, entorno, pub)

    for consulta in (
        "SELECT * FROM {bi}.v_citas",
        "SELECT count(*) FROM {bi}.v_citas",
        "SELECT cita_id FROM {bi}.v_citas WHERE clinica_codigo = 'CR-SJ-001'",
        "SELECT DISTINCT estado FROM {bi}.v_citas",
        "SELECT count(*) FROM {bi}.v_ultima_carga",
        "SELECT count(*) FROM {bi}.v_calidad",
    ):
        assert bloqueada(entorno, consulta), consulta
    assert {v: thrift.consultar(f"DESCRIBE {entorno.base_bi}.{v}") for v in catalogo.vistas()} == antes

    assert recuperacion.recuperar(control, entorno) == "COMPLETADA"
    assert not bloqueada(entorno)


@pytest.mark.req("E2-8", "CA4")
def test_falla_tras_primera_particion_bloquea_consultas(spark, control, entorno, monkeypatch):
    """Una caída a mitad de la publicación deja bi bloqueada; recuperar completa el cambio sin perder citas ajenas."""
    publicar(spark, control, entorno, INICIAL)
    pub2 = preparar(spark, control, entorno, SEGUNDA)
    publicacion.validar_staging(spark, control, entorno, pub2)
    monkeypatch.setenv("MEDICITAS_FALLA", "publicacion.tras_primera_particion")

    with pytest.raises(FallaInyectada):
        publicacion.publicar(control, entorno, pub2)

    assert bloqueada(entorno)
    assert control.publicacion(pub2)["estado"] == "PUBLICANDO"
    monkeypatch.delenv("MEDICITAS_FALLA")
    assert recuperacion.recuperar(control, entorno) == "COMPLETADA"
    assert citas(entorno) == ESPERADO_SEGUNDA, "la cita 4 (mes C, ajeno al lote) sigue y los cambios están completos"
    assert recuperacion.recuperar(control, entorno) == "NADA"


@pytest.mark.req("E2-8", "CA4")
def test_reversion_si_staging_danado(spark, control, entorno, monkeypatch):
    """Si tras la caída falta parte del staging, recuperar vuelve todo a la publicación anterior y abre."""
    publicar(spark, control, entorno, INICIAL)
    antes = citas(entorno)
    pub2 = preparar(spark, control, entorno, SEGUNDA)
    publicacion.validar_staging(spark, control, entorno, pub2)
    monkeypatch.setenv("MEDICITAS_FALLA", "publicacion.tras_primera_particion")
    with pytest.raises(FallaInyectada):
        publicacion.publicar(control, entorno, pub2)
    pendiente = next(p for p in control.particiones(pub2) if p["estado"] == "PENDIENTE")
    shutil.rmtree(entorno.ruta_staging(pub2, pendiente["tabla"], pendiente["particion"]))
    monkeypatch.delenv("MEDICITAS_FALLA")

    assert recuperacion.recuperar(control, entorno) == "REVERTIDA"

    assert citas(entorno) == antes
    assert control.publicacion(pub2)["estado"] == "REVERTIDA"
    assert not Path(entorno.staging, f"p{pub2:06d}").exists()
    assert control.publicacion_en_curso() is None


@pytest.mark.req("E2-8")
def test_validacion_rechaza_staging_que_pierde_citas(spark, control, entorno):
    """Si una partición nueva perdió una cita que ya estaba publicada, validar_staging la rechaza sin efectos."""
    publicar(spark, control, entorno, INICIAL)
    antes = citas(entorno)
    pub2 = preparar(spark, control, entorno, [hecho(1, "2025-01")])  # falta la cita 2 de 2025-01

    with pytest.raises(publicacion.ValidacionFallida, match="2025-01"):
        publicacion.validar_staging(spark, control, entorno, pub2)

    assert control.publicacion(pub2)["estado"] == "FALLIDA"
    assert not Path(entorno.staging, f"p{pub2:06d}").exists()
    assert citas(entorno) == antes


@pytest.mark.req("CA4")
def test_falla_en_transformacion_sin_efectos_visibles(spark, control, entorno, monkeypatch, tmp_path):
    """Si la transformación falla, los lectores siguen viendo lo publicado, sin bloqueo, y el lote sigue pendiente."""
    publicar(spark, control, entorno, INICIAL)
    antes = citas(entorno)
    origen = tmp_path / "lote"
    origen.mkdir()
    (origen / "citas.jsonl").write_text(json.dumps(cita(9)) + "\n", encoding="utf-8")
    lote_id = inyectar_lote(origen, control, "prueba", Path(entorno.raw))
    monkeypatch.setenv("MEDICITAS_FALLA", "transformacion.staging_parcial")

    with pytest.raises(FallaInyectada):
        transformar(spark, control, "prueba", entorno)

    assert citas(entorno) == antes
    assert control.publicacion_en_curso() is None
    assert control.lotes_pendientes() == [lote_id]
    assert recuperacion.recuperar(control, entorno) == "NADA"


@pytest.mark.req("E2-6", "E2-8")
def test_lote_vacio_publica_solo_meta(spark, control, entorno):
    """Una publicación sin meses afectados no mueve el hecho: solo agrega su fila en meta_carga."""
    pub1 = publicar(spark, control, entorno, INICIAL)
    antes = citas(entorno)

    pub2 = publicar(spark, control, entorno, [])

    assert citas(entorno) == antes
    assert all(ubicacion(entorno, f"mes_atencion={m}").endswith(nombre_version(pub1)) for m in ("2025-01", "2025-03"))
    assert thrift.consultar(f"SELECT publicacion_id FROM {entorno.base_hive}.meta_carga ORDER BY 1") == [(pub1,), (pub2,)]


@pytest.mark.req("E2-8")
def test_limpieza_no_borra_ubicaciones_vigentes(spark, control, entorno):
    """limpiar_versiones borra las versiones viejas que el metastore ya no usa y nunca una vigente."""
    pub1 = publicar(spark, control, entorno, INICIAL)
    pub2 = publicar(spark, control, entorno, SEGUNDA)
    pub3 = publicar(spark, control, entorno, [hecho(1, "2025-01", 2, "atendida"), *SEGUNDA[1:3]])
    carpeta = Path(entorno.dir_base, "fact_cita", "mes_atencion=2025-01")
    assert sorted(p.name for p in carpeta.iterdir()) == [nombre_version(p) for p in (pub1, pub2, pub3)]

    borradas = publicacion.limpiar_versiones(entorno, conservar=2)

    assert sorted(p.name for p in carpeta.iterdir()) == [nombre_version(pub2), nombre_version(pub3)]
    assert Path(entorno.dir_base, "fact_cita", "mes_atencion=2025-03", nombre_version(pub1)).is_dir(), "vigente"
    assert Path(entorno.dir_base, "dim_clinica", nombre_version(pub1)) in borradas
    assert citas(entorno)[0] == (1, "2025-01", "atendida")


# --- CA1/CA4: el bloqueo sobrevive a un reinicio (lo orquesta scripts/etapa2/reinicio-ca1.sh) ---------------------

FASE = os.environ.get("MEDICITAS_REINICIO_FASE")


@pytest.mark.req("E2-8", "CA1", "CA4")
@pytest.mark.skipif(not FASE, reason="la corre scripts/etapa2/reinicio-ca1.sh, que reinicia servicios entre fases")
def test_bloqueo_persiste_tras_reinicio(spark, monkeypatch):
    """Fase 'cerrar': una caída deja bi bloqueada. Tras reiniciar metastore y Thrift, fase 'verificar': sigue
    bloqueada, y recuperar completa la publicación."""
    entorno, esquema_ctl = nuevo_entorno("reinicio"), "ctl_reinicio"
    if FASE == "cerrar":
        borrar_entorno(entorno)  # por si quedó algo de una corrida anterior interrumpida
        with psycopg.connect(CTL_DSN, autocommit=True) as conexion:
            conexion.execute(f"DROP SCHEMA IF EXISTS {esquema_ctl} CASCADE")
        ctl.migrar(CTL_DSN, esquema_ctl)
        control = Control(CTL_DSN, esquema_ctl)
        catalogo.crear(entorno)
        publicar(spark, control, entorno, INICIAL)
        pub2 = preparar(spark, control, entorno, SEGUNDA)
        publicacion.validar_staging(spark, control, entorno, pub2)
        monkeypatch.setenv("MEDICITAS_FALLA", "publicacion.tras_primera_particion")
        with pytest.raises(FallaInyectada):
            publicacion.publicar(control, entorno, pub2)
        assert bloqueada(entorno)
    else:
        control = Control(CTL_DSN, esquema_ctl)
        catalogo.crear(entorno)  # lo que hace olap-init en cada arranque: no debe abrir la compuerta
        assert bloqueada(entorno), "el bloqueo está en el metastore: sobrevive al reinicio"
        assert recuperacion.recuperar(control, entorno) == "COMPLETADA"
        assert citas(entorno) == ESPERADO_SEGUNDA
        borrar_entorno(entorno)
        with control.conectar() as conexion:
            conexion.execute(f"DROP SCHEMA {esquema_ctl} CASCADE")
