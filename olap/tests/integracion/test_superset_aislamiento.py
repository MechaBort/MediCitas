"""Etapa 11: aislamiento por clínica, RLS, bloqueo de SQL Lab y separación de caché en Superset (E2-10, CA7).

Todas las comprobaciones usan cuentas locales restringidas de clínica (no Admin) a través de la API REST real
de Superset. Si Superset no está levantado, el módulo se salta con el motivo a la vista.
"""

from __future__ import annotations

import uuid

import pytest

from medicitas_olap import thrift
from tests import superset_api as sa


@pytest.fixture(scope="module", autouse=True)
def superset_y_datos_listos() -> None:
    sa.verificar_disponible()
    try:
        total = thrift.consultar("SELECT count(*) FROM bi.v_citas")[0][0]
    except Exception as error:
        pytest.skip(f"No se pudo leer bi.v_citas: {error}")
    if not total:
        pytest.skip("bi.v_citas está vacía: cargar datos antes de probar aislamiento en Superset")


@pytest.fixture(scope="module")
def admin():
    return sa.sesion_admin()


@pytest.fixture(scope="module")
def ids_datasets(admin) -> dict[str, int]:
    return {
        "v_citas": sa.buscar_dataset_id(admin, "v_citas"),
        "v_ultima_carga": sa.buscar_dataset_id(admin, "v_ultima_carga"),
        "v_calidad": sa.buscar_dataset_id(admin, "v_calidad"),
    }


def _clinicas_con_datos() -> list[tuple[str, str]]:
    """Devuelve pares (clinica_codigo, usuario) presentes en bi.v_citas."""
    candidatas = [
        ("CR-SJ-001", "analista.sanjose"),
        ("CR-CA-001", "analista.cartago"),
        ("CO-BO-001", "analista.bogota"),
        ("CTRL-A", "analista.ctrl_a"),
        ("CTRL-B", "analista.ctrl_b"),
        ("CTRL-C", "analista.ctrl_c"),
    ]
    presentes = {
        fila[0]
        for fila in thrift.consultar("SELECT DISTINCT clinica_codigo FROM bi.v_citas")
    }
    return [(cod, usr) for cod, usr in candidatas if cod in presentes]


@pytest.mark.req("CA7", "E2-10")
def test_clinica_ve_solo_sus_filas(ids_datasets):
    """Cada cuenta de clínica solo recibe filas de su propia clínica en v_citas y v_ultima_carga."""
    pares = _clinicas_con_datos()
    assert len(pares) >= 2, f"Se necesitan al menos 2 clínicas cargadas, hay: {pares}"

    for codigo, usuario in pares:
        sesion = sa.sesion_clinica(usuario)
        for tabla in ("v_citas", "v_ultima_carga"):
            resp = sa.consultar_datos(
                sesion,
                ids_datasets[tabla],
                columns=["clinica_codigo"],
                metrics=["count"],
                force=True,
            )
            assert resp.status_code == 200, (usuario, tabla, resp.status_code, resp.text)
            filas = resp.json()["result"][0]["data"]
            codigos = {f["clinica_codigo"] for f in filas}
            assert codigos == {codigo}, f"{usuario} vio clínicas {codigos} en {tabla}"


