# Plan y reporte de pruebas de aceptación (Etapa 13, CA1–CA8)

Este documento resume la cobertura automatizada de todos los criterios de aceptación (**CA1–CA8**), los requisitos técnicos (**E2-1** a **E2-12**) y el módulo **SCD tipo 2**, así como los comandos reproducibles y las evidencias generadas.

La matriz detallada requisito–prueba–evidencia se genera automáticamente a partir de los decoradores `@pytest.mark.req(...)` y los docstrings de cada prueba en [matriz-trazabilidad.md](matriz-trazabilidad.md) mediante `scripts/etapa2/pruebas.sh`.

## 1. Comando único del evaluador

```bash
scripts/etapa2/probar.sh            # sobre la pila ya levantada
scripts/etapa2/probar.sh --limpio   # instalación desde cero (down -v && up --build -d)
```

Orquesta en orden: arranque y salud de contenedores → `control.sh` → `pruebas.sh` (unitarias + integración + Superset + CA2 + privacidad) → `test_red_superset.sh` → `reinicio-ca1.sh` → `regresion-etapa1.sh` → `rendimiento.sh --rapido` → `recursos.sh` → exportación de `ctl.ejecucion` y `ctl.metrica_tarea` → matriz de trazabilidad.

- Cada verificación en shell deja su registro sin colores en [`evidencias/scripts/`](evidencias/scripts/) y su resultado en [`evidencias/resultados-scripts.json`](evidencias/resultados-scripts.json). La matriz los cruza con [`evidencias/resultados-pytest.json`](evidencias/resultados-pytest.json), así que también muestra los requisitos que solo se prueban en shell.
- Si un paso falla, los siguientes se corren igual; al final el comando dice cuáles fallaron y termina con error.
- Una prueba saltada aparece como ⏭️ en la matriz, nunca como aprobada. La única que se salta en la suite normal es `test_publicacion.py::test_bloqueo_persiste_tras_reinicio`: necesita reiniciar contenedores y la corre `reinicio-ca1.sh` por fases.
- El modo `--rapido` del experimento de rendimiento escribe en `evidencias/tmp/rendimiento-rapido/` y no pisa los números del informe ([rendimiento.md](rendimiento.md)).

### Última corrida completa

`COMPOSE_PROJECT_NAME=mc-final scripts/etapa2/probar.sh --limpio`, el 2026-12-06, en la máquina de Sebastián (Linux, 8 núcleos, 15 GiB, Docker 29.10.1). El script lo escribió Fabricio en otra máquina, así que esta corrida es la prueba en una segunda máquina (plan, Etapa 13, paso 7).

| Paso | Resultado |
|---|---|
| Instalación limpia y salud de los 9 servicios principales | en verde |
| `control.sh` (4 corridas del DAG) | 26/26 citas de control en `bi.v_citas` |
| `pruebas.sh` (pytest) | **161 pasaron, 1 saltada, 0 fallaron** (62 unitarias y 100 de integración), 48 min 46 s |
| `test_red_superset.sh` | en verde |
| `reinicio-ca1.sh` | fases 1, 2 y 3 en verde |
| `regresion-etapa1.sh` | **167/167** pruebas de la Etapa 1 |
| `rendimiento.sh --rapido` | mismo hash en A y B; B lee 3 de 12 archivos |
| Total | 67 min, de 16:22 a 17:29 UTC; terminó con `Suite de aceptación CA1–CA8 completada en verde` |

Después de esa corrida se corrigió el reinicio del entorno perf ([rendimiento.md](rendimiento.md), sección 6) y se agregó
una prueba. Por eso se repitieron `control.sh` (26/26) y `pruebas.sh` el mismo día: **162 pasaron, 1 saltada, 0 fallaron**
(62 unitarias y 101 de integración), en 52 min 39 s. El JUnit, `resultados-pytest.json` y la matriz son de esta segunda
corrida; los resultados de los scripts son de la primera.

