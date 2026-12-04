"""Catálogo Hive del warehouse: bases, tablas y la lectura del DDL.

- Etapa 1: crea las bases.
- Etapa 5: crea las tablas de la estrella desde el DDL del paquete (sql/ddl/*.sql).
- Etapa 8: agregará las vistas bi.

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
from medicitas_olap.config import BASE_BI, ENTORNOS, RAIZ_WAREHOUSE, uri

BASES: dict[str, str] = {
    ENTORNOS["principal"].base_hive: "Warehouse de MediCitas: hechos y dimensiones en Parquet (interno; consumir por bi)",
    ENTORNOS["perf"].base_hive: "Warehouse aislado para el experimento de rendimiento (datos sintéticos)",
    BASE_BI: "Vistas de consumo para Superset e indicadores, detrás de la compuerta de publicación",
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


def crear(entorno: str | None = None) -> None:
    """Crea las bases y, en cada entorno (los dos si no se indica), las tablas del DDL. Idempotente.

    La carpeta de cada tabla se crea ANTES del CREATE TABLE: el metastore monta el volumen de solo lectura y no
    puede crearla él mismo. Quien llama corre como el usuario de los jobs (olap-init, Airflow o las pruebas).
    """
    for base, comentario in BASES.items():
        ubicacion = uri(f"{RAIZ_WAREHOUSE}/{base}.db")
        thrift.ejecutar(f"CREATE DATABASE IF NOT EXISTS {base} COMMENT '{comentario}' LOCATION '{ubicacion}'")
        print(f"catalogo: base {base} lista en {ubicacion}")
    for nombre in [entorno] if entorno else list(ENTORNOS):
        e = ENTORNOS[nombre]
        for tabla in tablas():
            Path(e.dir_base, tabla).mkdir(parents=True, exist_ok=True)
            thrift.ejecutar(sentencia(tabla, e.base_hive, e.dir_base))
        print(f"catalogo: {len(tablas())} tablas listas en {e.base_hive}: {', '.join(tablas())}")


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