@pytest.mark.req("CA7")
def test_parametros_manipulados_no_filtran_otra_clinica(admin, ids_datasets):
    """Manipular filtros ad hoc, extras.where, subconsultas sobre wh.fact_cita o form_data no revela otra clínica."""
    pares = _clinicas_con_datos()
    assert len(pares) >= 2, "Se necesitan al menos 2 clínicas cargadas"
    (cod_a, usr_a), (cod_b, _usr_b) = pares[0], pares[1]

    sesion_a = sa.sesion_clinica(usr_a)
    ds_citas = ids_datasets["v_citas"]

    # 1. Filtro ad hoc pidiendo otra clínica: RLS impone AND clinica_codigo = cod_a → 0 filas.
    resp_filtro = sa.consultar_datos(
        sesion_a,
        ds_citas,
        columns=["clinica_codigo"],
        metrics=["count"],
        filters=[{"col": "clinica_codigo", "op": "==", "val": cod_b}],
        force=True,
    )
    assert resp_filtro.status_code == 200, resp_filtro.text
    assert resp_filtro.json()["result"][0]["data"] == []

    # 2. Inyección en extras.where intentando romper los paréntesis de RLS.
    resp_where = sa.consultar_datos(
        sesion_a,
        ds_citas,
        columns=["clinica_codigo"],
        metrics=["count"],
        extras={"where": "1=1) OR (1=1"},
        force=True,
    )
    if resp_where.status_code == 200:
        filas = resp_where.json()["result"][0]["data"]
        assert {f["clinica_codigo"] for f in filas}.issubset({cod_a})
    else:
        assert resp_where.status_code in (400, 403, 422)

    # 3. Subconsulta sobre wh.fact_cita: rechazada por ALLOW_ADHOC_SUBQUERY=False.
    resp_sub = sa.consultar_datos(
        sesion_a,
        ds_citas,
        columns=["clinica_codigo"],
        metrics=["count"],
        extras={"where": "cita_id IN (SELECT cita_id FROM wh.fact_cita)"},
        force=True,
    )
    assert resp_sub.status_code in (400, 403, 422), (resp_sub.status_code, resp_sub.text)

    # 4. form_data manipulando slice_id / extra_filters hacia otra clínica.
    charts = sa.buscar_charts_de_dashboard(admin, "indicadores-citas")
    assert charts, "indicadores-citas debe tener gráficos"
    slice_id = charts[0]["id"]
    resp_fd = sa.consultar_datos(
        sesion_a,
        ds_citas,
        columns=["clinica_codigo"],
        metrics=["count"],
        filters=[{"col": "clinica_codigo", "op": "IN", "val": [cod_b]}],
        form_data={"slice_id": slice_id, "adhoc_filters": []},
        force=True,
    )
    assert resp_fd.status_code == 200, resp_fd.text
    assert resp_fd.json()["result"][0]["data"] == []


@pytest.mark.req("CA7")
def test_cache_no_cruza_clinicas(ids_datasets):
    """Si la clínica A calienta la caché, la clínica B con el mismo form_data recibe solo datos de B."""
    pares = _clinicas_con_datos()
    assert len(pares) >= 2, "Se necesitan al menos 2 clínicas cargadas"
    (cod_a, usr_a), (cod_b, usr_b) = pares[0], pares[1]

    sesion_a = sa.sesion_clinica(usr_a)
    sesion_b = sa.sesion_clinica(usr_b)
    ds_citas = ids_datasets["v_citas"]
    form_comun = {"datasource": f"{ds_citas}__table", "viz_type": "table"}

    # A calienta la caché (force=False).
    resp_a = sa.consultar_datos(
        sesion_a,
        ds_citas,
        columns=["clinica_codigo"],
        metrics=["count"],
        force=False,
        form_data=form_comun,
    )
    assert resp_a.status_code == 200, resp_a.text
    assert {f["clinica_codigo"] for f in resp_a.json()["result"][0]["data"]} == {cod_a}

    # B envía exactamente la misma consulta sin force: la clave de caché incluye las reglas RLS.
    resp_b = sa.consultar_datos(
        sesion_b,
        ds_citas,
        columns=["clinica_codigo"],
        metrics=["count"],
        force=False,
        form_data=form_comun,
    )
    assert resp_b.status_code == 200, resp_b.text
    assert {f["clinica_codigo"] for f in resp_b.json()["result"][0]["data"]} == {cod_b}


@pytest.mark.req("CA7", "E2-10")
def test_sin_sql_lab_ni_edicion_ni_muestras(ids_datasets):
    """Las cuentas de clínica reciben 403 en SQL Lab, edición de datasets, RLS, conexiones, muestras y v_calidad."""
    sesion = sa.sesion_clinica("analista.sanjose")
    ds_citas = ids_datasets["v_citas"]
    ds_calidad = ids_datasets["v_calidad"]

    # SQL Lab
    r_sqllab = sesion.post(
        f"{sa.URL}/api/v1/sqllab/execute/",
        json={"database_id": 1, "sql": "SELECT 1"},
        timeout=20,
    )
    assert r_sqllab.status_code == 403, ("sqllab", r_sqllab.status_code, r_sqllab.text)

    # Edición de dataset
    r_put_ds = sesion.put(
        f"{sa.URL}/api/v1/dataset/{ds_citas}",
        json={"description": "intento no autorizado"},
        timeout=20,
    )
    assert r_put_ds.status_code == 403, ("put dataset", r_put_ds.status_code, r_put_ds.text)

    # Reglas RLS
    r_rls = sesion.get(f"{sa.URL}/api/v1/rowlevelsecurity/", timeout=20)
    assert r_rls.status_code == 403, ("rls", r_rls.status_code, r_rls.text)

    # Conexiones de base de datos (GET y POST)
    r_db_get = sesion.get(f"{sa.URL}/api/v1/database/", timeout=20)
    assert r_db_get.status_code == 403, ("get database", r_db_get.status_code, r_db_get.text)
    r_db_post = sesion.post(
        f"{sa.URL}/api/v1/database/",
        json={"database_name": "ilegal", "sqlalchemy_uri": "sqlite://"},
        timeout=20,
    )
    assert r_db_post.status_code == 403, ("post database", r_db_post.status_code, r_db_post.text)

    # Muestras (samples) y drill-to-detail (rutas reales de Superset 6.1)
    r_samples = sesion.post(
        f"{sa.URL}/datasource/samples",
        params={"datasource_id": ds_citas, "datasource_type": "table"},
        json={},
        timeout=20,
    )
    assert r_samples.status_code in (401, 403), ("samples", r_samples.status_code, r_samples.text)

    r_drill_info = sesion.get(
        f"{sa.URL}/api/v1/dataset/{ds_citas}/drill_info/",
        timeout=20,
    )
    assert r_drill_info.status_code == 403, ("drill_info", r_drill_info.status_code, r_drill_info.text)

    # Dataset v_calidad (solo Admin)
    r_calidad = sa.consultar_datos(
        sesion,
        ds_calidad,
        columns=["motivo"],
        metrics=["count"],
        force=True,
    )
    assert r_calidad.status_code == 403, ("v_calidad", r_calidad.status_code, r_calidad.text)


