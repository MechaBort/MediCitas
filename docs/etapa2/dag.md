# DAG `medicitas_etl` (Etapa 9)

> **Estado:** el DAG encadena la recuperación, la extracción, la transformación, la validación y la publicación con
> compuerta de las Etapas 3 a 8. Corre cada 2 horas o a mano, una corrida a la vez, con reintentos, y deja métricas
> por tarea en `ctl` y en `wh.meta_ejecucion`.
>
> **Dónde está:**
> - El DAG, en `olap/dags/medicitas_etl.py` (la imagen de Airflow lo copia a `/opt/airflow/dags`).
> - El disparo a mano, en `scripts/etapa2/ejecutar-dag.sh`.
> - Las pruebas, en `olap/tests/unit/test_dag_estructura.py` y `olap/tests/integracion/test_dag.py`.
> - La evidencia de una corrida programada, en [`evidencias/dag-programado.txt`](evidencias/dag-programado.txt).

## 1. Para qué sirve

Hasta la Etapa 8, una carga se hacía a mano con `scripts/etapa2/carga-inicial.sh`, paso por paso. El enunciado (E2-6)
pide una orquestación que:

- corra sola cada cierto tiempo y también a pedido;
- reintente lo que falla por algo pasajero;
- nunca corra dos cargas a la vez;
- permita reprocesar un periodo sin tocar el código;
- deje registro de cantidades, tiempos y estado de cada ejecución.

El DAG no agrega lógica nueva de datos: llama a las mismas funciones que ya estaban probadas.

## 2. Las tareas

![DAG: tareas y dependencias (lógico)](../../diagramas/png/etapa2-dag-logico-tareas.png)

