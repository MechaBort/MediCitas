"""Rastreo de una cita de punta a punta (Etapa 10, R8): la herramienta de la defensa.

`python -m medicitas_olap rastrear --clinica CTRL-A --cita 900101` muestra, en orden, por dónde pasó la cita:

1. su fila en el OLTP (versión y change_seq), leída como mc_olap_extract a través de olap.v_citas;
2. los lotes crudos que la traen, con la versión y el estado de cada copia;
3. sus filas en la cuarentena, si las hay, con su motivo;
4. su fila en wh.fact_cita, con la partición y la carpeta de versión que el metastore tiene vigente;
5. la versión SCD2 del profesional a la que apunta el hecho;
6. su fila en bi.v_citas, que es lo que ve Superset.

Es una herramienta de diagnóstico, no una transformación: recorre los archivos crudos en Python (como `zgrep`)
porque el crudo no está en el catálogo. Solo lee; no cambia nada.
"""

from __future__ import annotations

import gzip
import json
import re
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from medicitas_olap import thrift
from medicitas_olap.config import ENTORNOS
from medicitas_olap.ctl import Control


def _filas(sql: str) -> list[dict[str, Any]]:
    """Una consulta por Thrift, con los nombres de las columnas."""
    import contextlib

    with contextlib.closing(thrift.conectar()) as conexion, contextlib.closing(conexion.cursor()) as cursor:
        cursor.execute(sql)
        columnas = [descripcion[0].split(".")[-1] for descripcion in cursor.description]
        return [dict(zip(columnas, fila)) for fila in cursor.fetchall()]


def _oltp(oltp_dsn: str, clinica_id: int, cita_id: int) -> dict[str, Any] | None:
    if not oltp_dsn:
        return None
    with psycopg.connect(oltp_dsn) as conexion, conexion.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            "SELECT * FROM olap.v_citas WHERE clinica_id = %s AND cita_id = %s", (clinica_id, cita_id)
        ).fetchone()


def _en_lotes(control: Control, clinica_id: int, cita_id: int) -> list[dict[str, Any]]:
    """Cada copia de la cita en los lotes crudos LISTO, con el estado del lote."""
    with control.conectar() as conexion, conexion.cursor(row_factory=dict_row) as cursor:
        lotes = cursor.execute(
            "SELECT lote_id, modo, ruta, aplicado_en_pub FROM lote WHERE estado = 'LISTO' AND ruta IS NOT NULL "
            "ORDER BY lote_id"
        ).fetchall()
    return copias_en_lotes(lotes, clinica_id, cita_id)


def copias_en_lotes(lotes: list[dict[str, Any]], clinica_id: int, cita_id: int) -> list[dict[str, Any]]:
    """Las líneas de esos lotes que traen la cita, también las que no son JSON válido."""
    marca = re.compile(rf'"cita_id":\s*{cita_id}(?!\d)')  # el número completo: la cita 1 no es la 10
    copias = []
    for lote in lotes:
        for archivo in sorted(Path(lote["ruta"], "citas").glob("*.json.gz")):
            with gzip.open(archivo, "rt", encoding="utf-8") as entrada:
                for linea in entrada:
                    if not marca.search(linea):
                        continue
                    try:
                        registro = json.loads(linea)
                    except json.JSONDecodeError:
                        registro = {"registro_malformado": linea.strip()}
                    if str(registro.get("clinica_id", clinica_id)) == str(clinica_id):
                        copias.append({"lote_id": lote["lote_id"], "modo": lote["modo"],
                                       "aplicado_en_pub": lote["aplicado_en_pub"],
                                       **{c: registro.get(c) for c in ("version", "estado", "change_seq")}})
    return copias


def rastrear(clinica_codigo: str, cita_id: int, entorno: str = "principal",
             control: Control | None = None, oltp_dsn: str | None = None) -> dict[str, Any]:
    """El recorrido completo de la cita, como diccionario. imprimir() lo muestra paso por paso."""
    from medicitas_olap.extraccion import OLTP_DSN

    datos = ENTORNOS[entorno]
    wh, bi = datos.base_hive, datos.base_bi
    cita_id = int(cita_id)
    clinicas = _filas(f"SELECT clinica_id FROM {wh}.dim_clinica WHERE codigo = '{clinica_codigo.replace(chr(39), '')}'")
    if not clinicas:
        raise LookupError(f"la clínica {clinica_codigo} no está en {wh}.dim_clinica")
    clinica_id = clinicas[0]["clinica_id"]
    hecho = _filas(
        f"SELECT mes_atencion, estado, version_aplicada, lote_aplicado, profesional_id, profesional_sk, creada_en_utc "
        f"FROM {wh}.fact_cita WHERE clinica_id = {clinica_id} AND cita_id = {cita_id}"
    )
    recorrido: dict[str, Any] = {
        "oltp": _oltp(OLTP_DSN if oltp_dsn is None else oltp_dsn, clinica_id, cita_id),
        "lotes": _en_lotes(control or Control(), clinica_id, cita_id),
        "cuarentena": _filas(
            f"SELECT lote, motivo, clase, detectado_en FROM {wh}.cuarentena "
            f"WHERE clinica_id = {clinica_id} AND cita_id = {cita_id} ORDER BY lote"
        ),
        "hecho": hecho[0] if hecho else None,
        "particion": None,
        "profesional": None,
        "bi": None,
    }
    if hecho:
        mes = hecho[0]["mes_atencion"]
        detalle = thrift.consultar(f"DESCRIBE FORMATTED {wh}.fact_cita PARTITION (mes_atencion='{mes}')")
        ubicacion = next((f[1].strip() for f in detalle if (f[0] or "").strip() == "Location"), None)
        recorrido["particion"] = {"mes_atencion": mes, "ubicacion": ubicacion}
        version = _filas(
            f"SELECT profesional_sk, profesional_id, nombre_mostrado, especialidades, vigente_desde, vigente_hasta, "
            f"es_actual, es_inferido FROM {wh}.dim_profesional WHERE profesional_sk = {hecho[0]['profesional_sk']}"
        )
        recorrido["profesional"] = version[0] if version else None
        vista = _filas(
            f"SELECT * FROM {bi}.v_citas WHERE clinica_codigo = '{clinica_codigo.replace(chr(39), '')}' "
            f"AND cita_id = {cita_id}"
        )
        recorrido["bi"] = vista[0] if vista else None
    return recorrido


def imprimir(clinica_codigo: str, cita_id: int, recorrido: dict[str, Any]) -> None:
    titulos = {
        "oltp": "1. OLTP (olap.v_citas)",
        "lotes": "2. Lotes crudos que la traen",
        "cuarentena": "3. Cuarentena",
        "hecho": "4. wh.fact_cita",
        "particion": "   partición y carpeta vigente",
        "profesional": "5. Versión SCD2 del profesional (al crear la cita)",
        "bi": "6. bi.v_citas (lo que ve Superset)",
    }
    print(f"Rastreo de la cita {cita_id} de {clinica_codigo}")
    for clave, titulo in titulos.items():
        valor = recorrido[clave]
        print(f"\n{titulo}")
        if not valor:
            print("   (nada)")
        for fila in valor if isinstance(valor, list) else [valor] if valor else []:
            print("   " + ", ".join(f"{k}={v}" for k, v in fila.items()))
