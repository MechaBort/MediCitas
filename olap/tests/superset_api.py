"""Cliente mínimo de la API REST de Superset para las pruebas de la Etapa 11 (aislamiento, RLS, caché y tablero).

Lo usan test_superset_aislamiento.py y test_superset_dashboard.py. Si Superset no responde en SUPERSET_URL,
las pruebas se saltan con el motivo a la vista, igual que tests/airflow.py con Airflow.
"""

from __future__ import annotations

import json
import os
from typing import Any

import pytest
import requests

URL = os.environ.get("SUPERSET_URL", "http://superset:8088").rstrip("/")
ADMIN_USER = os.environ.get("SUPERSET_ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("SUPERSET_ADMIN_PASSWORD", "admin_dev")
CLINICA_PASSWORD = os.environ.get("SUPERSET_CLINICA_PASSWORD", "clinica_dev")


def verificar_disponible() -> None:
    """Verifica que Superset responda en /health; si no, salta el módulo."""
    try:
        resp = requests.get(f"{URL}/health", timeout=5)
        if resp.status_code != 200:
            pytest.skip(f"Superset no está saludable en {URL}: HTTP {resp.status_code}")
    except requests.RequestException as error:
        pytest.skip(f"Superset no responde en {URL}: {error}")


def iniciar_sesion(username: str, password: str) -> requests.Session:
    """Abre una sesión HTTP autenticada con JWT + CSRF token para el usuario indicado."""
    verificar_disponible()
    sesion = requests.Session()
    login = sesion.post(
        f"{URL}/api/v1/security/login",
        json={
            "username": username,
            "password": password,
            "provider": "db",
            "refresh": False,
        },
        timeout=20,
    )
    login.raise_for_status()
    token = login.json()["access_token"]
    sesion.headers["Authorization"] = f"Bearer {token}"

    csrf = sesion.get(f"{URL}/api/v1/security/csrf_token/", timeout=20)
    csrf.raise_for_status()
    sesion.headers.update({"X-CSRFToken": csrf.json()["result"], "Referer": URL})
    return sesion


def sesion_admin() -> requests.Session:
    return iniciar_sesion(ADMIN_USER, ADMIN_PASSWORD)


def sesion_clinica(username: str) -> requests.Session:
    return iniciar_sesion(username, CLINICA_PASSWORD)


def buscar_dataset_id(admin: requests.Session, tabla: str, esquema: str = "bi") -> int:
    """Devuelve el id numérico de un dataset físico de Superset por nombre de tabla y esquema."""
    filtro = (
        f"(filters:!((col:table_name,opr:eq,value:'{tabla}'),"
        f"(col:schema,opr:eq,value:'{esquema}')),page_size:20)"
    )
    resp = admin.get(f"{URL}/api/v1/dataset/", params={"q": filtro}, timeout=20)
    resp.raise_for_status()
    resultados = resp.json()["result"]
    assert resultados, f"No existe el dataset {esquema}.{tabla} en Superset"
    return int(resultados[0]["id"])


def buscar_dashboard(sesion: requests.Session, slug: str) -> requests.Response:
    """Consulta un tablero por slug mediante la API REST."""
    return sesion.get(f"{URL}/api/v1/dashboard/{slug}", timeout=20)


def buscar_charts_de_dashboard(admin: requests.Session, slug: str) -> list[dict[str, Any]]:
    """Devuelve los gráficos asociados a un tablero (usando sesión admin)."""
    resp = admin.get(f"{URL}/api/v1/dashboard/{slug}/charts", timeout=20)
    resp.raise_for_status()
    return resp.json()["result"]


def parametros_grafico(admin: requests.Session, chart_id: int) -> dict[str, Any]:
    """La configuración guardada de un gráfico (sus params: eje, agrupación, métricas), tal como la importó init.sh."""
    resp = admin.get(f"{URL}/api/v1/chart/{chart_id}", timeout=20)
    resp.raise_for_status()
    return json.loads(resp.json()["result"]["params"])


def consultar_grafico(
    sesion: requests.Session, dataset_id: int, params: dict[str, Any], filters: list[dict[str, Any]] | None = None
) -> requests.Response:
    """Consulta los datos con la agrupación y las métricas que el gráfico tiene guardadas (no con unas armadas por la
    prueba): así se comprueba el gráfico como está configurado. El eje x de las series de tiempo va primero."""
    columnas = [params["x_axis"]] if params.get("x_axis") else []
    columnas += [c for c in params.get("groupby", []) if c not in columnas]
    return consultar_datos(sesion, dataset_id, columns=columnas, metrics=params["metrics"], filters=filters, force=True)


def consultar_datos(
    sesion: requests.Session,
    dataset_id: int,
    *,
    columns: list[str] | None = None,
    metrics: list[Any] | None = None,
    filters: list[dict[str, Any]] | None = None,
    extras: dict[str, Any] | None = None,
    row_limit: int = 1000,
    force: bool = False,
    form_data: dict[str, Any] | None = None,
) -> requests.Response:
    """Ejecuta POST /api/v1/chart/data sobre un dataset físico."""
    query: dict[str, Any] = {
        "columns": columns or [],
        "metrics": metrics or [],
        "filters": filters or [],
        "extras": extras or {},
        "row_limit": row_limit,
    }
    payload: dict[str, Any] = {
        "datasource": {"id": dataset_id, "type": "table"},
        "force": force,
        "queries": [query],
        "result_format": "json",
        "result_type": "full",
    }
    if form_data is not None:
        payload["form_data"] = form_data
    return sesion.post(f"{URL}/api/v1/chart/data", json=payload, timeout=60)
