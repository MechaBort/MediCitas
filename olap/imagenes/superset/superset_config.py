"""Configuración de Superset para MediCitas.

Todo secreto viene del entorno (.env). Superset solo alcanza la red `bi`: Spark Thrift Server,
su propia base de metadatos (superset-db) y su caché (superset-cache). No puede resolver la base
del OLTP ni el metastore.
"""

import os


def _requerida(nombre: str) -> str:
    valor = os.environ.get(nombre)
    if not valor:
        raise RuntimeError(f"Falta la variable de entorno {nombre}")
    return valor


SECRET_KEY = _requerida("SUPERSET_SECRET_KEY")

# Metadatos de Superset (usuarios, roles, datasets, gráficos, tableros) en su propio PostgreSQL.
SQLALCHEMY_DATABASE_URI = (
    f"postgresql+psycopg2://superset:{_requerida('SUPERSET_DB_PASSWORD')}@superset-db:5432/superset"
)

# --- Caché -------------------------------------------------------------------------------
# Redis propio (no el de la Etapa 1), para no competir con la caché de disponibilidad de agenda.
# La invalidación principal es explícita: el DAG la pide tras cada publicación. El tiempo de
# expiración solo es un techo, por si una invalidación se perdiera.
_REDIS_URL = f"redis://:{_requerida('SUPERSET_CACHE_PASSWORD')}@superset-cache:6379"
_TIMEOUT_CACHE = int(os.environ.get("SUPERSET_CACHE_TIMEOUT", "86400"))

CACHE_CONFIG = {
    "CACHE_TYPE": "RedisCache",
    "CACHE_DEFAULT_TIMEOUT": _TIMEOUT_CACHE,
    "CACHE_KEY_PREFIX": "superset_meta_",
    "CACHE_REDIS_URL": f"{_REDIS_URL}/0",
}
DATA_CACHE_CONFIG = {
    "CACHE_TYPE": "RedisCache",
    "CACHE_DEFAULT_TIMEOUT": _TIMEOUT_CACHE,
    "CACHE_KEY_PREFIX": "superset_datos_",
    "CACHE_REDIS_URL": f"{_REDIS_URL}/1",
}
FILTER_STATE_CACHE_CONFIG = {**CACHE_CONFIG, "CACHE_KEY_PREFIX": "superset_filtros_", "CACHE_REDIS_URL": f"{_REDIS_URL}/2"}
EXPLORE_FORM_DATA_CACHE_CONFIG = {**CACHE_CONFIG, "CACHE_KEY_PREFIX": "superset_explorar_", "CACHE_REDIS_URL": f"{_REDIS_URL}/3"}

# Registra las claves de caché en la base de metadatos. Sin esto (viene en False), la API
# /api/v1/cachekey/invalidate no encuentra qué borrar y la invalidación tras publicar no funciona.
STORE_CACHE_KEYS_IN_METADATA_DB = True

# --- Seguridad ---------------------------------------------------------------------------
FEATURE_FLAGS = {
    # Un tablero solo es visible para los roles asignados (el de operación ETL es solo admin).
    "DASHBOARD_RBAC": True,
    # Sin plantillas Jinja en SQL: no hay datasets virtuales y se reduce la superficie de RLS.
    "ENABLE_TEMPLATE_PROCESSING": False,
}
# Los filtros ad hoc no pueden contener subconsultas (impide leer tablas base desde un gráfico).
ALLOW_ADHOC_SUBQUERY = False
# Sin acceso anónimo ni autorregistro: las cuentas las crea el script de inicialización.
PUBLIC_ROLE_LIKE = None
AUTH_USER_REGISTRATION = False
WTF_CSRF_ENABLED = True
