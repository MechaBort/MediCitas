"""Manifiesto de los lotes crudos: escritura atómica y validación contra los archivos (sin servicios externos)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from medicitas_olap import manifiesto


def lote_de_prueba(dir_lote: Path, filas: int = 3) -> None:
    """Un lote mínimo: una entidad con un archivo JSON Lines gzip y su manifiesto correcto."""
    (dir_lote / "citas").mkdir(parents=True)
    archivo = dir_lote / "citas" / "part-00000.json.gz"
    with gzip.open(archivo, "wt", encoding="utf-8") as salida:
        for i in range(filas):
            salida.write(json.dumps({"cita_id": i}) + "\n")
    (dir_lote / "citas" / "_SUCCESS").touch()  # lo escribe Spark; la validación debe ignorarlo
    n, sha = manifiesto.describir_archivo(archivo)
    manifiesto.escribir_atomico(dir_lote, {
        "estado": "COMPLETO",
        "entidades": {"citas": {"filas": n, "archivos": [{"ruta": "citas/part-00000.json.gz", "filas": n, "sha256": sha}]}},
    })


@pytest.mark.req("E2-3")
def test_lote_correcto_es_valido(tmp_path):
    lote_de_prueba(tmp_path)
    resultado = manifiesto.validar(tmp_path)
    assert resultado.valido, resultado.errores
    assert resultado.filas == {"citas": 3}


@pytest.mark.req("E2-3", "CA4")
def test_sin_manifiesto_no_es_un_lote(tmp_path):
    lote_de_prueba(tmp_path)
    (tmp_path / manifiesto.NOMBRE).unlink()
    assert not manifiesto.validar(tmp_path).valido


@pytest.mark.req("E2-3", "CA4")
def test_manifiesto_atomico_no_deja_parcial(tmp_path, monkeypatch):
    """Si la escritura del manifiesto se corta, no queda un _MANIFIESTO.json a medias que parezca válido."""
    def json_que_falla(*_args, **_kwargs):
        raise OSError("disco lleno")

    monkeypatch.setattr(manifiesto.json, "dump", json_que_falla)
    with pytest.raises(OSError):
        manifiesto.escribir_atomico(tmp_path, {"estado": "COMPLETO"})
    assert not (tmp_path / manifiesto.NOMBRE).exists()


@pytest.mark.req("E2-3")
def test_detecta_archivo_alterado(tmp_path):
    lote_de_prueba(tmp_path)
    with gzip.open(tmp_path / "citas" / "part-00000.json.gz", "wt", encoding="utf-8") as salida:
        salida.write('{"cita_id": 0}\n')  # mismo formato, otro contenido y menos filas
    errores = manifiesto.validar(tmp_path).errores
    assert any("SHA-256" in e for e in errores)
    assert any("filas" in e for e in errores)


@pytest.mark.req("E2-3")
def test_detecta_archivo_faltante_y_sobrante(tmp_path):
    lote_de_prueba(tmp_path)
    (tmp_path / "citas" / "part-00000.json.gz").rename(tmp_path / "citas" / "part-00009.json.gz")
    errores = manifiesto.validar(tmp_path).errores
    assert any("falta el archivo" in e for e in errores)
    assert any("no declarado" in e for e in errores)


@pytest.mark.req("E2-3")
def test_estado_incompleto_no_es_valido(tmp_path):
    lote_de_prueba(tmp_path)
    datos = manifiesto.leer(tmp_path)
    datos["estado"] = "EN_CURSO"
    manifiesto.escribir_atomico(tmp_path, datos)
    assert not manifiesto.validar(tmp_path).valido
