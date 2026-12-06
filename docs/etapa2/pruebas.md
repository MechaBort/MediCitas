# Plan y reporte de pruebas de aceptación (Etapa 13, CA1–CA8)

Este documento resume la cobertura automatizada de todos los criterios de aceptación (**CA1–CA8**), los requisitos técnicos (**E2-1** a **E2-12**) y el módulo **SCD tipo 2**, así como los comandos reproducibles y las evidencias generadas.

La matriz detallada requisito–prueba–evidencia se genera automáticamente a partir de los decoradores `@pytest.mark.req(...)` y los docstrings de cada prueba en [matriz-trazabilidad.md](matriz-trazabilidad.md) mediante `scripts/etapa2/pruebas.sh`.

## 1. Comando único del evaluador

```bash
scripts/etapa2/probar.sh            # sobre la pila ya levantada
scripts/etapa2/probar.sh --limpio   # instalación desde cero (down -v && up --build -d)
```

Orquesta en orden: arranque y salud de contenedores → `control.sh` → `pruebas.sh` (unitarias + integración + Superset + CA2 + privacidad) → `test_red_superset.sh` → `reinicio-ca1.sh` → `regresion-etapa1.sh` → `rendimiento.sh --rapido` → `recursos.sh`.

## 2. Resumen de cobertura por criterio de aceptación (CA1–CA8)

