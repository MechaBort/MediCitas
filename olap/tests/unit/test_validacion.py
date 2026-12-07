"""Etapa 6: validación de las citas crudas, cuarentena con motivo y miembros inferidos.

Corren con Spark local (fixture spark), sin servicios.
"""

from __future__ import annotations

import pytest
from pyspark.sql import functions as F

from tests.unit.crudo import aplicar, cita, filas_por_cita, malformado, vacio

INICIO = "2025-03-10T15:00:00.000000Z"

MOTIVOS = [
    ("REGISTRO_MALFORMADO", "INVALIDO", malformado()),
    ("REGISTRO_MALFORMADO", "INVALIDO", cita(7, profesional_id="abc")),
    ("CAMPO_OBLIGATORIO:estado", "INVALIDO", cita(7, estado=None)),
    ("CAMPO_OBLIGATORIO:atencion_inicio", "INVALIDO", cita(7, atencion_inicio=None)),
    ("ESTADO_INVALIDO", "INVALIDO", cita(7, estado="perdida")),
    ("FECHA_INVALIDA", "INVALIDO", cita(7, creada_en="ayer por la tarde")),
    ("PERIODO_INVALIDO", "INVALIDO", cita(7, atencion_fin=INICIO)),
    ("VERSION_INVALIDA", "INVALIDO", cita(7, version="0")),
    ("VERSION_INVALIDA", "INVALIDO", cita(7, version="dos")),
    # El profesional 300 existe, pero es de la clínica 3: la cita dice clínica 1.
    ("CLINICA_INCONSISTENTE", "CONFLICTO", cita(7, profesional_id="300")),
]


@pytest.mark.req("E2-5", "CA5")
@pytest.mark.parametrize("motivo, clase, registro", MOTIVOS, ids=[f"{m}-{i}" for i, (m, _, _) in enumerate(MOTIVOS)])
def test_rechaza_con_motivo(spark, motivo, clase, registro):
    """Un registro inválido va a cuarentena con su motivo, su clase y su lote; las citas válidas del lote siguen."""
    _, resultado = aplicar(spark, vacio(spark), [registro, cita(8)], numero=5)
    rechazos = resultado.cuarentena.where(F.col("entidad") == "citas").collect()
    assert [(r["motivo"], r["clase"], r["lote"]) for r in rechazos] == [(motivo, clase, 5)]
    assert rechazos[0]["registro_json"], "el registro crudo queda guardado para explicar el rechazo"
    assert set(filas_por_cita(resultado.fact)) == {8}
    assert resultado.conteos.cuarentena == 1 and resultado.conteos.aplicados == 1


@pytest.mark.req("E2-5", "E2-7")
def test_referencia_desconocida_crea_inferido_sin_perder_cita(spark):
    """Un profesional y un servicio desconocidos crean miembros inferidos con su SK definitiva; la cita no se pierde."""
    estado, resultado = aplicar(spark, vacio(spark), [cita(1, profesional_id="777", servicio_id="888")])
    hecho = filas_por_cita(resultado.fact)[1]
    profesional = estado.dim_profesional.where("profesional_id = 777").collect()
    servicio = estado.dim_servicio.where("servicio_id = 888").collect()
    assert [(p["es_inferido"], p["nombre_mostrado"], p["clinica_id"]) for p in profesional] == [(True, "Pendiente", 1)]
    assert [(s["es_inferido"], s["nombre"], s["clinica_id"]) for s in servicio] == [(True, "Pendiente", 1)]
    assert hecho["profesional_sk"] == profesional[0]["profesional_sk"]
    assert hecho["servicio_sk"] == servicio[0]["servicio_sk"]
    assert resultado.conteos.inferidos == 2 and resultado.conteos.aplicados == 1

    # Llega el profesional real: reemplaza al inferido con la misma SK y el hecho no se toca.
    real = {"profesional_id": "777", "clinica_id": "1", "nombre_mostrado": "Eva Ruiz", "especialidades": "Pediatría",
            "activo": "true", "cambio_en": "2025-03-02T00:00:00.000000Z"}
    from tests.unit.crudo import PROFESIONALES

    despues, segundo = aplicar(spark, estado, [], numero=2, profesionales=[*PROFESIONALES, real])
    fila = despues.dim_profesional.where("profesional_id = 777").collect()
    assert [(f["es_inferido"], f["nombre_mostrado"], f["profesional_sk"]) for f in fila] == [
        (False, "Eva Ruiz", profesional[0]["profesional_sk"])
    ]
    assert segundo.particiones == [], "la dimensión tardía no obliga a reescribir el hecho"
