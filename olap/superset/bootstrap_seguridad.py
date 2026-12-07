"""Configuración idempotente de roles, usuarios, RLS y RBAC de tableros en Apache Superset (Etapa 11).

Se ejecuta desde `olap/imagenes/superset/init.sh` después de `superset init` y de importar los assets YAML.
No guarda secretos en el código: lee SUPERSET_CLINICA_PASSWORD y SUPERSET_SVC_ETL_PASSWORD del entorno.

Modelo de seguridad (denegar por defecto, E2-10 / CA7):
  - `Clinica_Lector`: solo lectura sobre los tableros asignados y `datasource_access` únicamente a
    `bi.v_citas` y `bi.v_ultima_carga`. Sin SQL Lab, sin edición, sin `v_calidad`, sin muestras (`samples`)
    y sin `database_access`.
  - `Clinica_<codigo>`: un rol por clínica declarada en `clinicas.yaml`, asociado a una regla RLS Regular
    (`clinica_codigo = '<codigo>'`) sobre todos los datasets de `bi`.
  - Regla RLS Base `1 = 0`: excluye únicamente a `Admin` y a los roles `Clinica_<codigo>`. Cualquier cuenta
    sin rol de clínica no ve ninguna fila.
  - RBAC de tableros (`DASHBOARD_RBAC=True`): `indicadores-citas` visible para `Admin` y `Clinica_Lector`;
    `operacion-etl` reservado exclusivamente a `Admin`.
  - `ETL_Cache` y `svc_etl`: cuenta de servicio del pipeline con permiso mínimo para listar datasets e
    invalidar la caché tras cada publicación (`POST /api/v1/cachekey/invalidate`).
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from werkzeug.security import generate_password_hash

from superset.app import create_app

RUTA_CLINICAS = Path(__file__).with_name("clinicas.yaml")
DATASETS_CLINICA = ("v_citas", "v_ultima_carga")
DATASETS_BI = ("v_citas", "v_ultima_carga", "v_calidad")

# Permisos estrictamente necesarios para que una cuenta de clínica abra indicadores-citas y consulte sus gráficos.
# Explícitamente excluidos: SQL Lab, Database, RowLevelSecurity, can_write en Dataset/Chart/Dashboard,
# can_samples, can_csv, drill-to-detail y cualquier acceso a v_calidad o tablas wh.*.
PERMISOS_CLINICA_LECTOR = (
    ("can_read", "SecurityRestApi"),
    ("can_read", "Dashboard"),
    ("can_read", "Chart"),
    ("can_read", "Dataset"),
    ("can_read", "CssTemplate"),
    ("can_read", "DashboardFilterStateRestApi"),
    ("can_write", "DashboardFilterStateRestApi"),
    ("can_read", "DashboardPermalinkRestApi"),
    ("can_read", "ExploreFormDataRestApi"),
    ("can_explore_json", "Superset"),
    ("can_dashboard", "Superset"),
    ("can_time_range", "Api"),  # el filtro de periodo: convierte "mes actual" en fechas; no lee datos
    ("menu_access", "Dashboards"),
    ("can_this_form_get", "UserInfoEditView"),
)

# Permisos mínimos para que medicitas_olap.superset_cache.invalidar() opere con svc_etl.
PERMISOS_ETL_CACHE = (
    ("can_read", "SecurityRestApi"),
    ("can_read", "Dataset"),
    ("can_invalidate", "CacheRestApi"),
)


def _requerida(nombre: str) -> str:
    valor = os.environ.get(nombre)
    if not valor:
        raise RuntimeError(f"Falta la variable de entorno {nombre}")
    return valor


def _asegurar_rol(sm, nombre: str):
    rol = sm.find_role(nombre)
    if rol is None:
        rol = sm.add_role(nombre)
    return rol


def _asegurar_usuario(sm, *, username: str, first_name: str, last_name: str, email: str, password: str, roles: list):
    usuario = sm.find_user(username=username)
    if usuario is None:
        usuario = sm.add_user(
            username=username,
            first_name=first_name,
            last_name=last_name,
            email=email,
            role=roles,
            password=password,
        )
        if usuario is None:
            raise RuntimeError(f"No se pudo crear el usuario {username}")
        return usuario

    usuario.first_name = first_name
    usuario.last_name = last_name
    usuario.email = email
    usuario.active = True
    usuario.roles = list(roles)
    usuario.password = generate_password_hash(password)
    sm.update_user(usuario)
    return usuario


def _buscar_pvm(sm, accion: str, vista: str):
    return sm.find_permission_view_menu(accion, vista)


def _asegurar_rls(session, *, nombre: str, filter_type: str, clause: str, group_key: str, roles: list, tables: list):
    from superset.connectors.sqla.models import RowLevelSecurityFilter

    regla = session.query(RowLevelSecurityFilter).filter_by(name=nombre).one_or_none()
    if regla is None:
        regla = RowLevelSecurityFilter(name=nombre)
        session.add(regla)
    regla.filter_type = filter_type
    regla.clause = clause
    regla.group_key = group_key
    regla.description = f"Regla generada automáticamente por bootstrap_seguridad.py ({filter_type})"
    regla.roles = list(roles)
    regla.tables = list(tables)
    return regla


def configurar() -> None:
    clinica_password = _requerida("SUPERSET_CLINICA_PASSWORD")
    svc_etl_password = _requerida("SUPERSET_SVC_ETL_PASSWORD")

    datos = yaml.safe_load(RUTA_CLINICAS.read_text(encoding="utf-8"))
    clinicas = datos["clinicas"]

    app = create_app()
    with app.app_context():
        from superset import db, security_manager as sm
        from superset.connectors.sqla.models import SqlaTable
        from superset.models.dashboard import Dashboard

        # 1. Localizar los datasets físicos de bi importados desde assets/.
        datasets_por_nombre = {}
        for tabla in DATASETS_BI:
            ds = (
                db.session.query(SqlaTable)
                .filter_by(table_name=tabla, schema="bi")
                .one_or_none()
            )
            if ds is None:
                raise RuntimeError(f"No se encontró el dataset bi.{tabla}; ¿se ejecutó import-dashboards?")
            datasets_por_nombre[tabla] = ds
            # Asegurar que exista el permiso datasource_access en FAB.
            sm.add_permission_view_menu("datasource_access", ds.get_perm())

        todos_datasets_bi = [datasets_por_nombre[t] for t in DATASETS_BI]

        # 2. Rol Clinica_Lector con privilegio mínimo.
        rol_lector = _asegurar_rol(sm, "Clinica_Lector")
        pvms_lector = []
        for accion, vista in PERMISOS_CLINICA_LECTOR:
            pvm = _buscar_pvm(sm, accion, vista)
            if pvm is not None:
                pvms_lector.append(pvm)
        for tabla in DATASETS_CLINICA:
            pvm = _buscar_pvm(sm, "datasource_access", datasets_por_nombre[tabla].get_perm())
            if pvm is not None:
                pvms_lector.append(pvm)
        rol_lector.permissions = pvms_lector

        # 3. Rol ETL_Cache y cuenta de servicio svc_etl.
        # Necesita datasource_access en los datasets de bi para que GET /api/v1/dataset/ los liste
        # al invalidar caché; la regla RLS Base (1 = 0) y la ausencia de can_explore_json impiden leer filas.
        rol_etl_cache = _asegurar_rol(sm, "ETL_Cache")
        pvms_etl = []
        for accion, vista in PERMISOS_ETL_CACHE:
            pvm = _buscar_pvm(sm, accion, vista)
            if pvm is not None:
                pvms_etl.append(pvm)
        for tabla in DATASETS_BI:
            pvm = _buscar_pvm(sm, "datasource_access", datasets_por_nombre[tabla].get_perm())
            if pvm is not None:
                pvms_etl.append(pvm)
        rol_etl_cache.permissions = pvms_etl

        _asegurar_usuario(
            sm,
            username="svc_etl",
            first_name="Servicio",
            last_name="ETL Cache",
            email="svc_etl@medicitas.local",
            password=svc_etl_password,
            roles=[rol_etl_cache],
        )

        # 4. Roles por clínica, cuentas locales y reglas RLS Regular.
        roles_clinica = []
        for entrada in clinicas:
            codigo = entrada["codigo"]
            rol_clinica = _asegurar_rol(sm, f"Clinica_{codigo}")
            rol_clinica.permissions = []
            roles_clinica.append(rol_clinica)

            _asegurar_usuario(
                sm,
                username=entrada["usuario"],
                first_name=entrada.get("nombre_pila", "Analista"),
                last_name=entrada.get("apellido", codigo),
                email=f"{entrada['usuario']}@medicitas.local",
                password=clinica_password,
                roles=[rol_lector, rol_clinica],
            )

            _asegurar_rls(
                db.session,
                nombre=f"RLS_{codigo}",
                filter_type="Regular",
                clause=f"clinica_codigo = '{codigo}'",
                group_key="clinica",
                roles=[rol_clinica],
                tables=todos_datasets_bi,
            )

        # 5. Regla RLS Base (1 = 0): excluye únicamente a Admin y a los roles Clinica_<codigo>.
        rol_admin = sm.find_role("Admin")
        if rol_admin is None:
            raise RuntimeError("No existe el rol Admin en Superset")

        _asegurar_rls(
            db.session,
            nombre="RLS_Denegar_Sin_Clinica",
            filter_type="Base",
            clause="1 = 0",
            group_key="denegar_por_defecto",
            roles=[rol_admin, *roles_clinica],
            tables=todos_datasets_bi,
        )

        # 6. RBAC de tableros (DASHBOARD_RBAC=True).
        dash_indicadores = db.session.query(Dashboard).filter_by(slug="indicadores-citas").one_or_none()
        if dash_indicadores is None:
            raise RuntimeError("No se encontró el tablero con slug 'indicadores-citas'")
        dash_indicadores.roles = [rol_admin, rol_lector]
        dash_indicadores.published = True

        dash_operacion = db.session.query(Dashboard).filter_by(slug="operacion-etl").one_or_none()
        if dash_operacion is None:
            raise RuntimeError("No se encontró el tablero con slug 'operacion-etl'")
        dash_operacion.roles = [rol_admin]
        dash_operacion.published = True

        db.session.commit()
        print(
            f"bootstrap_seguridad: {len(clinicas)} clínicas configuradas, "
            f"RLS aplicado a {len(todos_datasets_bi)} datasets de bi y RBAC asignado a 2 tableros"
        )


if __name__ == "__main__":
    configurar()