| # | Tarea | Tipo | Qué hace |
|---|---|---|---|
| 1 | `recuperar_publicacion` | Python | Abre `ctl.ejecucion` y completa, revierte o descarta una publicación que quedó a medias ([Etapa 8](publicacion-recuperacion.md#5-recuperación-recuperacionrecuperar)) |
| 2 | `asegurar_catalogo` | Python (Thrift) | Crea lo que falte del catálogo. Las vistas van con `IF NOT EXISTS`, así que no abre una compuerta cerrada |
| 3 | `elegir_rama` | Branch | En `reprocesar` salta la extracción |
| 4 | `extraer` | Spark | Escribe un lote crudo del OLTP |
| 5 | `validar_lote_crudo` | Python | Revisa el lote contra su manifiesto y avanza el punto de control |
| 6 | `transformar` | Spark | Deja la publicación en staging (`PREPARANDO`) |
| 7 | `validar_staging` | Spark | La deja `PREPARADA` o `FALLIDA` |
| 8 | `cerrar_compuerta` | Python (Thrift) | Bloquea las vistas `bi` (`PUBLICANDO`) |
| 9 | `aplicar_particiones` | Python (Thrift) | Mueve cada partición y cambia su `LOCATION` |
| 10 | `verificar_y_abrir` | Python (Thrift) | Recuenta, escribe `meta_carga` y `meta_ejecucion` y abre las vistas |
| 11 | `limpiar_versiones` | Python | Borra carpetas de versión viejas: deja 3 y la vigente |
| 12 | `registrar_ejecucion` | Python, `all_done` | Cierra `ctl.ejecucion` con EXITOSA o FALLIDA |
| 13 | `vigilante` | Python, `one_failed` | Si algo falló, falla él también (ver la sección 5) |

**Reglas de disparo que no son las de siempre:**

- `transformar` usa `none_failed_min_one_success`. Tiene dos padres: `elegir_rama` y `validar_lote_crudo`. En
  `reprocesar` el segundo queda saltado (*skipped*), y con la regla normal (`all_success`) `transformar` también se
  saltaría.
- `registrar_ejecucion` usa `all_done`: corre aunque algo haya fallado, para que una corrida fallida también quede
  registrada.

**Coordinación por `ctl`, no por XCom.** Ninguna tarea le pasa datos a la siguiente. Cada una pregunta a `ctl` qué hay
pendiente: el lote escrito más reciente o la publicación en curso y su estado. Por eso un reintento retoma donde
quedó. Si la publicación ya está `PUBLICANDO`, `cerrar_compuerta` vuelve a bloquear (es idempotente) y
`aplicar_particiones` sigue con las particiones que falten. Si la corrida entera muere, la siguiente empieza por
`recuperar_publicacion`.

## 3. Parámetros

Se pasan en la UI («Trigger DAG w/ config»), en `ejecutar-dag.sh` o en el `conf` de la API REST. Cada uno tiene su
esquema JSON, así que Airflow rechaza un valor inválido antes de empezar.

| Parámetro | Valores | Por defecto | Uso |
|---|---|---|---|
| `modo` | `incremental`, `inicial`, `reprocesar` | `incremental` | `inicial` exige el punto de control en 0 |
| `lotes` | lista de enteros | `[]` | Con `reprocesar`: vuelve a transformar esos lotes |
| `meses` | lista de `YYYY-MM` | `[]` | Con `reprocesar`: reconstruye esos meses desde el crudo |
| `falla_simulada` | nombre de un punto de falla | `""` | Demostración de fallas (sección 5) |

**Reprocesar un periodo** (`{"modo": "reprocesar", "meses": ["2025-01"]}`): `transformar --meses` toma todos los lotes
ya aplicados y quita esos meses del estado publicado antes de fusionar. Sin ese paso, cada fila saldría «sin cambio»
y no se reconstruiría nada. El mes se rehace solo desde el crudo, pasa por las mismas validaciones y se publica
como una versión nueva de la partición. Si el crudo y el código no cambiaron, el contenido es idéntico al vigente: lo
comprueba `test_reprocesar_periodo_sin_editar_codigo`.

## 4. Programación, concurrencia y reintentos

- **`schedule="0 */2 * * *"` y `catchup=False`:** cada 2 horas en punto (UTC). Si la pila estuvo apagada, no se
  ponen al día las corridas perdidas: la siguiente extrae todo lo nuevo desde el punto de control.
- **`is_paused_upon_creation=True`:** levantar la pila no dispara cargas. Al despausar el DAG, Airflow crea la
  corrida del último intervalo; con eso se obtuvo la evidencia de una corrida `scheduled__`.
- **`max_active_runs=1`:** una corrida a la vez; la siguiente espera en cola (`queued`). Además, `bloqueo.exclusion_etl`
  toma un candado en `ctl` para que tampoco choquen un DAG y un script manual.
- **`pool="spark"` (un solo cupo)** en los tres jobs Spark: nunca hay dos JVM de Spark a la vez en el scheduler, que
  tiene 4 GB.
- **Reintentos:** `retries=2` con `retry_delay` de 1 minuto y *backoff* exponencial (como máximo 5 minutos). El
  vigilante no reintenta.

## 5. Cuando algo falla

**El vigilante.** Una tarea con `all_done` (como `registrar_ejecucion`) termina bien aunque otra haya fallado, y
Airflow decide el estado de la corrida por sus hojas. Sin el vigilante, una corrida con una tarea en rojo podría quedar
`success`. El vigilante depende de todas las tareas, usa `one_failed` y lanza una excepción: la corrida queda `failed`.
Si nada falla, queda saltado y no cuenta. También deja `ctl.ejecucion` en FALLIDA, lo que cubre una tarea que murió
sin registrar su métrica (por ejemplo, el sistema mató el job por memoria).

*Alternativa descartada:* un `on_failure_callback` del DAG. En Airflow 3 corre en el dag-processor, sin reintentos y
sin aparecer como tarea en la UI.

**Demostración en la UI.** Se levanta la pila con `MEDICITAS_PERMITIR_FALLAS=1` y se dispara:

```bash
MEDICITAS_PERMITIR_FALLAS=1 docker compose up -d
scripts/etapa2/ejecutar-dag.sh '{"falla_simulada": "publicacion.tras_primera_particion"}'
```

Lo que se ve:

1. `aplicar_particiones` falla en sus tres intentos (cada uno aplica una partición más y vuelve a fallar).
2. `verificar_y_abrir` queda `upstream_failed`, `registrar_ejecucion` corre igual, el vigilante falla y la corrida
   queda `failed`.
3. Mientras tanto, `SELECT … FROM bi.v_citas` responde «MediCitas: publicación en curso…».
4. La corrida siguiente empieza por `recuperar_publicacion`, que da COMPLETADA, y los datos quedan visibles.

La falla solo ocurre si están las dos cosas: la variable del contenedor y el parámetro. Así, un parámetro olvidado
en producción no rompe nada.

## 6. Logs y métricas

- **Por tarea:** cada tarea Python escribe en su log una línea JSON de resumen (`tarea`, `run_id`, `intento`,
  `estado`, `duracion_s`, `resultado`) y registra `ctl.metrica_tarea`. Los jobs Spark registran la suya con los
  conteos de la Etapa 6. El número de intento sale de `AIRFLOW_CTX_TRY_NUMBER`, así que un reintento no pisa al
  anterior.
- **Por corrida:** `ctl.ejecucion` (`EN_CURSO`, `EXITOSA` o `FALLIDA`, con inicio y fin).
- **En el warehouse:** `verificar_y_abrir` copia las métricas de la corrida a `wh.meta_ejecucion`, para el tablero de
  operación (Etapa 11).

## 7. Dónde corre

![DAG: contenedores (físico)](../../diagramas/png/etapa2-dag-fisico-contenedores.png)

Una corrida se dispara por la API (1) y anota su estado en `olap-db` (2). Las tareas leen el OLTP (3), escriben los
archivos (4) y publican por Thrift (5), que consulta el metastore (6). Al publicar se invalida la caché de Superset
(7), y cada tarea informa su estado a la API (8).

Los jobs Spark se lanzan con `BashOperator` (`append_env=True`), que ejecuta
`python -m medicitas_olap <comando> --run-id {{ run_id }}`. PySpark arranca Spark en modo local dentro del
scheduler, igual que en los scripts.

*Alternativa descartada:* `SparkSubmitOperator`. Necesita una conexión `spark_local` que no existe en la imagen, y el
CLI ya crea y cierra su propia sesión. El `BashOperator` corre exactamente el mismo comando que se prueba a mano.

## 8. Límites

| Límite | Por qué se acepta |
|---|---|
| Todo corre en un solo scheduler con LocalExecutor | Es una máquina de desarrollo; con el pool de un cupo no hay contención |
| Una corrida tarda unos 2 minutos aunque no haya datos nuevos | Arrancar la JVM de Spark tres veces; aceptable con una corrida cada 2 horas |
| Reprocesar un mes lee todo el crudo aplicado | Los volúmenes del curso son chicos; el crudo es la fuente de verdad del reproceso |
| El DAG queda activo después de `ejecutar-dag.sh` | Si se volviera a pausar, la corrida programada que crea el despausado quedaría en cola para siempre |
| Al despausar, Airflow crea la corrida programada del último intervalo | Es incremental, y desde el punto de control 0 hace la carga completa: una carga `inicial` pedida después se rechaza. `ejecutar-dag.sh` espera esa corrida antes de disparar la suya, y `--activar` solo despausa y espera (Etapa 10) |

## 9. Comandos

```bash
scripts/etapa2/ejecutar-dag.sh                                     # corrida incremental
scripts/etapa2/ejecutar-dag.sh '{"modo": "inicial"}'                # carga histórica (punto de control en 0)
scripts/etapa2/ejecutar-dag.sh '{"modo": "reprocesar", "meses": ["2025-01"]}'
scripts/etapa2/ejecutar-dag.sh --activar                           # solo despausa y espera a que no haya corridas
docker compose exec airflow-scheduler airflow dags list-runs medicitas_etl
```

La UI está en <http://localhost:8081> (usuario y clave de `AIRFLOW_ADMIN_*` en `.env`).

## 10. Pruebas

| Prueba | Requisitos | Qué comprueba |
|---|---|---|
| `test_dag_estructura` | E2-6 | El DAG carga sin errores; dependencias, `max_active_runs`, pool, reglas de disparo, reintentos y esquemas de los parámetros |
| `test_corrida_manual_incremental_exitosa` | E2-6, CA2 | Una cita nueva del OLTP llega a `bi.v_citas`; el vigilante queda saltado |
| `test_metricas_registradas` | E2-6 | Métrica EXITOSA por tarea, `ctl.ejecucion` cerrada y filas en `wh.meta_ejecucion` |
| `test_reprocesar_periodo_sin_editar_codigo` | E2-6, E2-4 | Reprocesar un mes no extrae, cambia la ubicación de la partición y deja el contenido idéntico |
| `test_tarea_fallida_no_aparenta_exito` | E2-6 | La demostración de la sección 5, de punta a punta |
| `test_no_hay_corridas_solapadas` | E2-6 | Dos corridas disparadas juntas nunca corren a la vez |
| `test_ejecucion_se_cierra_segun_el_ultimo_intento` | E2-6 | `ctl.ejecucion` según el último intento; FALLIDA no se pisa |

`test_dag.py` necesita Airflow levantado. Sin Airflow, todo el módulo se salta con el motivo a la vista. La prueba de
la falla simulada necesita además que la pila se haya levantado con `MEDICITAS_PERMITIR_FALLAS=1`; si no, se salta
sola (compose le pasa ese valor a `olap-tests` como `AIRFLOW_FALLAS_PERMITIDAS`).
