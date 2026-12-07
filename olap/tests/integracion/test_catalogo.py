"""Etapa 5: el catálogo Hive tiene la estrella y se consulta desde una sesión nueva del Thrift Server."""

from __future__ import annotations

import pytest

from medicitas_olap import catalogo, thrift
from medicitas_olap.config import ENTORNOS, uri


@pytest.fixture(scope="module")
def creado() -> None:
    """Crea el catálogo dos veces: la operación es idempotente (olap-init la repite en cada arranque)."""
    catalogo.crear()
    catalogo.crear()


@pytest.mark.req("E2-7", "CA1")
def test_tablas_consultables_en_sesion_nueva(creado):
    """Cada tabla de wh y wh_perf es EXTERNAL Parquet en su carpeta file: y responde a SELECT en una sesión nueva.

    La ubicación empieza en la carpeta de la tabla: después de una publicación apunta a una versión dentro de ella
    (por ejemplo dim_clinica/v000001).
    """
    for entorno in ENTORNOS.values():
        for tabla in catalogo.tablas():
            descripcion = catalogo.describir(tabla, entorno.base_hive)
            assert descripcion.detalle["Provider"].lower() == "parquet", tabla
            assert descripcion.detalle["Type"] == "EXTERNAL", tabla
            assert descripcion.detalle["Location"].startswith(uri(f"{entorno.dir_base}/{tabla}")), tabla
            assert thrift.consultar(f"SELECT count(*) FROM {entorno.base_hive}.{tabla}")[0][0] >= 0


@pytest.mark.req("E2-7")
def test_catalogo_coincide_con_ddl_y_tiene_comentarios(creado):
    """Las columnas del metastore son las del DDL, todas con COMMENT, y la partición es la declarada."""
    for tabla in catalogo.tablas():
        descripcion = catalogo.describir(tabla)
        assert [(n, t) for n, t, _ in descripcion.columnas] == [(n, t.lower()) for n, t in catalogo.columnas(tabla)]
        assert all(comentario for _, _, comentario in descripcion.columnas), f"{tabla}: hay columnas sin COMMENT"
        assert descripcion.particion == catalogo.particion(tabla), tabla
        assert descripcion.detalle.get("Comment"), f"{tabla}: la tabla no tiene COMMENT"
