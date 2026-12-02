# Matriz requisito–prueba–evidencia (Etapa 2)

Se genera sola con `scripts/etapa2/pruebas.sh`: cada prueba pytest declara los requisitos que cubre con
`@pytest.mark.req("E2-x", "CAx")`, y [`olap/tests/herramientas/matriz.py`](../../olap/tests/herramientas/matriz.py)
cruza esos códigos con el resultado de la corrida. **No se edita a mano.** La regresión de la Etapa 1 (CA8) se
ejecuta aparte con `scripts/etapa2/regresion-etapa1.sh` y su salida queda en `evidencias/`.

<!-- matriz:inicio -->
| Requisito | Qué exige | Pruebas | Resultado | Evidencia |
|---|---|---|---|---|
| E2-1 | Datos de origen: esquema de extracción, versión monotónica por cita, sin borrado físico | 5 en `integracion/test_contrato_oltp.py` | 5/5 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-2 | Selección incremental y punto de control sin huecos ni empates | 11 en `integracion/test_contrato_oltp.py`, `integracion/test_control.py` | 11/11 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-3 | Lotes crudos recuperables con manifiesto | 6 en `integracion/test_control.py` | 6/6 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-4 | Carga inicial e incremental con corte definido | 1 en `integracion/test_control.py` | 1/1 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-5 | Transformaciones PySpark: esquema explícito, validación, zonas horarias, deduplicación, cuarentena | 2 en `unit/test_utilidades.py` | 2/2 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-6 | DAG de Airflow: tareas, reintentos, parámetros, sin solapes, métricas por ejecución | 5 en `integracion/test_control.py`, `unit/test_utilidades.py` | 5/5 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-7 | Warehouse: estrella en Parquet catalogada en Hive Metastore | — | pendiente | — |
| E2-8 | Actualizaciones idempotentes y publicación recuperable por particiones | 1 en `integracion/test_contrato_oltp.py` | 1/1 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-9 | Cuatro indicadores en Spark SQL y dashboard en Superset | — | pendiente | — |
| E2-10 | Aislamiento por clínica y privacidad | 9 en `integracion/test_contrato_oltp.py` | 9/9 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-11 | Ejecución local reproducible con un solo comando | 2 en `integracion/test_contrato_oltp.py`, `integracion/test_control.py` | 2/2 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-12 | Optimización medida | — | pendiente | — |
| CA1 | Instalación limpia y persistencia tras reiniciar | — | pendiente | — |
| CA2 | Recorrido real desde la API hasta el warehouse | — | pendiente | — |
| CA3 | Repetición: duplicados y el mismo lote dos veces no cambian el resultado | — | pendiente | — |
| CA4 | Recuperación ante fallas de extracción, tarea y publicación | 7 en `integracion/test_contrato_oltp.py`, `integracion/test_control.py`, `unit/test_utilidades.py` | 7/7 ✅ | [JUnit](evidencias/junit-olap.xml) |
| CA5 | Calidad y orden: cuarentena con motivo, versión vieja no revierte | — | pendiente | — |
| CA6 | Conciliación de los indicadores con el conjunto de control | — | pendiente | — |
| CA7 | Aislamiento entre clínicas en Superset | — | pendiente | — |
| CA8 | Regresión de la Etapa 1 y medición reproducible | — | pendiente | — |
| SCD2 | Dimensión profesional SCD tipo 2 (módulo de grupos de tres) | 1 en `integracion/test_contrato_oltp.py` | 1/1 ✅ | [JUnit](evidencias/junit-olap.xml) |

**Requisitos sin prueba todavía:** E2-7, E2-9, E2-12, CA1, CA2, CA3, CA5, CA6, CA7, CA8.

### Detalle por prueba