## 2. Resumen de cobertura por criterio de aceptación (CA1–CA8)

| Criterio | Requisitos cubiertos | Pruebas / Scripts automatizados | Preparación | Resultado esperado | Resultado obtenido y evidencia |
|---|---|---|---|---|---|
| **CA1. Instalación limpia y persistencia tras reinicio** | E2-7, E2-11 | `docker compose up --build -d`, `scripts/etapa2/humo.sh`, `scripts/etapa2/reinicio-ca1.sh`, `test_catalogo.py` | Pila limpia tras `.env`; reinicio de `hive-metastore`, `spark-thrift` y `superset`. | Catálogo consultable por nombre en sesión nueva sin vistas temporales; bloqueo y configuración de Superset intactos tras reiniciar. | **PASS** — `humo.sh` y `reinicio-ca1.sh` (fases 1, 2 y 3 en verde); recursos en [evidencias/recursos.txt](evidencias/recursos.txt). |
| **CA2. Recorrido real (API → OLTP → DAG → Warehouse)** | E2-1, E2-2, E2-6, E2-8 | `tests/integracion/test_recorrido_api.py` (3 pruebas) | Token real de Keycloak (`recepcion.sanjose`); creación/cancelación, desenlace y reprogramación vía gateway Nginx; corrida incremental del DAG por REST. | Cita cancelada con versión 2, desenlace `atendida` en `bi.v_citas`, y reprogramación con original `reprogramada` + nueva vinculada por `cita_origen_id`. | **PASS** — 3/3 en verde (`test_recorrido_api.py`). |
| **CA3. Repetición e idempotencia** | E2-3, E2-5, E2-8 | `test_fusion.py`, `test_transformacion.py`, `test_conciliacion.py::test_repetir_lote_deja_hechos_e_indicadores_iguales` | Inyección de duplicados y reprocesamiento del mismo lote. | Mismo hash SHA-256 en hechos e indicadores; sin citas duplicadas. | **PASS** — verificado en unitarias e integración (`junit-olap.xml`). |
| **CA4. Recuperación ante fallas y concurrencia** | E2-2, E2-3, E2-6, E2-8 | `test_contrato_oltp.py`, `test_extraccion.py`, `test_publicacion.py`, `test_dag.py`, `scripts/etapa2/reinicio-ca1.sh` | Fallas inyectadas durante escritura de lote, staging y publicación de particiones; escritor concurrente durante corte. | Archivos incompletos nunca quedan LISTO; compuerta `bi` bloqueada hasta recuperar; sin pérdida de citas ajenas al lote. | **PASS** — incluyendo recuperación tras reinicio en `reinicio-ca1.sh`. |
| **CA5. Calidad, cuarentena y orden de versiones** | E2-5, E2-8 | `test_validacion.py`, `test_calidad.py`, `test_conciliacion.py` | Lote de anomalías (`ESTADO_INVALIDO`, `CONFLICTO_VERSION`, versión atrasada). | Inválidos en `wh.cuarentena` con motivo; versión anterior no revierte estado; conflicto resuelto de forma determinista. | **PASS** — verificado en `test_calidad.py` y conjunto de control. |
| **CA6. Conciliación e indicadores en Superset** | E2-9, E2-8 | `test_indicadores.py`, `test_conciliacion.py`, `test_superset_dashboard.py` (5 pruebas) | Conjunto de control (`scripts/etapa2/control.sh`) y esperados independientes en [esperados.yaml](../../olap/datos/control/esperados.yaml). | 4 indicadores coinciden con esperados (incluyendo periodos vacíos y denominadores nulos), consultados con la configuración guardada de cada gráfico; las tablas por profesional y por servicio coinciden con los mismos esperados; actualización sin `force` tras lote; error no cacheado con compuerta cerrada. | **PASS** — 5/5 en `test_superset_dashboard.py` + 14/14 en `test_conciliacion.py`. |
| **CA7. Aislamiento por clínica y privacidad** | E2-10 | `test_superset_aislamiento.py` (6 pruebas), `test_privacidad.py` (2 pruebas), `scripts/etapa2/test_red_superset.sh` | Cuentas restringidas `analista.*`, usuario sin rol de clínica, intentos de manipulación de filtros/`extras.where`/subconsultas/caché y verificación DNS/PII. | Cada clínica ve solo sus filas; 403/401 en SQL Lab, edición, RLS, conexiones, muestras y `v_calidad`; `operacion-etl` denegado; sin identificaciones, contactos ni notas clínicas reales en los lotes crudos, en los valores de texto de los Parquet (leídos con pyarrow) ni en los logs de Airflow; `superset` aislado en red `bi`. | **PASS** — 6/6 aislamiento + 2/2 privacidad + `test_red_superset.sh`. |
| **CA8. Regresión Etapa 1 y experimento de rendimiento** | E2-12, §1 | `scripts/etapa2/regresion-etapa1.sh`, `tests/unit/test_generador.py` (2 pruebas), `scripts/etapa2/rendimiento.sh` | Proyecto Compose aislado `mc-ca8` para la suite Node de Etapa 1; `wh_perf` con 432 500 citas para poda A/B. | 167/167 pruebas Etapa 1 en verde; generador determinista y variantes A/B equivalentes con poda verificada en plan y mediciones. | **PASS** — 167/167 en [evidencias/regresion-etapa1.txt](evidencias/regresion-etapa1.txt); 2/2 en `test_generador.py`; informe en [rendimiento.md](rendimiento.md). |
| **SCD tipo 2 (`dim_profesional`)** | §5, R7 | `test_scd2.py`, `test_scd2_e2e.py`, `test_conciliacion.py::test_scd2_control_antes_y_despues` | Citas antes y después de un cambio de especialidad del profesional; repetición del cambio y actualización de estado. | Vigencias sin solape, claves sustitutas estables, asociación histórica por fecha de creación preservada al cambiar estado. | **PASS** — verificado en unitarias, E2E y conjunto de control. |