| Criterio | Requisitos cubiertos | Pruebas / Scripts automatizados | Preparación | Resultado esperado | Resultado obtenido y evidencia |
|---|---|---|---|---|---|
| **CA1. Instalación limpia y persistencia tras reinicio** | E2-7, E2-11 | `docker compose up --build -d`, `scripts/etapa2/humo.sh`, `scripts/etapa2/reinicio-ca1.sh`, `test_catalogo.py` | Pila limpia tras `.env`; reinicio de `hive-metastore`, `spark-thrift` y `superset`. | Catálogo consultable por nombre en sesión nueva sin vistas temporales; bloqueo y configuración de Superset intactos tras reiniciar. | **PASS** — `humo.sh` y `reinicio-ca1.sh` (fases 1, 2 y 3 en verde); recursos en [evidencias/recursos.txt](evidencias/recursos.txt). |
| **CA2. Recorrido real (API → OLTP → DAG → Warehouse)** | E2-1, E2-2, E2-6, E2-8 | `tests/integracion/test_recorrido_api.py` (3 pruebas) | Token real de Keycloak (`recepcion.sanjose`); creación/cancelación, desenlace y reprogramación vía gateway Nginx; corrida incremental del DAG por REST. | Cita cancelada con versión 2, desenlace `atendida` en `bi.v_citas`, y reprogramación con original `reprogramada` + nueva vinculada por `cita_origen_id`. | **PASS** — 3/3 en verde (`test_recorrido_api.py`). |
| **CA3. Repetición e idempotencia** | E2-3, E2-5, E2-8 | `test_fusion.py`, `test_transformacion.py`, `test_conciliacion.py::test_repetir_lote_deja_hechos_e_indicadores_iguales` | Inyección de duplicados y reprocesamiento del mismo lote. | Mismo hash SHA-256 en hechos e indicadores; sin citas duplicadas. | **PASS** — verificado en unitarias e integración (`junit-olap.xml`). |
| **CA4. Recuperación ante fallas y concurrencia** | E2-2, E2-3, E2-6, E2-8 | `test_contrato_oltp.py`, `test_extraccion.py`, `test_publicacion.py`, `test_dag.py`, `scripts/etapa2/reinicio-ca1.sh` | Fallas inyectadas durante escritura de lote, staging y publicación de particiones; escritor concurrente durante corte. | Archivos incompletos nunca quedan LISTO; compuerta `bi` bloqueada hasta recuperar; sin pérdida de citas ajenas al lote. | **PASS** — incluyendo recuperación tras reinicio en `reinicio-ca1.sh`. |
| **CA5. Calidad, cuarentena y orden de versiones** | E2-5, E2-8 | `test_validacion.py`, `test_calidad.py`, `test_conciliacion.py` | Lote de anomalías (`ESTADO_INVALIDO`, `CONFLICTO_VERSION`, versión atrasada). | Inválidos en `wh.cuarentena` con motivo; versión anterior no revierte estado; conflicto resuelto de forma determinista. | **PASS** — verificado en `test_calidad.py` y conjunto de control. |
| **CA6. Conciliación e indicadores en Superset** | E2-9, E2-8 | `test_indicadores.py`, `test_conciliacion.py`, `test_superset_dashboard.py` (4 pruebas) | Conjunto de control (`scripts/etapa2/control.sh`) y esperados independientes en [esperados.yaml](../../olap/datos/control/esperados.yaml). | 4 indicadores coinciden con esperados (incluyendo periodos vacíos y denominadores nulos); actualización sin `force` tras lote; error no cacheado con compuerta cerrada. | **PASS** — 4/4 en `test_superset_dashboard.py` + conciliación Spark SQL. |
| **CA7. Aislamiento por clínica y privacidad** | E2-10 | `test_superset_aislamiento.py` (6 pruebas), `test_privacidad.py` (2 pruebas), `scripts/etapa2/test_red_superset.sh` | Cuentas restringidas `analista.*`, usuario sin rol de clínica, intentos de manipulación de filtros/`extras.where`/subconsultas/caché y verificación DNS/PII. | Cada clínica ve solo sus filas; 403/401 en SQL Lab, edición, RLS, conexiones, muestras y `v_calidad`; `operacion-etl` denegado; sin PII en crudo/warehouse/logs; `superset` aislado en red `bi`. | **PASS** — 6/6 aislamiento + 2/2 privacidad + `test_red_superset.sh`. |
| **CA8. Regresión Etapa 1 y experimento de rendimiento** | E2-12, §1 | `scripts/etapa2/regresion-etapa1.sh`, `tests/unit/test_generador.py` (2 pruebas), `scripts/etapa2/rendimiento.sh` | Proyecto Compose aislado `mc-ca8` para la suite Node de Etapa 1; `wh_perf` con 432 500 citas para poda A/B. | 167/167 pruebas Etapa 1 en verde; generador determinista y variantes A/B equivalentes con poda verificada en plan y mediciones. | **PASS** — 167/167 en [evidencias/regresion-etapa1.txt](evidencias/regresion-etapa1.txt); 2/2 en `test_generador.py`; informe en [rendimiento.md](rendimiento.md). |
| **SCD tipo 2 (`dim_profesional`)** | §5, R7 | `test_scd2.py`, `test_scd2_e2e.py`, `test_conciliacion.py::test_scd2_control_antes_y_despues` | Citas antes y después de un cambio de especialidad del profesional; repetición del cambio y actualización de estado. | Vigencias sin solape, claves sustitutas estables, asociación histórica por fecha de creación preservada al cambiar estado. | **PASS** — verificado en unitarias, E2E y conjunto de control. |

## 3. Evidencias generadas en el repositorio

- [evidencias/regresion-etapa1.txt](evidencias/regresion-etapa1.txt): salida completa de la regresión aislada de la Etapa 1 (167/167).
- [evidencias/recursos.txt](evidencias/recursos.txt): `docker compose ps` y `docker stats --no-stream` de toda la pila.
- [evidencias/ctl-ejecuciones.txt](evidencias/ctl-ejecuciones.txt) y [evidencias/ctl-metricas.txt](evidencias/ctl-metricas.txt): registro real de `ctl.ejecucion` y `ctl.metrica_tarea`.
- [evidencias/rendimiento/](evidencias/rendimiento/): `entorno.txt`, `volumen.txt`, `mediciones.csv`, `plan_A.txt`, `plan_B.txt`, `resultado_A.json`, `resultado_B.json`, `resumen.json`.
- [evidencias/junit-olap.xml](evidencias/junit-olap.xml) y [matriz-trazabilidad.md](matriz-trazabilidad.md): reporte JUnit y matriz generada por `scripts/etapa2/pruebas.sh`.