| Prueba | Requisitos | Resultado | Qué verifica |
|---|---|---|---|
| `integracion/test_contrato_oltp.py::test_actualizacion_de_cita_antigua_es_capturada` | E2-2, CA4 | ✅ | El orden lo da change_seq, no el id: modificar la cita reservada más antigua igual queda después del corte. |
| `integracion/test_contrato_oltp.py::test_backfill_cada_cita_tiene_version_y_change_seq_unico` | E2-1 | ✅ |  |
| `integracion/test_contrato_oltp.py::test_borrado_de_especialidad_mueve_cambio_en` | SCD2 | ✅ |  |
| `integracion/test_contrato_oltp.py::test_cambio_tras_corte_supera_el_corte` | E2-2, CA4 | ✅ |  |
| `integracion/test_contrato_oltp.py::test_cliente_no_puede_falsificar_version` | E2-1 | ✅ |  |
| `integracion/test_contrato_oltp.py::test_corte_agota_lock_timeout_sin_efectos` | E2-2, CA4 | ✅ | Si un escritor tarda más de 5 s, el corte falla limpio (se reintenta después) y no deja bloqueos. |
| `integracion/test_contrato_oltp.py::test_corte_espera_escritor_en_curso` | E2-2, CA4 | ✅ | Un escritor con la transacción abierta hace esperar al corte; al confirmar, su cambio queda dentro del corte. |
| `integracion/test_contrato_oltp.py::test_corte_exige_read_committed` | E2-2 | ✅ |  |
| `integracion/test_contrato_oltp.py::test_cuenta_extraccion_lee_el_contrato` | E2-10 | ✅ |  |
| `integracion/test_contrato_oltp.py::test_cuenta_extraccion_no_lee_tablas[admin.professionals]` | E2-10 | ✅ |  |
| `integracion/test_contrato_oltp.py::test_cuenta_extraccion_no_lee_tablas[admin.users]` | E2-10 | ✅ |  |
| `integracion/test_contrato_oltp.py::test_cuenta_extraccion_no_lee_tablas[agenda.appointments]` | E2-10 | ✅ |  |
| `integracion/test_contrato_oltp.py::test_cuenta_extraccion_no_lee_tablas[clinical.clinical_notes]` | E2-10 | ✅ |  |
| `integracion/test_contrato_oltp.py::test_cuenta_extraccion_no_lee_tablas[clinical.patient_contacts]` | E2-10 | ✅ |  |
| `integracion/test_contrato_oltp.py::test_cuenta_extraccion_no_lee_tablas[clinical.patients]` | E2-10 | ✅ |  |
| `integracion/test_contrato_oltp.py::test_migracion_idempotente` | E2-11 | ✅ | Aplicar 06 otra vez (como hace db-migrate en cada arranque) no falla ni altera versiones ni números. |
| `integracion/test_contrato_oltp.py::test_reprogramacion_genera_dos_cambios` | E2-1, E2-8 | ✅ |  |
| `integracion/test_contrato_oltp.py::test_servicios_no_pueden_ejecutar_corte` | E2-10 | ✅ |  |
| `integracion/test_contrato_oltp.py::test_version_incrementa_y_change_seq_crece` | E2-1 | ✅ |  |
| `integracion/test_contrato_oltp.py::test_vistas_exponen_exactamente_el_contrato` | E2-1, E2-10 | ✅ |  |
| `integracion/test_control.py::test_bloqueo_se_libera_si_el_proceso_muere` | E2-6, CA4 | ✅ | Si la corrida que tiene el bloqueo muere (su sesión se corta), la siguiente puede tomarlo: no queda huérfano. |
| `integracion/test_control.py::test_checkpoint_inicial_es_cero` | E2-2 | ✅ |  |
| `integracion/test_control.py::test_checkpoint_no_avanza_si_lote_no_listo` | E2-2, E2-3 | ✅ | Un lote escrito pero no validado (sigue EXTRAYENDO) no mueve el punto de control. |
| `integracion/test_control.py::test_exclusion_etl_impide_solape` | E2-6 | ✅ |  |
| `integracion/test_control.py::test_falla_entre_lote_y_checkpoint_no_deja_estado_a_medias` | E2-2, E2-3, CA4 | ✅ | Si el proceso cae justo después de marcar el lote y antes de mover el checkpoint, no queda ninguno de los dos. |
| `integracion/test_control.py::test_lote_descartado_no_queda_pendiente` | E2-3 | ✅ |  |
| `integracion/test_control.py::test_lote_inyectado_no_mueve_checkpoint` | E2-3 | ✅ |  |
| `integracion/test_control.py::test_lote_sin_cerrar_no_puede_marcarse_listo` | E2-3 | ✅ |  |
| `integracion/test_control.py::test_lotes_siguientes_parten_del_checkpoint` | E2-2 | ✅ |  |
| `integracion/test_control.py::test_marcar_listo_avanza_checkpoint` | E2-2, E2-3 | ✅ |  |
| `integracion/test_control.py::test_metrica_exitosa_con_conteos_inconsistentes_se_rechaza` | E2-6 | ✅ |  |
| `integracion/test_control.py::test_migraciones_idempotentes` | E2-11 | ✅ |  |
| `integracion/test_control.py::test_registrar_metrica` | E2-6 | ✅ |  |
| `integracion/test_control.py::test_segunda_carga_inicial_se_rechaza` | E2-4 | ✅ |  |
| `integracion/test_control.py::test_ventana_no_contigua_se_rechaza` | E2-2 | ✅ | Dos lotes creados sobre el mismo checkpoint: el segundo ya no empieza donde quedó el primero. |
| `unit/test_utilidades.py::test_fallas_requieren_permiso_explicito` | CA4 | ✅ | MEDICITAS_FALLA sola no hace nada: también hace falta MEDICITAS_PERMITIR_FALLAS=1. |
| `unit/test_utilidades.py::test_invariante_de_conteos` | E2-5, E2-6 | ✅ |  |
| `unit/test_utilidades.py::test_sesion_spark_en_utc` | E2-5 | ✅ | La zona horaria de las sesiones sale de olap/conf/spark/spark-defaults.conf: UTC, nunca la del contenedor. |
<!-- matriz:fin -->
