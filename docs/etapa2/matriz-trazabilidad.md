# Matriz requisito–prueba–evidencia (Etapa 2)

Se genera sola con `scripts/etapa2/pruebas.sh`: cada prueba pytest declara los requisitos que cubre con
`@pytest.mark.req("E2-x", "CAx")`, y [`olap/tests/herramientas/matriz.py`](../../olap/tests/herramientas/matriz.py)
cruza esos códigos con el resultado de la corrida. **No se edita a mano.** La regresión de la Etapa 1 (CA8) se
ejecuta aparte con `scripts/etapa2/regresion-etapa1.sh` y su salida queda en `evidencias/`.

<!-- matriz:inicio -->
| Requisito | Qué exige | Pruebas | Resultado | Evidencia |
|---|---|---|---|---|
| E2-1 | Datos de origen: esquema de extracción, versión monotónica por cita, sin borrado físico | 8 en `integracion/test_contrato_oltp.py`, `integracion/test_extraccion.py`, `integracion/test_recorrido_api.py` | 8/8 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-2 | Selección incremental y punto de control sin huecos ni empates | 15 en `integracion/test_contrato_oltp.py`, `integracion/test_control.py`, `integracion/test_extraccion.py`, `integracion/test_recorrido_api.py` | 15/15 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-3 | Lotes crudos recuperables con manifiesto | 15 en `integracion/test_control.py`, `integracion/test_extraccion.py`, `unit/test_manifiesto.py` | 15/15 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-4 | Carga inicial e incremental con corte definido | 5 en `integracion/test_control.py`, `integracion/test_dag.py`, `integracion/test_extraccion.py`, `integracion/test_transformacion.py`, `unit/test_fusion.py` | 5/5 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-5 | Transformaciones PySpark: esquema explícito, validación, zonas horarias, deduplicación, cuarentena | 21 en `integracion/test_calidad.py`, `integracion/test_extraccion.py`, `integracion/test_transformacion.py`, `unit/test_fusion.py`, `unit/test_hechos.py`, `unit/test_sin_pandas.py`, `unit/test_utilidades.py`, `unit/test_validacion.py` | 21/21 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-6 | DAG de Airflow: tareas, reintentos, parámetros, sin solapes, métricas por ejecución | 15 en `integracion/test_control.py`, `integracion/test_dag.py`, `integracion/test_extraccion.py`, `integracion/test_publicacion.py`, `unit/test_dag_estructura.py`, `unit/test_fusion.py`, `unit/test_utilidades.py` | 15/15 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-7 | Warehouse: estrella en Parquet catalogada en Hive Metastore | 9 en `integracion/test_calidad.py`, `integracion/test_catalogo.py`, `unit/test_dimensiones.py`, `unit/test_validacion.py` | 9/9 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-8 | Actualizaciones idempotentes y publicación recuperable por particiones | 21 en `integracion/test_conciliacion.py`, `integracion/test_contrato_oltp.py`, `integracion/test_control.py`, `integracion/test_publicacion.py`, `integracion/test_recorrido_api.py`, `integracion/test_superset_dashboard.py`, `scripts/etapa2/reinicio-ca1.sh`, `unit/test_fusion.py`, `unit/test_hechos.py`, `unit/test_scd2.py` | 20/20 ✅ · 1 ⏭️ | [JUnit](evidencias/junit-olap.xml) · [reinicio-ca1.txt](evidencias/scripts/reinicio-ca1.txt) |
| E2-9 | Cuatro indicadores en Spark SQL y dashboard en Superset | 23 en `integracion/test_conciliacion.py`, `integracion/test_superset_dashboard.py`, `unit/test_indicadores.py` | 23/23 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-10 | Aislamiento por clínica y privacidad | 15 en `integracion/test_contrato_oltp.py`, `integracion/test_extraccion.py`, `integracion/test_privacidad.py`, `integracion/test_superset_aislamiento.py`, `scripts/etapa2/test_red_superset.sh` | 15/15 ✅ | [JUnit](evidencias/junit-olap.xml) · [red-superset.txt](evidencias/scripts/red-superset.txt) |
| E2-11 | Ejecución local reproducible con un solo comando | 6 en `integracion/test_contrato_oltp.py`, `integracion/test_control.py`, `unit/test_matriz.py` | 6/6 ✅ | [JUnit](evidencias/junit-olap.xml) |
| E2-12 | Optimización medida | 4 en `integracion/test_control.py`, `scripts/etapa2/rendimiento.sh`, `unit/test_generador.py` | 4/4 ✅ | [JUnit](evidencias/junit-olap.xml) · [rendimiento-rapido.txt](evidencias/scripts/rendimiento-rapido.txt) |
| CA1 | Instalación limpia y persistencia tras reiniciar | 3 en `integracion/test_catalogo.py`, `integracion/test_publicacion.py`, `scripts/etapa2/reinicio-ca1.sh` | 2/2 ✅ · 1 ⏭️ | [JUnit](evidencias/junit-olap.xml) · [reinicio-ca1.txt](evidencias/scripts/reinicio-ca1.txt) |
| CA2 | Recorrido real desde la API hasta el warehouse | 6 en `integracion/test_dag.py`, `integracion/test_extraccion.py`, `integracion/test_recorrido_api.py`, `unit/test_hechos.py` | 6/6 ✅ | [JUnit](evidencias/junit-olap.xml) |
| CA3 | Repetición: duplicados y el mismo lote dos veces no cambian el resultado | 3 en `integracion/test_conciliacion.py`, `unit/test_fusion.py` | 3/3 ✅ | [JUnit](evidencias/junit-olap.xml) |
| CA4 | Recuperación ante fallas de extracción, tarea y publicación | 21 en `integracion/test_contrato_oltp.py`, `integracion/test_control.py`, `integracion/test_extraccion.py`, `integracion/test_publicacion.py`, `integracion/test_transformacion.py`, `scripts/etapa2/reinicio-ca1.sh`, `unit/test_fusion.py`, `unit/test_manifiesto.py`, `unit/test_utilidades.py` | 20/20 ✅ · 1 ⏭️ | [JUnit](evidencias/junit-olap.xml) · [reinicio-ca1.txt](evidencias/scripts/reinicio-ca1.txt) |
| CA5 | Calidad y orden: cuarentena con motivo, versión vieja no revierte | 15 en `integracion/test_calidad.py`, `unit/test_fusion.py`, `unit/test_validacion.py` | 15/15 ✅ | [JUnit](evidencias/junit-olap.xml) |
| CA6 | Conciliación de los indicadores con el conjunto de control | 15 en `integracion/test_conciliacion.py`, `integracion/test_superset_dashboard.py`, `unit/test_indicadores.py` | 15/15 ✅ | [JUnit](evidencias/junit-olap.xml) |
| CA7 | Aislamiento entre clínicas en Superset | 7 en `integracion/test_superset_aislamiento.py`, `scripts/etapa2/test_red_superset.sh` | 7/7 ✅ | [JUnit](evidencias/junit-olap.xml) · [red-superset.txt](evidencias/scripts/red-superset.txt) |
| CA8 | Regresión de la Etapa 1 y medición reproducible | 6 en `integracion/test_control.py`, `scripts/etapa2/regresion-etapa1.sh`, `scripts/etapa2/rendimiento.sh`, `unit/test_generador.py`, `unit/test_matriz.py` | 6/6 ✅ | [JUnit](evidencias/junit-olap.xml) · [regresion-etapa1.txt](evidencias/scripts/regresion-etapa1.txt) · [rendimiento-rapido.txt](evidencias/scripts/rendimiento-rapido.txt) |
| SCD2 | Dimensión profesional SCD tipo 2 (módulo de grupos de tres) | 11 en `integracion/test_conciliacion.py`, `integracion/test_contrato_oltp.py`, `integracion/test_scd2_e2e.py`, `unit/test_scd2.py` | 11/11 ✅ | [JUnit](evidencias/junit-olap.xml) |

