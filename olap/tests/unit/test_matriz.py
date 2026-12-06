"""Matriz requisito–prueba–evidencia (tests/herramientas/matriz.py): cómo resume cada requisito.

Sin servicios: generar() solo recibe la lista de resultados que escriben conftest.py (pytest) y probar.sh (scripts).
"""

from __future__ import annotations

import pytest

from tests.herramientas import matriz


def _caso(prueba: str, codigos: list[str], resultado: str, **extra) -> dict:
    return {"prueba": prueba, "codigos": codigos, "resultado": resultado, "descripcion": "—", **extra}


def _fila(bloque: str, codigo: str) -> str:
    return next(linea for linea in bloque.splitlines() if linea.startswith(f"| {codigo} |"))


@pytest.mark.req("E2-11")
def test_prueba_saltada_no_marca_falla():
    """Una prueba que se salta (por ejemplo, la que corre aparte en reinicio-ca1.sh) no pone ❌ al requisito."""
    bloque = matriz.generar(
        [
            _caso("tests/integracion/test_a.py::test_uno", ["CA1"], "passed"),
            _caso("tests/integracion/test_b.py::test_dos", ["CA1"], "skipped"),
        ],
        "evidencias/junit-olap.xml",
    )
    fila = _fila(bloque, "CA1")
    assert "❌" not in fila
    assert "1/1 ✅" in fila and "1 ⏭️" in fila


@pytest.mark.req("E2-11")
def test_una_falla_marca_el_requisito():
    """Basta una prueba fallida para que el requisito quede en ❌."""
    bloque = matriz.generar(
        [
            _caso("tests/unit/test_a.py::test_uno", ["E2-5"], "passed"),
            _caso("tests/unit/test_a.py::test_dos", ["E2-5"], "failed"),
        ],
        "evidencias/junit-olap.xml",
    )
    assert "1/2 ❌" in _fila(bloque, "E2-5")


@pytest.mark.req("E2-11")
def test_requisito_solo_con_saltadas_no_queda_verde():
    """Si todas las pruebas de un requisito se saltaron, no hay evidencia: nunca ✅."""
    bloque = matriz.generar(
        [_caso("tests/integracion/test_a.py::test_uno", ["CA7"], "skipped")], "evidencias/junit-olap.xml"
    )
    fila = _fila(bloque, "CA7")
    assert "✅" not in fila and "⏭️" in fila


@pytest.mark.req("E2-11", "CA8")
def test_scripts_entran_con_su_evidencia():
    """Las verificaciones en shell (regresión de la Etapa 1, reinicio, red) cuentan para su requisito y enlazan su
    registro; el requisito deja de figurar como 'sin prueba'."""
    bloque = matriz.generar(
        [
            _caso("tests/unit/test_generador.py::test_x", ["CA8"], "passed"),
            _caso(
                "scripts/etapa2/regresion-etapa1.sh",
                ["CA8"],
                "passed",
                evidencia="evidencias/scripts/regresion-etapa1.txt",
            ),
        ],
        "evidencias/junit-olap.xml",
    )
    fila = _fila(bloque, "CA8")
    assert "`scripts/etapa2/regresion-etapa1.sh`" in fila
    assert "(evidencias/scripts/regresion-etapa1.txt)" in fila
    assert "(evidencias/junit-olap.xml)" in fila
    assert "2/2 ✅" in fila
    sin_prueba = next(linea for linea in bloque.splitlines() if linea.startswith("**Requisitos sin prueba"))
    assert "CA8" not in sin_prueba
