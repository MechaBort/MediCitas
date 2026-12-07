"""Etapa 10: la búsqueda de una cita en los lotes crudos (rastreo), sin servicios. El recorrido completo, con datos,
está en tests/integracion/test_calidad.py."""

from __future__ import annotations

import gzip
import json

import pytest

from medicitas_olap import rastreo


def registro(cita_id: int, clinica_id: int = 1) -> str:
    return json.dumps({"clinica_id": clinica_id, "cita_id": cita_id, "version": 1, "estado": "atendida", "change_seq": cita_id})


@pytest.fixture
def lote(tmp_path):
    """Escribe las líneas como un lote crudo y lo devuelve como la fila de ctl.lote que lo describe."""
    def escribir(*lineas: str) -> list[dict]:
        carpeta = tmp_path / "citas"
        carpeta.mkdir()
        with gzip.open(carpeta / "parte-0.json.gz", "wt", encoding="utf-8") as salida:
            salida.write("\n".join(lineas) + "\n")
        return [{"lote_id": 7, "modo": "incremental", "ruta": str(tmp_path), "aplicado_en_pub": 3}]
    return escribir


@pytest.mark.req("E2-7")
def test_rastreo_no_confunde_citas_con_el_mismo_prefijo(lote):
    """La cita 1 no es la 10 ni la 1209: se compara el número completo, no el comienzo del texto."""
    copias = rastreo.copias_en_lotes(lote(registro(1), registro(10), registro(1209)), 1, 1)
    assert [copia["change_seq"] for copia in copias] == [1]


@pytest.mark.req("E2-7")
def test_rastreo_distingue_la_misma_cita_de_otra_clinica(lote):
    """El mismo número de cita en otra clínica no cuenta."""
    assert rastreo.copias_en_lotes(lote(registro(5, clinica_id=2)), 1, 5) == []


@pytest.mark.req("E2-7", "CA5")
def test_rastreo_muestra_un_registro_malformado(lote):
    """Una línea que no es JSON válido pero nombra la cita aparece (sin versión ni estado); la de otra cita, no."""
    copias = rastreo.copias_en_lotes(lote('{"clinica_id": 1, "cita_id": 1, "version": ', '{"clinica_id": 1, "cita_id": 12, "ver'), 1, 1)
    assert len(copias) == 1 and copias[0]["lote_id"] == 7 and copias[0]["version"] is None
