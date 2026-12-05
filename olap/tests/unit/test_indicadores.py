"""Etapa 10: el SQL de los indicadores, sin servicios (la conciliación con datos está en test_conciliacion.py)."""

from __future__ import annotations

import re

import pytest

from medicitas_olap import indicadores


@pytest.mark.req("E2-9")
@pytest.mark.parametrize("nombre", indicadores.NOMBRES)
def test_indicador_usa_parametros_y_la_vista_bi(nombre):
    """Cada consulta lee bi.v_citas (la base del entorno), filtra clínica y periodo por mes_atencion BETWEEN (poda de
    particiones, Etapa 12) y recibe los cuatro parámetros como %(nombre)s, que PyHive escapa."""
    texto = indicadores.sql(nombre)
    assert "FROM bi.v_citas" in texto
    assert "mes_atencion BETWEEN %(desde)s AND %(hasta)s" in texto
    assert {"clinica_codigo", "desde", "hasta", "desglose"} <= set(re.findall(r"%\((\w+)\)s", texto))
    assert not re.search(r"(?<!:):[a-z_]+", texto.replace("%(", "")), "quedó un parámetro sin convertir"
    assert "FROM bi_perf.v_citas" in indicadores.sql(nombre, "perf")


@pytest.mark.req("E2-9", "CA6")
def test_formulas_con_denominador_nulo():
    """Las tasas dividen por NULLIF(…, 0): sin denominador dan NULL ("sin datos"), nunca 0. La anticipación excluye
    las reprogramadas y la cancelación no las cuenta en el denominador."""
    plano = {nombre: " ".join(indicadores.consulta(nombre).split()) for nombre in indicadores.NOMBRES}
    assert "SUM(es_ausente) / NULLIF(SUM(es_atendida) + SUM(es_ausente), 0)" in plano["ausentismo"]
    assert ("SUM(es_cancelada) / NULLIF(SUM(es_reservada) + SUM(es_atendida) + SUM(es_ausente) + SUM(es_cancelada), 0)"
            in plano["cancelacion"])
    assert "AVG(CASE WHEN es_reprogramada = 0 THEN anticipacion_horas END)" in plano["anticipacion"]
    assert "count(*)" in plano["estados"] and "estado" in plano["estados"]


@pytest.mark.req("E2-9")
def test_parametros_invalidos_se_rechazan_antes_de_consultar():
    """Un indicador, un desglose o un mes inválidos fallan antes de abrir una sesión de Thrift."""
    with pytest.raises(ValueError, match="indicador"):
        indicadores.calcular("ocupacion", "CTRL-A", "2025-01", "2025-03")
    with pytest.raises(ValueError, match="desglose"):
        indicadores.calcular("ausentismo", "CTRL-A", "2025-01", "2025-03", "paciente")
    with pytest.raises(ValueError, match="mes"):
        indicadores.calcular("ausentismo", "CTRL-A", "2025-1", "2025-03")
