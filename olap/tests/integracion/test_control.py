"""Base de control del ETL (Etapa 3): punto de control, lotes, exclusión entre corridas y métricas.

Cada prueba usa un esquema de control propio y temporal (fixture `control`). Requiere olap-db:
    docker compose --profile test run --rm olap-tests tests/integracion/test_control.py
"""

from __future__ import annotations

from datetime import datetime, timezone

import psycopg
import pytest

from medicitas_olap import config, ctl, publicacion
from medicitas_olap.bloqueo import EjecucionSolapada, exclusion_etl
from medicitas_olap.fallas import FallaInyectada
from medicitas_olap.metricas import Conteos, ConteosInconsistentes
from tests.conftest import CTL_DSN

AHORA = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


def lote_cerrado(control: ctl.Control, hasta: int, modo: str = "incremental") -> int:
    lote_id, _ = control.crear_lote(modo, run_id="prueba")
    control.cerrar_lote(lote_id, hasta, AHORA, {"citas": 1}, f"/data/medicitas/raw/lote{lote_id:06d}")
    return lote_id


# --- Punto de control -----------------------------------------------------------------------------------------


@pytest.mark.req("E2-2")
def test_checkpoint_inicial_es_cero(control):
    assert control.checkpoint() == 0


@pytest.mark.req("E2-2", "E2-3")
def test_checkpoint_no_avanza_si_lote_no_listo(control):
    """Un lote escrito pero no validado (sigue EXTRAYENDO) no mueve el punto de control."""
    lote_cerrado(control, hasta=100, modo="inicial")
    assert control.checkpoint() == 0


@pytest.mark.req("E2-2", "E2-3")
def test_marcar_listo_avanza_checkpoint(control):
    lote_id = lote_cerrado(control, hasta=100, modo="inicial")
    control.marcar_lote_listo_y_avanzar(lote_id)
    assert control.checkpoint() == 100
    assert control.lote(lote_id)["estado"] == "LISTO"


@pytest.mark.req("E2-2", "E2-3", "CA4")
def test_falla_entre_lote_y_checkpoint_no_deja_estado_a_medias(control, monkeypatch):
    """Si el proceso cae justo después de marcar el lote y antes de mover el checkpoint, no queda ninguno de los dos."""
    lote_id = lote_cerrado(control, hasta=100, modo="inicial")
    monkeypatch.setenv("MEDICITAS_PERMITIR_FALLAS", "1")
    monkeypatch.setenv("MEDICITAS_FALLA", "ctl.entre_lote_y_checkpoint")
    with pytest.raises(FallaInyectada):
        control.marcar_lote_listo_y_avanzar(lote_id)
    assert control.lote(lote_id)["estado"] == "EXTRAYENDO"
    assert control.checkpoint() == 0
    monkeypatch.delenv("MEDICITAS_FALLA")
    control.marcar_lote_listo_y_avanzar(lote_id)  # el reintento completa ambos
    assert control.checkpoint() == 100


@pytest.mark.req("E2-2")
def test_lotes_siguientes_parten_del_checkpoint(control):
    primero = lote_cerrado(control, hasta=100, modo="inicial")
    control.marcar_lote_listo_y_avanzar(primero)
    segundo, desde = control.crear_lote("incremental")
    assert desde == 100
    control.cerrar_lote(segundo, 150, AHORA, {"citas": 3}, "/data/medicitas/raw/lote000002")
    control.marcar_lote_listo_y_avanzar(segundo)
    assert control.checkpoint() == 150
    assert control.lotes_pendientes() == [primero, segundo]


@pytest.mark.req("E2-2")
def test_ventana_no_contigua_se_rechaza(control):
    """Dos lotes creados sobre el mismo checkpoint: el segundo ya no empieza donde quedó el primero."""
    a = lote_cerrado(control, hasta=100, modo="incremental")
    b = lote_cerrado(control, hasta=120, modo="incremental")
    control.marcar_lote_listo_y_avanzar(a)
    with pytest.raises(ctl.LoteInvalido, match="no contigua"):
        control.marcar_lote_listo_y_avanzar(b)
    assert control.checkpoint() == 100
    assert control.lote(b)["estado"] == "EXTRAYENDO"


