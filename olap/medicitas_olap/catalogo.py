"""Catálogo Hive del warehouse: bases, tablas y la lectura del DDL.

- Etapa 1: crea las bases.
- Etapa 5: crea las tablas de la estrella desde el DDL del paquete (sql/ddl/*.sql).
- Etapa 8: crea las vistas bi (sql/bi/*.sql) y arma su definición bloqueada para la compuerta de publicación.

Todo es idempotente: olap-init lo ejecuta en cada "docker compose up".

El DDL es la única fuente de las columnas de cada tabla. columnas(tabla) lo lee para que Spark escriba exactamente
esas columnas con esos tipos (ver transformacion.dimensiones.alinear), y describir(tabla) lee lo que de verdad
quedó en el metastore, para compararlo y para el diccionario del warehouse.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from pathlib import Path
from string import Template

from medicitas_olap import thrift
from medicitas_olap.config import BASE_BI, ENTORNOS, RAIZ_WAREHOUSE, Entorno, uri

BASES: dict[str, str] = {
    ENTORNOS["principal"].base_hive: "Warehouse de MediCitas: hechos y dimensiones en Parquet (interno; consumir por bi)",
    ENTORNOS["perf"].base_hive: "Warehouse aislado para el experimento de rendimiento (datos sintéticos)",
    BASE_BI: "Vistas de consumo para Superset e indicadores, detrás de la compuerta de publicación",
    ENTORNOS["perf"].base_bi: "Vistas de consumo del warehouse de rendimiento",
}

_CREATE = re.compile(r"CREATE TABLE IF NOT EXISTS \$\{base\}\.(\w+) \(")
_PARTICION = re.compile(r"PARTITIONED BY \(([^)]*)\)")


# --- Lectura del DDL (sin servicios: la usan también las pruebas unitarias) ------------------------------------


@cache
def _ddl() -> dict[str, str]:
    """Tabla -> su sentencia CREATE TABLE (plantilla), en el orden de los archivos. Sin líneas de comentario."""
    sentencias: dict[str, str] = {}
    carpeta = resources.files("medicitas_olap") / "sql" / "ddl"
    for archivo in sorted((a for a in carpeta.iterdir() if a.name.endswith(".sql")), key=lambda a: a.name):
        lineas = [l for l in archivo.read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith("--")]
        for sentencia in re.split(r";\s*$", "\n".join(lineas), flags=re.MULTILINE):
            m = _CREATE.search(sentencia)
            if m:
                sentencias[m.group(1)] = sentencia.strip()
    return sentencias


def _partir_columnas(cuerpo: str) -> list[str]:
    """Separa la lista de columnas por las comas de nivel 0, sin cortar dentro de un COMMENT '...'."""
    partes, actual, en_texto, profundidad = [], [], False, 0
    for ch in cuerpo:
        if ch == "'":
            en_texto = not en_texto
        elif not en_texto and ch == "(":
            profundidad += 1
        elif not en_texto and ch == ")":
            profundidad -= 1
        if ch == "," and not en_texto and profundidad == 0:
            partes.append("".join(actual))
            actual = []
            continue
        actual.append(ch)
    partes.append("".join(actual))
    return [p.strip() for p in partes if p.strip()]


def _cuerpo(sentencia: str) -> str:
    """Texto entre el paréntesis que abre la lista de columnas y el que la cierra."""
    inicio = _CREATE.search(sentencia).end()
    en_texto, profundidad = False, 1
    for i in range(inicio, len(sentencia)):
        ch = sentencia[i]
        if ch == "'":
            en_texto = not en_texto
        elif not en_texto and ch == "(":
            profundidad += 1
        elif not en_texto and ch == ")":
            profundidad -= 1
            if profundidad == 0:
                return sentencia[inicio:i]
    raise ValueError("sentencia CREATE TABLE sin cerrar")


def tablas() -> list[str]:
    """Las tablas del warehouse, en el orden del DDL."""
    return list(_ddl())


def columnas(tabla: str) -> list[tuple[str, str]]:
    """(nombre, tipo) de cada columna de la tabla según el DDL, en orden. La partición va al final."""
    resultado = []
    for definicion in _partir_columnas(_cuerpo(_ddl()[tabla])):
        nombre, tipo = definicion.split()[:2]
        resultado.append((nombre, tipo.upper()))
    return resultado


def particion(tabla: str) -> list[str]:
    """Columnas de partición de la tabla según el DDL (vacía si no está particionada)."""
    m = _PARTICION.search(_ddl()[tabla])
    return [c.strip() for c in m.group(1).split(",")] if m else []


def sentencia(tabla: str, base: str, dir_base: str) -> str:
    """El CREATE TABLE de la tabla para una base concreta (wh o wh_perf)."""
    return Template(_ddl()[tabla]).substitute(base=base, ubicacion=uri(dir_base))


# --- Creación en el metastore (vía Thrift) --------------------------------------------------------------------


def crear(entorno: str | Entorno | None = None) -> None:
    """Crea, en cada entorno (todos si no se indica), sus dos bases, las tablas del DDL y las vistas bi. Idempotente.

    La carpeta de cada tabla se crea ANTES del CREATE TABLE: el metastore monta el volumen de solo lectura y no
    puede crearla él mismo. Quien llama corre como el usuario de los jobs (olap-init, Airflow o las pruebas).

    Las vistas se crean solo si no existen: si una caída dejó la compuerta cerrada, el arranque no debe abrirla.
    Las reemplaza únicamente la publicación (publicacion.verificar_y_abrir), que así también lleva los cambios de
    sql/bi/ a una vista ya creada.
    """
    entornos = [_entorno(entorno)] if entorno else list(ENTORNOS.values())
    for e in entornos:
        for base in (e.base_hive, e.base_bi):
            Path(RAIZ_WAREHOUSE, f"{base}.db").mkdir(parents=True, exist_ok=True)  # igual que las tablas
            ubicacion = uri(f"{RAIZ_WAREHOUSE}/{base}.db")
            comentario = BASES.get(base, f"Base del entorno {e.nombre}")
            thrift.ejecutar(f"CREATE DATABASE IF NOT EXISTS {base} COMMENT '{comentario}' LOCATION '{ubicacion}'")
        for tabla in tablas():
            Path(e.dir_base, tabla).mkdir(parents=True, exist_ok=True)
            thrift.ejecutar(sentencia(tabla, e.base_hive, e.dir_base))
        for vista in vistas():
            thrift.ejecutar(f"CREATE VIEW IF NOT EXISTS {e.base_bi}.{vista} AS {consulta_bi(vista, e)}")
        print(f"catalogo: {len(tablas())} tablas en {e.base_hive} y {len(vistas())} vistas en {e.base_bi}")


def _entorno(entorno: str | Entorno) -> Entorno:
    return ENTORNOS[entorno] if isinstance(entorno, str) else entorno


# --- Vistas bi ------------------------------------------------------------------------------------------------
# Cada archivo sql/bi/<vista>.sql es solo un SELECT sobre ${wh}. De ahí salen la vista normal y la bloqueada.


@cache
def _consultas_bi() -> dict[str, str]:
    carpeta = resources.files("medicitas_olap") / "sql" / "bi"
    archivos = sorted((a for a in carpeta.iterdir() if a.name.endswith(".sql")), key=lambda a: a.name)
    sin_comentarios = (
        "\n".join(linea for linea in a.read_text(encoding="utf-8").splitlines() if not linea.lstrip().startswith("--"))
        for a in archivos
    )
    return {a.name.removesuffix(".sql"): texto.strip() for a, texto in zip(archivos, sin_comentarios)}


def vistas() -> list[str]:
    """Las vistas bi, en orden alfabético."""
    return list(_consultas_bi())


def consulta_bi(vista: str, entorno: str | Entorno = "principal") -> str:
    """El SELECT de una vista bi sobre la base del entorno."""
    return Template(_consultas_bi()[vista]).substitute(wh=_entorno(entorno).base_hive)


def columnas_bi(vista: str, entorno: str | Entorno = "principal") -> list[tuple[str, str]]:
    """(nombre, tipo) de cada columna de la vista, en orden. Es la única fuente de las columnas de una vista bi.

    Las calcula Spark con DESCRIBE QUERY sobre el SELECT de sql/bi/, así nunca se desalinean con la consulta. Se
    pregunta por la consulta y no por la vista: con la compuerta cerrada, la vista tiene la definición bloqueada.
    """
    return [(nombre, tipo) for nombre, tipo, _ in _describir_consulta(vista, entorno)]


def _describir_consulta(vista: str, entorno: str | Entorno) -> list[tuple[str, str, str | None]]:
    """(nombre, tipo, comentario) de cada columna. El comentario es el de la columna de la tabla de origen."""
    return [(f[0], f[1], f[2] if len(f) > 2 else None) for f in thrift.consultar(f"DESCRIBE QUERY {consulta_bi(vista, entorno)}")]


def vista_bloqueada(vista: str, entorno: str | Entorno, mensaje: str) -> str:
    """El CREATE OR REPLACE VIEW de la vista bloqueada: mismas columnas, tipos y comentarios, y cualquier consulta falla.

    Cada columna y el filtro dependen de raise_error. El filtro hace fallar count(*), que no lee ninguna columna; las
    columnas hacen fallar un SELECT aunque el optimizador quitara el filtro. No lee ninguna tabla, así que falla
    igual con el hecho vacío. Los comentarios se declaran en la lista de columnas porque la vista normal los hereda
    de las tablas: así DESCRIBE es idéntico en los dos estados y un cliente no ve un esquema distinto.
    """
    error = "raise_error('" + mensaje.replace("'", "") + "')"
    descritas = _describir_consulta(vista, entorno)
    lista = ",\n    ".join(
        nombre + (" COMMENT '" + comentario.replace("\\", "\\\\").replace("'", "\\'") + "'" if comentario else "")
        for nombre, _, comentario in descritas
    )
    columnas = ",\n       ".join(f"CAST({error} AS {tipo}) AS {nombre}" for nombre, tipo, _ in descritas)
    base_bi = _entorno(entorno).base_bi
    return (f"CREATE OR REPLACE VIEW {base_bi}.{vista} (\n    {lista}\n) AS\n"
            f"SELECT {columnas}\nFROM (SELECT 1) t WHERE {error} IS NULL")


def vista_normal(vista: str, entorno: str | Entorno) -> str:
    """El CREATE OR REPLACE VIEW de la vista con su consulta de sql/bi/."""
    return f"CREATE OR REPLACE VIEW {_entorno(entorno).base_bi}.{vista} AS {consulta_bi(vista, entorno)}"


@dataclass
class Descripcion:
    """Lo que el metastore sabe de una tabla, leído con DESCRIBE TABLE EXTENDED."""

    columnas: list[tuple[str, str, str]] = field(default_factory=list)  # (nombre, tipo, comentario)
    particion: list[str] = field(default_factory=list)
    detalle: dict[str, str] = field(default_factory=dict)  # Provider, Type, Location, Comment, ...


def describir(tabla: str, base: str | None = None) -> Descripcion:
    """DESCRIBE TABLE EXTENDED en una sesión nueva de Thrift, separado en columnas, partición y detalle."""
    base = base or ENTORNOS["principal"].base_hive
    filas = thrift.consultar(f"DESCRIBE TABLE EXTENDED {base}.{tabla}")
    d = Descripcion()
    seccion = "columnas"
    for fila in filas:
        nombre, valor, comentario = ((x or "").strip() for x in (tuple(fila) + ("", "", ""))[:3])
        if nombre.startswith("# Partition Information"):
            seccion = "particion"
        elif nombre.startswith("# Detailed Table Information"):
            seccion = "detalle"
        elif not nombre or nombre.startswith("#"):
            continue
        elif seccion == "columnas":
            d.columnas.append((nombre, valor.lower(), comentario))
        elif seccion == "particion":
            d.particion.append(nombre)
        else:
            d.detalle[nombre] = valor
    return d


def diccionario(entorno: str = "principal") -> str:
    """Diccionario del warehouse en Markdown, generado desde el catálogo real (no desde el DDL)."""
    base = ENTORNOS[entorno].base_hive
    lineas = [
        "# Diccionario de datos del warehouse",
        "",
        "> Generado desde el catálogo real (Hive Metastore, leído por Thrift con `DESCRIBE TABLE EXTENDED`). "
        "No se edita a mano:",
        "> se regenera con",
        "> `docker compose exec -T airflow-scheduler python -m medicitas_olap diccionario > docs/etapa2/diccionario-warehouse.md`.",
        f"> Base `{base}`. La base `wh_perf` tiene las mismas tablas. El modelo se explica en "
        "[`modelo-dimensional.md`](modelo-dimensional.md).",
        "",
        "| Tabla | Descripción | Partición |",
        "|---|---|---|",
    ]
    descripciones = {t: describir(t, base) for t in tablas()}
    for t, d in descripciones.items():
        lineas.append(f"| [`{t}`](#{t}) | {d.detalle.get('Comment', '')} | {', '.join(d.particion) or '—'} |")
    for t, d in descripciones.items():
        lineas += [
            "",
            f"## {t}",
            "",
            d.detalle.get("Comment", ""),
            "",
            f"- **Tipo:** {d.detalle.get('Type', '')} · **Formato:** {d.detalle.get('Provider', '')} · "
            f"**Partición:** {', '.join(f'`{p}`' for p in d.particion) or 'ninguna'}",
            f"- **Ubicación:** `{d.detalle.get('Location', '')}`",
            "",
            "| Columna | Tipo | Descripción |",
            "|---|---|---|",
        ]
        lineas += [f"| `{n}` | {tipo} | {c} |" for n, tipo, c in d.columnas]
    return "\n".join(lineas) + "\n"