## 3. Evidencias generadas en el repositorio

- [evidencias/scripts/](evidencias/scripts/): el registro de cada verificación en shell (`red-superset.txt`, `reinicio-ca1.txt`, `regresion-etapa1.txt`, `rendimiento-rapido.txt`), y su resultado en [evidencias/resultados-scripts.json](evidencias/resultados-scripts.json).
- [evidencias/regresion-etapa1.txt](evidencias/regresion-etapa1.txt): salida completa de la regresión aislada de la Etapa 1 (167/167).
- [evidencias/recursos.txt](evidencias/recursos.txt): `docker compose ps` y `docker stats --no-stream` de toda la pila.
- [evidencias/ctl-ejecuciones.txt](evidencias/ctl-ejecuciones.txt) y [evidencias/ctl-metricas.txt](evidencias/ctl-metricas.txt): registro real de `ctl.ejecucion` y `ctl.metrica_tarea`.
- [evidencias/rendimiento/](evidencias/rendimiento/): `entorno.txt`, `volumen.txt`, `mediciones.csv`, `plan_A.txt`, `plan_B.txt`, `resultado_A.json`, `resultado_B.json`, `resumen.json`.
- [evidencias/junit-olap.xml](evidencias/junit-olap.xml), [evidencias/resultados-pytest.json](evidencias/resultados-pytest.json) y [matriz-trazabilidad.md](matriz-trazabilidad.md): reporte JUnit, resultado por prueba y matriz generada por `scripts/etapa2/probar.sh` (o por `pruebas.sh`, solo con pytest).
- [evidencias/rendimiento/maquina2-AB/](evidencias/rendimiento/maquina2-AB/) y [maquina2-BA/](evidencias/rendimiento/maquina2-BA/): el experimento de rendimiento repetido en la segunda máquina, en los dos órdenes.