@pytest.mark.req("E2-3")
def test_lote_sin_cerrar_no_puede_marcarse_listo(control):
    lote_id, _ = control.crear_lote("inicial")
    with pytest.raises(ctl.LoteInvalido, match="no está cerrado"):
        control.marcar_lote_listo_y_avanzar(lote_id)


@pytest.mark.req("E2-3")
def test_lote_descartado_no_queda_pendiente(control):
    lote_id = lote_cerrado(control, hasta=100, modo="inicial")
    control.descartar_lote(lote_id, "manifiesto inválido")
    assert control.lote(lote_id)["estado"] == "DESCARTADO"
    assert control.lotes_pendientes() == []
    assert control.checkpoint() == 0


@pytest.mark.req("E2-4")
def test_segunda_carga_inicial_se_rechaza(control):
    control.marcar_lote_listo_y_avanzar(lote_cerrado(control, hasta=100, modo="inicial"))
    with pytest.raises(ctl.LoteInvalido, match="ya hubo una carga inicial"):
        control.crear_lote("inicial")


@pytest.mark.req("E2-3")
def test_lote_inyectado_no_mueve_checkpoint(control):
    control.marcar_lote_listo_y_avanzar(lote_cerrado(control, hasta=100, modo="inicial"))
    inyectado = lote_cerrado(control, hasta=0, modo="inyeccion")
    control.marcar_lote_listo_y_avanzar(inyectado)
    assert control.checkpoint() == 100
    assert inyectado in control.lotes_pendientes()


# --- Exclusión entre corridas ---------------------------------------------------------------------------------


@pytest.mark.req("E2-6")
def test_exclusion_etl_impide_solape(control):
    with exclusion_etl(control):
        with pytest.raises(EjecucionSolapada):
            with exclusion_etl(ctl.Control(CTL_DSN, control.esquema)):
                pass
    with exclusion_etl(control):  # liberado al salir del bloque
        pass


@pytest.mark.req("E2-6", "CA4")
def test_bloqueo_se_libera_si_el_proceso_muere(control):
    """Si la corrida que tiene el bloqueo muere (su sesión se corta), la siguiente puede tomarlo: no queda huérfano."""
    with exclusion_etl(control) as pid:
        with psycopg.connect(CTL_DSN, autocommit=True) as otra:
            assert otra.execute("SELECT pg_terminate_backend(%s)", (pid,)).fetchone()[0]
            for _ in range(50):  # el servidor tarda unos milisegundos en cerrar la sesión
                if not otra.execute("SELECT 1 FROM pg_stat_activity WHERE pid = %s", (pid,)).fetchone():
                    break
        with exclusion_etl(ctl.Control(CTL_DSN, control.esquema)):
            pass


# --- Métricas y migraciones -----------------------------------------------------------------------------------


@pytest.mark.req("E2-6")
def test_registrar_metrica(control):
    conteos = Conteos(leidos=10, aplicados=6, sin_cambio=1, duplicados=1, obsoletos=1, cuarentena=1)
    control.registrar_metrica("run-1", "transformar", conteos, AHORA, AHORA, "EXITOSA")
    with control.conectar() as conexion:
        fila = conexion.execute(
            "SELECT leidos, aplicados, cuarentena, estado FROM metrica_tarea WHERE run_id = 'run-1'"
        ).fetchone()
    assert fila == (10, 6, 1, "EXITOSA")


@pytest.mark.req("E2-6")
def test_metrica_exitosa_con_conteos_inconsistentes_se_rechaza(control):
    with pytest.raises(ConteosInconsistentes):
        control.registrar_metrica("run-2", "transformar", Conteos(leidos=10, aplicados=9), AHORA, AHORA, "EXITOSA")