**Requisitos sin prueba todavía:** ninguno.

### Detalle por prueba

| Prueba | Requisitos | Resultado | Qué verifica |
|---|---|---|---|
| `scripts/etapa2/regresion-etapa1.sh` | CA8 | ✅ | Suite completa de la Etapa 1 (reservas, concurrencia, autenticación y aislamiento) en un proyecto aislado |
| `scripts/etapa2/reinicio-ca1.sh` | CA1, CA4, E2-8 | ✅ | Tras reiniciar metastore, Thrift y Superset: bi sigue bloqueada, recuperar completa y Superset conserva tablero y RLS |
| `scripts/etapa2/rendimiento.sh` | E2-12, CA8 | ✅ | El experimento A/B se reproduce: mismo resultado (hash) con y sin poda |
| `scripts/etapa2/test_red_superset.sh` | E2-10, CA7 | ✅ | Superset solo resuelve spark-thrift: no alcanza db, hive-metastore ni olap-db |
| `integracion/test_calidad.py::test_cuarentena_con_motivo` | CA5 | ✅ | Cada registro rechazado del lote de anomalías está en la cuarentena con su motivo y su registro crudo, y |
| `integracion/test_calidad.py::test_dimension_tardia_se_resuelve` | E2-7 | ✅ | 900150 llegó con un profesional desconocido (miembro inferido); el lote siguiente trajo al profesional. La cita |
| `integracion/test_calidad.py::test_rastreo_recorre_la_cita` | E2-7, CA5 | ✅ | rastrear() sigue a 900101 por todas las capas: OLTP (versión 2), los lotes que la traen (también la copia |
| `integracion/test_calidad.py::test_version_atrasada_no_revierte` | CA5, E2-5 | ✅ | La versión 1 (reservada) de 900101 llegó en el lote de anomalías después de la versión 2 (atendida): se |
| `integracion/test_catalogo.py::test_catalogo_coincide_con_ddl_y_tiene_comentarios` | E2-7 | ✅ | Las columnas del metastore son las del DDL, todas con COMMENT, y la partición es la declarada. |
| `integracion/test_catalogo.py::test_tablas_consultables_en_sesion_nueva` | E2-7, CA1 | ✅ | Cada tabla de wh y wh_perf es EXTERNAL Parquet en su carpeta file: y responde a SELECT en una sesión nueva. |
| `integracion/test_conciliacion.py::test_borde_de_mes_cuenta_en_el_mes_local` | E2-9 | ✅ | 900201 se atiende a las 23:30 del 31 de enero en Bogotá (04:30Z del 1 de febrero): cuenta en enero. |
| `integracion/test_conciliacion.py::test_cuatro_indicadores_coinciden_con_control[CTRL-A-ninguno]` | E2-9, CA6 | ✅ | Los cuatro indicadores, por clínica, mes y desglose, son iguales a los calculados a mano. |
| `integracion/test_conciliacion.py::test_cuatro_indicadores_coinciden_con_control[CTRL-A-profesional]` | E2-9, CA6 | ✅ | Los cuatro indicadores, por clínica, mes y desglose, son iguales a los calculados a mano. |
| `integracion/test_conciliacion.py::test_cuatro_indicadores_coinciden_con_control[CTRL-A-servicio]` | E2-9, CA6 | ✅ | Los cuatro indicadores, por clínica, mes y desglose, son iguales a los calculados a mano. |
| `integracion/test_conciliacion.py::test_cuatro_indicadores_coinciden_con_control[CTRL-B-ninguno]` | E2-9, CA6 | ✅ | Los cuatro indicadores, por clínica, mes y desglose, son iguales a los calculados a mano. |
| `integracion/test_conciliacion.py::test_cuatro_indicadores_coinciden_con_control[CTRL-B-profesional]` | E2-9, CA6 | ✅ | Los cuatro indicadores, por clínica, mes y desglose, son iguales a los calculados a mano. |
| `integracion/test_conciliacion.py::test_cuatro_indicadores_coinciden_con_control[CTRL-B-servicio]` | E2-9, CA6 | ✅ | Los cuatro indicadores, por clínica, mes y desglose, son iguales a los calculados a mano. |
| `integracion/test_conciliacion.py::test_cuatro_indicadores_coinciden_con_control[CTRL-C-ninguno]` | E2-9, CA6 | ✅ | Los cuatro indicadores, por clínica, mes y desglose, son iguales a los calculados a mano. |
| `integracion/test_conciliacion.py::test_cuatro_indicadores_coinciden_con_control[CTRL-C-profesional]` | E2-9, CA6 | ✅ | Los cuatro indicadores, por clínica, mes y desglose, son iguales a los calculados a mano. |
| `integracion/test_conciliacion.py::test_cuatro_indicadores_coinciden_con_control[CTRL-C-servicio]` | E2-9, CA6 | ✅ | Los cuatro indicadores, por clínica, mes y desglose, son iguales a los calculados a mano. |
| `integracion/test_conciliacion.py::test_denominador_nulo_devuelve_null` | E2-9, CA6 | ✅ | Sin denominador el indicador es NULL ("sin datos"), no 0: C2 en marzo solo tiene una reprogramada, y A2 en |
| `integracion/test_conciliacion.py::test_periodo_vacio_sin_datos` | E2-9, CA6 | ✅ | CTRL-C no tiene citas en febrero de 2025: ningún indicador devuelve filas (y nunca un 0 inventado). |
| `integracion/test_conciliacion.py::test_repetir_lote_deja_hechos_e_indicadores_iguales` | CA3, E2-8 | ✅ | Reprocesar el lote de anomalías con el DAG e inyectarlo otra vez (duplicado) no cambia ni los hechos ni los |
| `integracion/test_conciliacion.py::test_scd2_control_antes_y_despues` | SCD2 | ✅ | Las citas de A1 creadas antes del cambio de especialidad (2025-02-15T12:00Z) muestran las especialidades de |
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
| `integracion/test_control.py::test_ejecucion_se_cierra_segun_el_ultimo_intento` | E2-6 | ✅ | La ejecución se cierra EXITOSA si el último intento de cada tarea salió bien (un reintento exitoso tapa la |
| `integracion/test_control.py::test_exclusion_etl_impide_solape` | E2-6 | ✅ |  |
| `integracion/test_control.py::test_falla_entre_lote_y_checkpoint_no_deja_estado_a_medias` | E2-2, E2-3, CA4 | ✅ | Si el proceso cae justo después de marcar el lote y antes de mover el checkpoint, no queda ninguno de los dos. |
| `integracion/test_control.py::test_lote_descartado_no_queda_pendiente` | E2-3 | ✅ |  |
| `integracion/test_control.py::test_lote_inyectado_no_mueve_checkpoint` | E2-3 | ✅ |  |
| `integracion/test_control.py::test_lote_sin_cerrar_no_puede_marcarse_listo` | E2-3 | ✅ |  |
| `integracion/test_control.py::test_lotes_siguientes_parten_del_checkpoint` | E2-2 | ✅ |  |
| `integracion/test_control.py::test_marcar_listo_avanza_checkpoint` | E2-2, E2-3 | ✅ |  |
| `integracion/test_control.py::test_metrica_exitosa_con_conteos_inconsistentes_se_rechaza` | E2-6 | ✅ |  |
| `integracion/test_control.py::test_migraciones_idempotentes` | E2-11 | ✅ |  |
| `integracion/test_control.py::test_olvidar_perf_no_toca_el_principal` | E2-12, CA8 | ✅ | Reiniciar perf antes de generar (rendimiento.sh) borra de ctl solo sus lotes y sus publicaciones: los lotes y la |
| `integracion/test_control.py::test_registrar_metrica` | E2-6 | ✅ |  |
| `integracion/test_control.py::test_segunda_carga_inicial_se_rechaza` | E2-4 | ✅ |  |
| `integracion/test_control.py::test_ubicacion_vigente_no_la_tapa_otro_entorno` | E2-8, CA4 | ✅ | ctl es uno solo para wh y wh_perf: una publicación de perf más reciente en la misma partición (las dimensiones |
| `integracion/test_control.py::test_ventana_no_contigua_se_rechaza` | E2-2 | ✅ | Dos lotes creados sobre el mismo checkpoint: el segundo ya no empieza donde quedó el primero. |
| `integracion/test_dag.py::test_corrida_manual_incremental_exitosa` | E2-6, CA2 | ✅ | Una corrida manual extrae la cita nueva, la publica y la deja visible en bi.v_citas. |
| `integracion/test_dag.py::test_metricas_registradas` | E2-6 | ✅ | Cada tarea deja su métrica en ctl y la ejecución queda cerrada; meta_ejecucion las publica. |
| `integracion/test_dag.py::test_no_hay_corridas_solapadas` | E2-6 | ✅ | Dos corridas disparadas juntas no corren a la vez (max_active_runs=1): la segunda espera en cola. |
| `integracion/test_dag.py::test_reprocesar_periodo_sin_editar_codigo` | E2-6, E2-4 | ✅ | Reprocesar un mes desde el crudo, solo con parámetros, deja la partición idéntica en una versión nueva. |
| `integracion/test_dag.py::test_tarea_fallida_no_aparenta_exito` | E2-6 | ✅ | Una falla en aplicar_particiones agota los reintentos y deja la corrida failed con bi bloqueada. La |
| `integracion/test_extraccion.py::test_cambio_tras_corte_llega_en_siguiente_lote` | E2-2, CA4 | ✅ | Una cita que cambia entre el corte y la lectura de Spark no entra en este lote: entra completa en el siguiente. |
| `integracion/test_extraccion.py::test_carga_inicial_lee_todo_hasta_el_corte` | E2-4, E2-2 | ✅ |  |
| `integracion/test_extraccion.py::test_crudo_tiene_exactamente_el_contrato` | E2-10, E2-1 | ✅ | Cada registro crudo trae las columnas del contrato, ni una más (ni datos personales), también las nulas. |
| `integracion/test_extraccion.py::test_extraccion_solapada_rechazada` | E2-6 | ✅ |  |
| `integracion/test_extraccion.py::test_falla_antes_de_manifiesto_no_avanza` | E2-3, CA4 | ✅ |  |
| `integracion/test_extraccion.py::test_falla_durante_escritura_ignora_temporal` | E2-3, CA4 | ✅ |  |
| `integracion/test_extraccion.py::test_incremental_trae_altas_y_cambios` | E2-2, CA2 | ✅ |  |
| `integracion/test_extraccion.py::test_lote_alterado_se_descarta_y_no_avanza` | E2-3, CA4 | ✅ |  |
| `integracion/test_extraccion.py::test_microsegundos_preservados` | E2-5, E2-1 | ✅ |  |
| `integracion/test_privacidad.py::test_esquemas_sin_columnas_pii` | E2-10 | ✅ | Ni el contrato crudo, ni las tablas wh.* ni la vista bi.v_citas contienen columnas de PII o notas clínicas. |
| `integracion/test_privacidad.py::test_sin_datos_de_pacientes_en_crudo_warehouse_ni_logs` | E2-10 | ✅ | Identificaciones, contactos y notas clínicas reales de pacientes del OLTP no aparecen en los lotes crudos, ni en |
| `integracion/test_publicacion.py::test_bloqueo_persiste_tras_reinicio` | E2-8, CA1, CA4 | ⏭️ | Fase 'cerrar': una caída deja bi bloqueada. Tras reiniciar metastore y Thrift, fase 'verificar': sigue |
| `integracion/test_publicacion.py::test_falla_en_transformacion_sin_efectos_visibles` | CA4 | ✅ | Si la transformación falla, los lectores siguen viendo lo publicado, sin bloqueo, y el lote sigue pendiente. |
| `integracion/test_publicacion.py::test_falla_tras_primera_particion_bloquea_consultas` | E2-8, CA4 | ✅ | Una caída a mitad de la publicación deja bi bloqueada; recuperar completa el cambio sin perder citas ajenas. |
| `integracion/test_publicacion.py::test_limpieza_no_borra_ubicaciones_vigentes` | E2-8 | ✅ | limpiar_versiones borra las versiones viejas que el metastore ya no usa y nunca una vigente. |
| `integracion/test_publicacion.py::test_lote_vacio_publica_solo_meta` | E2-6, E2-8 | ✅ | Una publicación sin meses afectados no mueve el hecho: solo agrega su fila en meta_carga. |
| `integracion/test_publicacion.py::test_publicacion_normal_actualiza_y_abre` | E2-8 | ✅ | Publicar mueve cada partición a su versión, verifica, registra meta_carga y deja las vistas abiertas. |
| `integracion/test_publicacion.py::test_reversion_si_staging_danado` | E2-8, CA4 | ✅ | Si tras la caída falta parte del staging, recuperar vuelve todo a la publicación anterior y abre. |
| `integracion/test_publicacion.py::test_validacion_rechaza_staging_que_pierde_citas` | E2-8 | ✅ | Si una partición nueva perdió una cita que ya estaba publicada, validar_staging la rechaza sin efectos. |
| `integracion/test_publicacion.py::test_vista_bloqueada_falla_en_toda_forma_de_consulta` | E2-8 | ✅ | Con la compuerta cerrada falla toda consulta a bi (también con el hecho vacío) y DESCRIBE no cambia. |
| `integracion/test_recorrido_api.py::test_crear_y_cancelar_desde_api_llega_al_warehouse` | CA2, E2-1, E2-2 | ✅ | Crear y cancelar una cita desde la API actualiza el OLTP y queda en el warehouse como cancelada (versión 2). |
| `integracion/test_recorrido_api.py::test_desenlace_desde_api` | CA2 | ✅ | Registrar un desenlace (atendida) desde la API se refleja en bi.v_citas tras ejecutar el DAG. |
| `integracion/test_recorrido_api.py::test_reprogramacion_desde_api_concilia_identidades` | CA2, E2-8 | ✅ | Reprogramar desde la API conserva la cita original como reprogramada y vincula la nueva con cita_origen_id. |
| `integracion/test_scd2_e2e.py::test_scd2_de_punta_a_punta` | SCD2 | ✅ | Cita A → v1; nueva especialidad; cita B → v2; cancelar A no la mueve; repetir el cambio no crea v3. |
| `integracion/test_superset_aislamiento.py::test_cache_no_cruza_clinicas` | CA7 | ✅ | Si la clínica A calienta la caché, la clínica B con el mismo form_data recibe solo datos de B. |
| `integracion/test_superset_aislamiento.py::test_clinica_ve_solo_sus_filas` | CA7, E2-10 | ✅ | Cada cuenta de clínica solo recibe filas de su propia clínica en v_citas y v_ultima_carga. |
| `integracion/test_superset_aislamiento.py::test_otro_dashboard_denegado` | CA7 | ✅ | Una cuenta de clínica no puede acceder al tablero operacion-etl (reservado al rol Admin). |
| `integracion/test_superset_aislamiento.py::test_parametros_manipulados_no_filtran_otra_clinica` | CA7 | ✅ | Manipular filtros ad hoc, extras.where, subconsultas sobre wh.fact_cita o form_data no revela otra clínica. |
| `integracion/test_superset_aislamiento.py::test_sin_sql_lab_ni_edicion_ni_muestras` | CA7, E2-10 | ✅ | Las cuentas de clínica reciben 403 en SQL Lab, edición de datasets, RLS, conexiones, muestras y v_calidad. |
| `integracion/test_superset_aislamiento.py::test_usuario_sin_rol_de_clinica_no_ve_nada` | CA7 | ✅ | Un usuario con Clinica_Lector pero sin rol de clínica recibe 0 filas por la regla RLS Base (1 = 0). |
| `integracion/test_superset_dashboard.py::test_compuerta_cerrada_superset_error_no_cacheado` | E2-8, E2-9 | ✅ | Con la compuerta bi cerrada, Superset falla en count(*), RLS y DISTINCT sin cachear el error; al abrir vuelve fresco. |
| `integracion/test_superset_dashboard.py::test_cuatro_graficos_coinciden_con_control` | CA6, E2-9 | ✅ | Cada uno de los cuatro gráficos de indicadores-citas, consultado con SU configuración guardada (eje, agrupación y |
| `integracion/test_superset_dashboard.py::test_dashboard_refleja_lote_sin_cache_obsoleta` | CA6, E2-9 | ✅ | Tras cancelar una cita en el OLTP y ejecutar el DAG, Superset refleja el cambio sin force y avanza última carga. |
| `integracion/test_superset_dashboard.py::test_desgloses_por_profesional_y_servicio_coinciden_con_control` | CA6, E2-9 | ✅ | Las tablas de desglose del tablero (por profesional y por servicio), con su configuración guardada y la cuenta de |
| `integracion/test_superset_dashboard.py::test_invalidacion_cache_con_svc_etl` | E2-8, E2-9 | ✅ | superset_cache.invalidar() autentica con svc_etl e invalida los datasets de bi en el Superset real. |
| `integracion/test_transformacion.py::test_carga_inicial_prepara_staging` | E2-4 | ✅ | La carga inicial deja en staging una fila por cita del lote, registra cada partición y cuadra los conteos. |
| `integracion/test_transformacion.py::test_falla_en_transformacion_sin_efectos` | CA4 | ✅ | Si la transformación falla a mitad de staging, no queda nada escrito, el lote sigue pendiente y se reintenta. |
| `integracion/test_transformacion.py::test_lote_inyectado_con_malformado_va_a_cuarentena` | E2-5 | ✅ | Un lote inyectado queda LISTO sin mover el checkpoint, y su línea mal formada termina en cuarentena. |
| `unit/test_dag_estructura.py::test_dag_estructura` | E2-6 | ✅ | Programación, concurrencia, reintentos, dependencias, pool, reglas de disparo y parámetros del DAG. |
| `unit/test_dimensiones.py::test_colision_de_sk_se_detecta` | E2-7 | ✅ | validar_unicidad_sk falla si una misma SK corresponde a dos claves de negocio distintas. |
| `unit/test_dimensiones.py::test_ddl_declara_las_tablas_del_modelo` | — | ✅ | El DDL del paquete declara la estrella completa, con la partición de cada tabla. |
| `unit/test_dimensiones.py::test_dim_estado_cinco_filas` | — | ✅ | dim_estado tiene los 5 estados con los mismos ids que agenda.appointment_statuses del OLTP. |
| `unit/test_dimensiones.py::test_dim_fecha_cubre_rango_de_datos` | — | ✅ | El rango sale de los datos (años completos, uno antes y uno después) y la clave es yyyymmdd. |
| `unit/test_dimensiones.py::test_inferido_se_reemplaza_sin_cambiar_sk` | E2-7 | ✅ | Un miembro inferido tiene la SK que tendrá la fila real; al llegar el dato se sobrescribe en su lugar. |
| `unit/test_dimensiones.py::test_salidas_coinciden_con_ddl` | — | ✅ | Cada DataFrame que construye este módulo tiene exactamente las columnas y tipos del DDL de su tabla. |
| `unit/test_dimensiones.py::test_scd1_conserva_filas_ausentes` | E2-7 | ✅ | Tipo 1: los atributos se sobrescriben con la fuente y una fila que ya no viene en la instantánea no se borra. |
| `unit/test_dimensiones.py::test_sk_deterministas_entre_reconstrucciones` | E2-7 | ✅ | La misma instantánea, en otro orden y con otro particionamiento, produce las mismas SK. |
| `unit/test_fusion.py::test_cambio_de_particion_considera_ambas` | E2-8 | ✅ | Si una cita cambia de mes, se reconstruyen el mes nuevo y el anterior: no queda duplicada ni perdida. |
| `unit/test_fusion.py::test_conflicto_version_determinista` | E2-5, CA5 | ✅ | Misma cita y versión con contenido distinto: gana el hash mayor en cualquier orden; el perdedor va a cuarentena. |
| `unit/test_fusion.py::test_duplicados_exactos_colapsan` | E2-5, CA3 | ✅ | La misma versión con el mismo contenido, repetida en un lote o en dos, deja una sola fila. |
| `unit/test_fusion.py::test_inicial_vs_inicial_mas_incremental` | E2-4 | ✅ | Una carga inicial hasta T2 da el mismo hecho que una inicial hasta T1 más el incremental (T1, T2]. |
| `unit/test_fusion.py::test_invariante_de_conteos_por_corrida` | E2-6 | ✅ | Cada registro leído termina en un solo destino y los conteos de la corrida suman lo leído. |
| `unit/test_fusion.py::test_reaplicar_mismo_lote_es_identico` | E2-8, CA3 | ✅ | Aplicar dos veces el mismo lote deja el hecho idéntico: la segunda vez todo es sin cambio. |
| `unit/test_fusion.py::test_reconstruccion_conserva_citas_ajenas` | E2-8, CA4 | ✅ | Reconstruir una partición conserva las citas que el lote no trae y no toca las otras particiones. |
| `unit/test_fusion.py::test_version_antigua_no_revierte` | E2-5, E2-8, CA5 | ✅ | Una versión menor que la aplicada (un lote viejo reinyectado) no cambia el hecho ni reescribe particiones. |
| `unit/test_fusion.py::test_version_igual_es_sin_cambio_no_obsoleta` | — | ✅ | La misma versión con el mismo contenido que ya está aplicada cuenta como sin cambio, no como obsoleta. |
| `unit/test_generador.py::test_generador_determinista` | E2-12, CA8 | ✅ | Misma semilla produce exactamente los mismos archivos crudos; otra semilla produce un hash distinto, sin PII. |
| `unit/test_generador.py::test_variantes_equivalentes` | E2-12, CA8 | ✅ | Variante A (sin poda) y Variante B (con poda por mes_atencion) dan el mismo hash y B poda particiones en el plan. |
| `unit/test_hechos.py::test_fecha_local_distinta_de_utc` | E2-5 | ✅ | Una cita a las 23:30 del 31 de enero en Bogotá ya es 1 de febrero en UTC, pero cuenta en enero (mes local). |
| `unit/test_hechos.py::test_hecho_coincide_con_ddl` | — | ✅ | El hecho, las dimensiones y la cuarentena salen con las columnas y tipos exactos del DDL; banderas y medida. |
| `unit/test_hechos.py::test_reprogramacion_vincula_identidades` | E2-8, CA2 | ✅ | La cita reprogramada y la nueva son dos filas: la nueva apunta a la original con cita_origen_id. |
| `unit/test_indicadores.py::test_formulas_con_denominador_nulo` | E2-9, CA6 | ✅ | Las tasas dividen por NULLIF(…, 0): sin denominador dan NULL ("sin datos"), nunca 0. La anticipación excluye |
| `unit/test_indicadores.py::test_indicador_usa_parametros_y_la_vista_bi[anticipacion]` | E2-9 | ✅ | Cada consulta lee bi.v_citas (la base del entorno), filtra clínica y periodo por mes_atencion BETWEEN (poda de |
| `unit/test_indicadores.py::test_indicador_usa_parametros_y_la_vista_bi[ausentismo]` | E2-9 | ✅ | Cada consulta lee bi.v_citas (la base del entorno), filtra clínica y periodo por mes_atencion BETWEEN (poda de |
| `unit/test_indicadores.py::test_indicador_usa_parametros_y_la_vista_bi[cancelacion]` | E2-9 | ✅ | Cada consulta lee bi.v_citas (la base del entorno), filtra clínica y periodo por mes_atencion BETWEEN (poda de |
| `unit/test_indicadores.py::test_indicador_usa_parametros_y_la_vista_bi[estados]` | E2-9 | ✅ | Cada consulta lee bi.v_citas (la base del entorno), filtra clínica y periodo por mes_atencion BETWEEN (poda de |
| `unit/test_indicadores.py::test_parametros_invalidos_se_rechazan_antes_de_consultar` | E2-9 | ✅ | Un indicador, un desglose o un mes inválidos fallan antes de abrir una sesión de Thrift. |
| `unit/test_manifiesto.py::test_detecta_archivo_alterado` | E2-3 | ✅ |  |
| `unit/test_manifiesto.py::test_detecta_archivo_faltante_y_sobrante` | E2-3 | ✅ |  |
| `unit/test_manifiesto.py::test_estado_incompleto_no_es_valido` | E2-3 | ✅ |  |
| `unit/test_manifiesto.py::test_lote_correcto_es_valido` | E2-3 | ✅ |  |
| `unit/test_manifiesto.py::test_manifiesto_atomico_no_deja_parcial` | E2-3, CA4 | ✅ | Si la escritura del manifiesto se corta, no queda un _MANIFIESTO.json a medias que parezca válido. |
| `unit/test_manifiesto.py::test_sin_manifiesto_no_es_un_lote` | E2-3, CA4 | ✅ |  |
| `unit/test_matriz.py::test_prueba_saltada_no_marca_falla` | E2-11 | ✅ | Una prueba que se salta (por ejemplo, la que corre aparte en reinicio-ca1.sh) no pone ❌ al requisito. |
| `unit/test_matriz.py::test_requisito_solo_con_saltadas_no_queda_verde` | E2-11 | ✅ | Si todas las pruebas de un requisito se saltaron, no hay evidencia: nunca ✅. |
| `unit/test_matriz.py::test_scripts_entran_con_su_evidencia` | E2-11, CA8 | ✅ | Las verificaciones en shell (regresión de la Etapa 1, reinicio, red) cuentan para su requisito y enlazan su |
| `unit/test_matriz.py::test_una_falla_marca_el_requisito` | E2-11 | ✅ | Basta una prueba fallida para que el requisito quede en ❌. |
| `unit/test_scd2.py::test_actualizar_estado_no_mueve_asociacion` | SCD2, E2-8 | ✅ | Cancelar después del cambio la cita creada antes no la mueve de versión: el instante es la creación. |
| `unit/test_scd2.py::test_cambio_ajeno_no_crea_version` | SCD2 | ✅ | Si cambia otro dato del usuario, cambio_en se mueve pero los atributos tipo 2 no: no hay versión nueva. |
| `unit/test_scd2.py::test_cambio_crea_version_sin_solape` | SCD2 | ✅ | Un cambio de especialidades cierra la versión actual y abre otra desde cambio_en, sin solape ni hueco. |
| `unit/test_scd2.py::test_hecho_anterior_y_posterior_al_cambio` | SCD2 | ✅ | La cita creada antes del cambio queda en la versión 1 y la creada después, en la versión 2. |
| `unit/test_scd2.py::test_reasociacion_tardia` | SCD2 | ✅ | Una cita publicada creada después de un cambio que se observa en un lote posterior pasa a la versión nueva. |
| `unit/test_scd2.py::test_reconstruccion_desde_todo_el_crudo_igual_a_vigente` | SCD2 | ✅ | Aplicar los lotes de uno en uno o todos en una sola corrida deja las mismas versiones, SK y vigencias. |
| `unit/test_scd2.py::test_repetir_cambio_no_crea_version` | SCD2 | ✅ | Volver a recibir los mismos atributos (el mismo lote otra vez, o uno nuevo sin cambios) no crea versiones. |
| `unit/test_scd2.py::test_vigencias_rotas_se_detectan` | SCD2 | ✅ | validar_vigencias rechaza solapes, huecos y profesionales sin exactamente una versión actual. |
| `unit/test_sin_pandas.py::test_sin_pandas` | E2-5 | ✅ | transformacion/ no importa pandas ni usa toPandas, UDF, RDD o recorridos por fila. |
| `unit/test_utilidades.py::test_fallas_requieren_permiso_explicito` | CA4 | ✅ | MEDICITAS_FALLA sola no hace nada: también hace falta MEDICITAS_PERMITIR_FALLAS=1. |
| `unit/test_utilidades.py::test_invariante_de_conteos` | E2-5, E2-6 | ✅ |  |
| `unit/test_utilidades.py::test_sesion_spark_en_utc` | E2-5 | ✅ | La zona horaria de las sesiones sale de olap/conf/spark/spark-defaults.conf: UTC, nunca la del contenedor. |
| `unit/test_validacion.py::test_rechaza_con_motivo[CAMPO_OBLIGATORIO:atencion_inicio-3]` | E2-5, CA5 | ✅ | Un registro inválido va a cuarentena con su motivo, su clase y su lote; las citas válidas del lote siguen. |
| `unit/test_validacion.py::test_rechaza_con_motivo[CAMPO_OBLIGATORIO:estado-2]` | E2-5, CA5 | ✅ | Un registro inválido va a cuarentena con su motivo, su clase y su lote; las citas válidas del lote siguen. |
| `unit/test_validacion.py::test_rechaza_con_motivo[CLINICA_INCONSISTENTE-9]` | E2-5, CA5 | ✅ | Un registro inválido va a cuarentena con su motivo, su clase y su lote; las citas válidas del lote siguen. |
| `unit/test_validacion.py::test_rechaza_con_motivo[ESTADO_INVALIDO-4]` | E2-5, CA5 | ✅ | Un registro inválido va a cuarentena con su motivo, su clase y su lote; las citas válidas del lote siguen. |
| `unit/test_validacion.py::test_rechaza_con_motivo[FECHA_INVALIDA-5]` | E2-5, CA5 | ✅ | Un registro inválido va a cuarentena con su motivo, su clase y su lote; las citas válidas del lote siguen. |
| `unit/test_validacion.py::test_rechaza_con_motivo[PERIODO_INVALIDO-6]` | E2-5, CA5 | ✅ | Un registro inválido va a cuarentena con su motivo, su clase y su lote; las citas válidas del lote siguen. |
| `unit/test_validacion.py::test_rechaza_con_motivo[REGISTRO_MALFORMADO-0]` | E2-5, CA5 | ✅ | Un registro inválido va a cuarentena con su motivo, su clase y su lote; las citas válidas del lote siguen. |
| `unit/test_validacion.py::test_rechaza_con_motivo[REGISTRO_MALFORMADO-1]` | E2-5, CA5 | ✅ | Un registro inválido va a cuarentena con su motivo, su clase y su lote; las citas válidas del lote siguen. |
| `unit/test_validacion.py::test_rechaza_con_motivo[VERSION_INVALIDA-7]` | E2-5, CA5 | ✅ | Un registro inválido va a cuarentena con su motivo, su clase y su lote; las citas válidas del lote siguen. |
| `unit/test_validacion.py::test_rechaza_con_motivo[VERSION_INVALIDA-8]` | E2-5, CA5 | ✅ | Un registro inválido va a cuarentena con su motivo, su clase y su lote; las citas válidas del lote siguen. |
| `unit/test_validacion.py::test_referencia_desconocida_crea_inferido_sin_perder_cita` | E2-5, E2-7 | ✅ | Un profesional y un servicio desconocidos crean miembros inferidos con su SK definitiva; la cita no se pierde. |
<!-- matriz:fin -->