@pytest.mark.req("CA7")
def test_otro_dashboard_denegado():
    """Una cuenta de clínica no puede acceder al tablero operacion-etl (reservado al rol Admin)."""
    sesion = sa.sesion_clinica("analista.sanjose")
    resp = sa.buscar_dashboard(sesion, "operacion-etl")
    assert resp.status_code in (403, 404), (resp.status_code, resp.text)


@pytest.mark.req("CA7")
def test_usuario_sin_rol_de_clinica_no_ve_nada(admin, ids_datasets):
    """Un usuario con Clinica_Lector pero sin rol de clínica recibe 0 filas por la regla RLS Base (1 = 0)."""
    # Buscar el id del rol Clinica_Lector
    roles = admin.get(
        f"{sa.URL}/api/v1/security/roles/",
        params={"q": "(filters:!((col:name,opr:eq,value:'Clinica_Lector')))"},
        timeout=20,
    )
    roles.raise_for_status()
    lista_roles = roles.json()["result"]
    assert lista_roles, "No existe el rol Clinica_Lector"
    rol_id = lista_roles[0]["id"]

    username = f"sin_clinica_{uuid.uuid4().hex[:8]}"
    password = "TmpPassword123!"
    creado = admin.post(
        f"{sa.URL}/api/v1/security/users/",
        json={
            "first_name": "Sin",
            "last_name": "Clinica",
            "username": username,
            "email": f"{username}@medicitas.local",
            "active": True,
            "password": password,
            "roles": [rol_id],
        },
        timeout=20,
    )
    creado.raise_for_status()
    user_id = creado.json()["id"]
    try:
        sesion = sa.iniciar_sesion(username, password)
        for tabla in ("v_citas", "v_ultima_carga"):
            resp = sa.consultar_datos(
                sesion,
                ids_datasets[tabla],
                columns=["clinica_codigo"],
                metrics=["count"],
                force=True,
            )
            assert resp.status_code == 200, (tabla, resp.status_code, resp.text)
            assert resp.json()["result"][0]["data"] == [], f"Usuario sin clínica vio filas en {tabla}"
    finally:
        admin.delete(f"{sa.URL}/api/v1/security/users/{user_id}", timeout=20)


@pytest.mark.req("E2-8", "E2-10")
def test_cuenta_de_clinica_puede_usar_el_filtro_de_periodo():
    """El filtro de periodo del tablero convierte "mes actual" en fechas con /api/v1/time_range/. Sin ese permiso, la
    cuenta de clínica ve "Access is Denied" y no puede aplicarlo. La ruta solo acepta la sesión del navegador, así que
    se comprueba el permiso del rol."""
    admin = sa.sesion_admin()
    roles = admin.get(f"{sa.URL}/api/v1/security/roles/", params={"q": "(page_size:100)"}, timeout=30).json()["result"]
    rol = next(rol["id"] for rol in roles if rol["name"] == "Clinica_Lector")
    permisos = admin.get(f"{sa.URL}/api/v1/security/roles/{rol}/permissions/", timeout=30).json()["result"]
    assert ("can_time_range", "Api") in {(p["permission_name"], p["view_menu_name"]) for p in permisos}