@pytest.mark.req("E2-6")
def test_ejecucion_se_cierra_segun_el_ultimo_intento(control, monkeypatch):
    """La ejecución se cierra EXITOSA si el último intento de cada tarea salió bien (un reintento exitoso tapa la
    falla anterior) y FALLIDA si no. Una vez FALLIDA (la marca el vigilante), cerrarla otra vez no la cambia. El
    intento sale de AIRFLOW_CTX_TRY_NUMBER, que el BashOperator pone en el entorno del job."""
    control.iniciar_ejecucion("run-a", "incremental")
    assert control.ejecucion("run-a")["estado"] == "EN_CURSO"
    control.registrar_metrica("run-a", "extraer", Conteos(), AHORA, AHORA, "FALLIDA")
    monkeypatch.setenv("AIRFLOW_CTX_TRY_NUMBER", "2")
    control.registrar_metrica("run-a", "extraer", Conteos(), AHORA, AHORA, "EXITOSA")
    assert [m["intento"] for m in control.metricas("run-a")] == [1, 2]
    assert control.cerrar_ejecucion("run-a") == "EXITOSA"

    control.iniciar_ejecucion("run-b", "incremental")
    control.registrar_metrica("run-b", "aplicar_particiones", Conteos(), AHORA, AHORA, "FALLIDA", intento=3)
    assert control.cerrar_ejecucion("run-b") == "FALLIDA"

    control.iniciar_ejecucion("run-c", "incremental")
    assert control.cerrar_ejecucion("run-c", "FALLIDA") == "FALLIDA"  # el vigilante, antes que registrar_ejecucion
    assert control.cerrar_ejecucion("run-c") == "FALLIDA"
    assert control.ejecucion("run-c")["fin"] is not None


@pytest.mark.req("E2-11")
def test_migraciones_idempotentes(control):
    assert ctl.migrar(CTL_DSN, control.esquema) == []


# --- Ubicaciones vigentes por entorno ---------------------------------------------------------------------------


def _publicacion_completada(control: ctl.Control, entorno: config.Entorno, particiones) -> int:
    pub = control.crear_publicacion(f"prueba-{entorno.nombre}", [])
    for tabla, particion in particiones:
        control.registrar_particion(pub, tabla, particion, None, entorno.ruta_publicada(pub, tabla, particion), 1)
    control.estado_publicacion(pub, "COMPLETADA")
    return pub


@pytest.mark.req("E2-8", "CA4")
def test_ubicacion_vigente_no_la_tapa_otro_entorno(control):
    """ctl es uno solo para wh y wh_perf: una publicación de perf más reciente en la misma partición (las dimensiones
    usan '' en los dos) no le quita a wh su ubicación vigente, que es la que se anota para poder revertir."""
    principal, perf = config.ENTORNOS["principal"], config.ENTORNOS["perf"]
    particiones = [("fact_cita", "2025-01"), ("dim_clinica", "")]
    pub_wh = _publicacion_completada(control, principal, particiones)
    pub_perf = _publicacion_completada(control, perf, particiones)  # más reciente: la que DISTINCT ON veía primero

    for tabla, particion in particiones:
        assert publicacion.ubicacion_vigente(control, principal, tabla, particion) == principal.ruta_publicada(
            pub_wh, tabla, particion
        )
        assert publicacion.ubicacion_vigente(control, perf, tabla, particion) == perf.ruta_publicada(
            pub_perf, tabla, particion
        )


@pytest.mark.req("E2-12", "CA8")
def test_olvidar_perf_no_toca_el_principal(control):
    """Reiniciar perf antes de generar (rendimiento.sh) borra de ctl solo sus lotes y sus publicaciones: los lotes y la
    ubicación vigente del warehouse principal siguen. Sin el reinicio, una corrida con otros parámetros (la rápida de
    probar.sh) dejaba profesionales en otra clínica, y la siguiente mandaba a cuarentena las citas de esos profesionales."""
    principal, perf = config.ENTORNOS["principal"], config.ENTORNOS["perf"]
    particiones = [("fact_cita", "2025-01"), ("dim_clinica", "")]
    pub_wh = _publicacion_completada(control, principal, particiones)
    pub_perf = _publicacion_completada(control, perf, particiones)
    lote_wh, _ = control.crear_lote("inyeccion", "prueba")
    lote_perf, _ = control.crear_lote("perf", "prueba")

    olvidados = control.olvidar_entorno(f"{perf.dir_base}/", ("perf",))

    assert olvidados == {"lotes": [lote_perf], "publicaciones": [pub_perf]}
    assert control.lote(lote_perf) is None and control.publicacion(pub_perf) is None
    assert control.lote(lote_wh) is not None
    for tabla, particion in particiones:
        assert control.ubicaciones_vigentes(tabla, f"{perf.dir_base}/") == {}
        assert publicacion.ubicacion_vigente(control, principal, tabla, particion) == principal.ruta_publicada(
            pub_wh, tabla, particion
        )
