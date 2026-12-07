"""Invalidación de la caché de Superset (Etapa 8): que ningún tablero muestre datos de antes de una publicación.

La publicación la llama dos veces: al cerrar la compuerta (para que nadie reciba de la caché un resultado viejo
mientras se cambia el warehouse) y al abrirla (para que la primera consulta lea los datos nuevos).

Usa la API REST con el usuario de servicio svc_etl, que solo tiene el permiso de invalidar caché (Etapa 11):
  1. login (token JWT) y token CSRF, en la misma sesión HTTP (cookie);
  2. POST /api/v1/cachekey/invalidate con los datasets de la base bi.
Si SUPERSET_URL está vacío no hace nada: Superset llega en la Etapa 11 y las pruebas de la Etapa 8 corren sin él.
"""

from __future__ import annotations

import os

from medicitas_olap.config import BASE_BI


def invalidar() -> int:
    """Invalida la caché de los datasets de bi. Devuelve cuántos invalidó. Lanza un error HTTP si algo falla."""
    url = os.environ.get("SUPERSET_URL", "").rstrip("/")
    if not url:
        return 0
    import requests

    sesion = requests.Session()
    login = sesion.post(f"{url}/api/v1/security/login", timeout=15, json={
        "username": os.environ.get("SUPERSET_ETL_USUARIO", "svc_etl"),
        "password": os.environ["SUPERSET_ETL_PASSWORD"],
        "provider": "db",
        "refresh": False,
    })
    login.raise_for_status()
    sesion.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    csrf = sesion.get(f"{url}/api/v1/security/csrf_token/", timeout=15)
    csrf.raise_for_status()
    sesion.headers.update({"X-CSRFToken": csrf.json()["result"], "Referer": url})

    filtro = f"(filters:!((col:schema,opr:eq,value:{BASE_BI})),columns:!(id),page_size:100)"
    datasets = sesion.get(f"{url}/api/v1/dataset/", params={"q": filtro}, timeout=15)
    datasets.raise_for_status()
    uids = [f"{d['id']}__table" for d in datasets.json()["result"]]
    if uids:
        respuesta = sesion.post(f"{url}/api/v1/cachekey/invalidate", json={"datasource_uids": uids}, timeout=15)
        respuesta.raise_for_status()
    print(f"superset_cache: {len(uids)} datasets de {BASE_BI} invalidados")
    return len(uids)
