# Estado de la Etapa 2 y traspaso de trabajo

Este documento es el punto de partida para quien retome el trabajo, sea una persona o su asistente de IA. Dice qué está
hecho de verdad, en qué se apartó lo construido del plan, qué quedó pendiente y cómo trabaja el equipo. Se actualiza al
cerrar cada etapa (regla 7 del protocolo de `PLAN-ETAPA2.md`).

**Última actualización:** 2026-12-06, con la revisión independiente de los esperados del conjunto de control (R5, rama
`etapa2/docs-revision-r5`).

## Si eres un asistente de IA, empieza aquí

Lee en este orden antes de proponer o escribir nada:

1. `CLAUDE.md`, en la raíz: el protocolo, el mapa del repo, los comandos y las convenciones de documentación.
   Claude Code lo carga solo.
2. Este archivo completo.
3. `PLAN-ETAPA2.md`: el protocolo de ejecución (al inicio), las decisiones de arquitectura, las restricciones globales
   y, después, la etapa que toca. Las etapas terminadas tienen un bloque *Resultado* con lo que cambió respecto al texto
   original.
4. `docs/etapa2/guia-estudio-etapas-0-4.md`: la explicación en lenguaje sencillo de lo construido.
5. `docs/etapa2/modelo-dimensional.md`: la estrella del warehouse.
6. `docs/etapa2/transformacion.md`: cómo se valida, se fusiona y se carga cada lote; `docs/etapa2/scd2.md`: las
   versiones de `dim_profesional` (Etapa 7); y `docs/etapa2/publicacion-recuperacion.md`: la compuerta, la
   publicación por particiones y la recuperación (Etapa 8); `docs/etapa2/dag.md`: el DAG de Airflow (Etapa 9); y
   `docs/etapa2/indicadores.md` y `docs/etapa2/datos-control.md`: los indicadores y el conjunto de control (Etapa 10).
7. `docs/etapa2/cambios-oltp.md` y `docs/etapa2/extraccion.md`: el contrato del OLTP y la extracción.
8. El código de `olap/medicitas_olap/` y sus pruebas en `olap/tests/`. Los docstrings explican el porqué de cada
   decisión.

Si este archivo, el plan y el código no coinciden sobre algo ya construido, manda el código y después este archivo. El
enunciado oficial es `PY-Etapa2-OLAP-1.pdf`, en la raíz del repo (ignorado por git; pedirlo al equipo si falta).

`CLAUDE.md` y `.claude/` se versionan. En `.claude/skills/` están las guías por tarea (levantar, probar, diagnosticar,
agregar un indicador…); el índice es [`.claude/README.md`](../../.claude/README.md). `.gitignore` excluye `AGENTS.md`: si
tu herramienta lo usa, créalo localmente con una línea: *"Lee primero `CLAUDE.md` y `docs/etapa2/ESTADO.md`"*.

## Estado por etapa

| Etapa | Qué es | Responsable | Estado | PR |
|---|---|---|---|---|
| 0 | Andamiaje, tag `etapa1` | Sebastián | Hecha | #1 |
| 1 | Infraestructura (Spark, Hive, Thrift, Airflow, Superset) | Sebastián | Hecha | #3 |
| 2 | Contrato de extracción en el OLTP | Sebastián | Hecha | #4 |
| 3 | Base de control `ctl` y utilidades | Sebastián | Hecha | #5 |
| 4 | Extracción por lotes recuperable | Sebastián | Hecha | #6 |
| 5 | Catálogo y modelo dimensional | Emmanuel | Hecha | #9 |
| 6 | Transformación y carga inicial al warehouse | Emmanuel | Hecha | #10 |
| 7 | SCD tipo 2 en `dim_profesional` | Sebastián (continuó la de Emmanuel) | Hecha | #11 |
| 8 | Publicación recuperable con compuerta | Sebastián | Hecha | #12 |
| 9 | DAG de Airflow | Sebastián (era de Emmanuel) | Hecha | #13 |
| 10 | Indicadores y conjunto de control | Sebastián (era de Emmanuel) | Hecha | #14 |
| 11 | Superset | Fabricio | Hecha | #16 |
| 12 | Rendimiento | Emmanuel (continuada por Fabricio) | Hecha | #16 |
| 13 | Suite de aceptación | Fabricio | Hecha | #16 |
| 14 | Documentación, video y entrega | Todos (cierre documental por Fabricio) | Hecha, salvo el video y el tag | #16 |
| — | Correcciones de la revisión de la entrega | Sebastián | Integradas en `main` (rama `etapa2/14-correcciones`) | |

**Verificación de las correcciones de la revisión (2026-12-06, rama `etapa2/14-correcciones`):**

Al revisar el PR #16 contra el plan se encontraron fallas y huecos. Cada corrección de código empezó con una prueba en
rojo:

- **`wh_perf` tapaba la ubicación vigente de `wh`.** `ctl.ubicaciones_vigentes` elegía con `DISTINCT ON (particion)` la
  publicación más reciente de cada partición, y `_vigentes_entorno` filtraba por entorno *después*. Las particiones con
  el mismo nombre en los dos entornos (`dim_clinica`, por ejemplo) quedaban con la ubicación de `wh_perf`, y `wh`
  perdía la suya. Prueba nueva `test_ubicacion_vigente_no_la_tapa_otro_entorno`: en rojo (`None`) y en verde con el
  filtro dentro del SQL (`starts_with(ubicacion_nueva, prefijo)`, antes del `DISTINCT ON`).
- **Profesional y servicio eran solo filtros del tablero, no desgloses.** Se agregaron las tablas *Indicadores por
  profesional* e *Indicadores por servicio* y la prueba `test_desgloses_por_profesional_y_servicio_coinciden_con_control`.
  La conciliación de los gráficos ya no arma su propia consulta: usa la configuración guardada de cada gráfico.
- **`test_privacidad.py` no podía fallar en una parte:** un `except Exception: pass` se tragaba el `AssertionError`.
  Además, buscaba bytes en Parquet comprimido (nunca habría encontrado nada). Ahora lee los valores de texto con
  pyarrow, busca identificaciones, contactos y notas clínicas reales, y exige que existan Parquet y logs.
- **La matriz contaba las pruebas saltadas como aprobadas y no incluía los scripts.** `matriz.py` muestra ⏭️ y acepta
  `--scripts`; `probar.sh` registra cada verificación en shell (requisitos, resultado y registro en
  `evidencias/scripts/`) y sigue aunque un paso falle. 4 pruebas unitarias nuevas en `test_matriz.py`.
- **`rendimiento.sh --rapido` pisaba las evidencias del informe.** Ahora escribe en `evidencias/tmp/`, y `ORDEN=BA`
  invierte el orden de las variantes para controlar el efecto de la caché.
- **El comando único del evaluador no arrancaba en Linux ni macOS:** `probar.sh`, `recursos.sh`, `rendimiento.sh`,
  `test_red_superset.sh` y `diagramas/exportar.sh` estaban en git sin permiso de ejecución (modo 100644, porque se
  crearon en Windows), y `scripts/etapa2/probar.sh` daba `Permission denied`. Ahora son 100755.
- **`control.sh` fallaba si la corrida programada del DAG** (cada 2 horas) tenía el candado al inyectar un lote: pasó
  en esta revisión. Ahora espera a que termine y reintenta, solo ante `EjecucionSolapada`.
- **Documentación:** diagrama de arquitectura (seguía con las Etapas 5–11
  como pendientes), declaración de IA (decía que la IA nunca hizo commits, y en las Etapas 7–10 los hizo a pedido de
  Sebastián), `LINK_VIDEO.md`, el índice, los bloques del plan y la sección del tablero en `indicadores.md`.
- **Corrida completa desde cero** (`COMPOSE_PROJECT_NAME=mc-final scripts/etapa2/probar.sh --limpio`, en la máquina de
  Sebastián, distinta de la de Fabricio, que escribió el script): en verde de punta a punta, en 67 min.
  `control.sh` dejó 26/26 citas de control; pytest: **161 pasaron, 1 saltada y 0 fallaron** (62 unitarias y 100 de
  integración; la saltada es `test_bloqueo_persiste_tras_reinicio`, que corre `reinicio-ca1.sh` por fases);
  `test_red_superset.sh`, `reinicio-ca1.sh` (3 fases), la regresión de la Etapa 1 (**167/167**) y
  `rendimiento.sh --rapido` (mismo hash en A y B), todos en verde. La matriz regenerada muestra los 20 requisitos en
  verde, con ⏭️ en E2-8, CA1 y CA4 por la prueba que corre aparte, y enlaza los registros de `evidencias/scripts/`.
  `ctl-ejecuciones.txt` y `ctl-metricas.txt` quedaron en UTF-8. Después se corrigió el reinicio de perf, con una prueba
  nueva, y se repitieron `control.sh` y `pruebas.sh`: **162 pasaron, 1 saltada y 0 fallaron**. El JUnit y la matriz son de
  esa repetición; `probar.sh` completo no se volvió a correr. Detalle en [`pruebas.md`](pruebas.md).
- **`rendimiento.sh` medía sobre datos mezclados si antes había corrido el modo rápido:** el entorno perf no se
  limpiaba, y los profesionales de la corrida rápida (3 clínicas × 4) quedaban en `dim_profesional` con otra clínica.
  En la corrida completa siguiente, 58 061 citas fueron a cuarentena por `CLINICA_INCONSISTENTE` y PERF-01 mostraba un
  tercio de sus citas. Como A y B leen los mismos datos, el hash coincidía igual. Ahora el script reinicia perf antes de
  generar, sin tocar el principal (prueba nueva en `test_control.py`).
- **Experimento de rendimiento en una segunda máquina,** en los dos órdenes: con perf reiniciado, los datos y el resultado
  coinciden exactamente con los de Fabricio (432 500 citas, 0 en cuarentena, hash `e8e9a5b17d62…`, 36 archivos contra
  3 y 91.7 % menos bytes). En tiempo, B ganó 1.18× en el orden AB y 1.71× en el BA (1.42× con las 10 corridas de cada
  una); las distribuciones se solapan y la dispersión es del mismo orden que la diferencia. Sección 6 de
  [`rendimiento.md`](rendimiento.md); evidencias en `evidencias/rendimiento/maquina2-AB/` y `maquina2-BA/`.

**Pendientes del equipo antes de entregar en TecDigital:**
1. Grabar el video (10 minutos como máximo) y poner el enlace en `LINK_VIDEO.md`.
2. Practicar la defensa (plan, Etapa 14, paso 6).
3. Crear el tag `etapa2` y subir el paquete (`git archive`, sin `node_modules`, `.venv`, `.env` ni volúmenes).

**Verificación al cerrar la Etapa 14:**
- **Documentación §7.2 completa:** actualizados `README.md` (sección Etapa 2 con recursos, URLs, cuentas y comandos), `Uso_de_IA.md` (sección Etapa 2) y `docs/etapa2/README.md`.
- Los pasos 1 (integrar las ramas, PR #16) y 2 (corrida completa) se hicieron en la revisión; los demás siguen
  arriba, en *Pendientes del equipo*. El guion del video está en [`guion-video.md`](guion-video.md).

**Verificación al cerrar la Etapa 13:**
- **CA2 real (API HTTP + Keycloak → DAG → Warehouse):** `tests/integracion/test_recorrido_api.py` 3/3 en verde (`test_crear_y_cancelar_desde_api_llega_al_warehouse`, `test_desenlace_desde_api`, `test_reprogramacion_desde_api_concilia_identidades`).
- **Privacidad (E2-10):** `tests/integracion/test_privacidad.py` 2/2 en verde (sin columnas prohibidas ni identificaciones de pacientes en crudo, warehouse ni logs de Airflow) y `scripts/etapa2/test_red_superset.sh` en verde (`superset` no resuelve `db`, `hive-metastore` ni `olap-db`; sí resuelve `spark-thrift`).
- **Reinicio (CA1/CA4):** `scripts/etapa2/reinicio-ca1.sh` en verde tras reiniciar `hive-metastore`, `spark-thrift` y `superset` (el bloqueo sobrevive, `recuperar` completa la publicación y Superset conserva su configuración y RLS).
- **Regresión aislada de la Etapa 1 (CA8):** `scripts/etapa2/regresion-etapa1.sh` en proyecto aislado `mc-ca8`: **167/167 pasan, 0 fallan, 0 saltadas** (`docs/etapa2/evidencias/regresion-etapa1.txt`).
- **Evidencias y comando único:** creados `scripts/etapa2/probar.sh`, `scripts/etapa2/recursos.sh`, `docs/etapa2/pruebas.md` y exportadas `evidencias/{recursos.txt,regresion-etapa1.txt,ctl-ejecuciones.txt,ctl-metricas.txt}`.
- **Corrida completa:** se hizo en la revisión de la entrega (arriba).

**Verificación al cerrar la Etapa 12:**
- **Pruebas unitarias (`test_generador.py`):** 2/2 pasan en 11.44 s (`test_generador_determinista` y `test_variantes_equivalentes`).
- **Carga y experimento reproducible (`scripts/etapa2/rendimiento.sh`):** 432 500 citas únicas en 36 particiones mensuales de `wh_perf.fact_cita` (35 MiB Parquet). Variante A (sin poda): 36 archivos / 35.7 MB, media `1.2955 s` (±`0.2065 s`). Variante B (con poda por `mes_atencion`): 3 archivos / 2.95 MB (**91.7 % menos bytes**), media `0.8036 s` (±`0.1322 s`), **speedup 1.61×** (**37.97 % menos tiempo**), con `hash_A == hash_B` (`resultados_equivalentes: true`).
- **Corrección en `publicacion.py`:** `_vigentes_entorno()` filtra `control.ubicaciones_vigentes()` por `entorno.dir_base` para aislar `wh_perf` de `wh` en `validar_staging` y `ubicacion_vigente`. *No bastaba:* filtraba después del `DISTINCT ON`; se corrigió en la revisión de la entrega (arriba).
- **Evidencias guardadas:** `docs/etapa2/evidencias/rendimiento/{entorno.txt,volumen.txt,mediciones.csv,plan_A.txt,plan_B.txt,resultado_A.json,resultado_B.json,resumen.json}`.
- **No hizo falta** la regresión de la Etapa 1, porque no se tocó el OLTP.

**Verificación al cerrar la Etapa 11:**
- **Arranque automatizado:** `docker compose up --build -d` levanta toda la pila; `superset-init` importa `olap/superset/assets/` (conexión Spark SQL, 3 datasets `bi`, 7 gráficos y 2 tableros) y ejecuta `bootstrap_seguridad.py` (6 clínicas con RLS Regular, RLS Base `1 = 0`, RBAC y `svc_etl`) de forma idempotente.
- **Conjunto de control:** `scripts/etapa2/control.sh` en verde (26 citas de control en `bi.v_citas`, invalidando la caché de Superset en cada publicación del DAG).
- **Pruebas pytest de la Etapa 11:** 10/10 pasan en 3 min 21 s (`test_superset_aislamiento.py` 6/6 y `test_superset_dashboard.py` 4/4, incluyendo conciliación contra `esperados.yaml` con cuentas restringidas, invalidación con `svc_etl`, compuerta cerrada sin cachear errores y actualización sin `force` tras cancelar una cita y correr el DAG).
- **No hizo falta** la regresión de la Etapa 1, porque no se tocó el OLTP.
- **Nota sobre `junit-olap.xml` y `matriz-trazabilidad.md`:** la última corrida de `pruebas.sh` ejecutó solo los 2 módulos nuevos de Superset (10 pruebas); conviene correr `scripts/etapa2/pruebas.sh` completo antes de cerrar la entrega (Etapa 13) para regenerar la matriz completa con las 148 pruebas.

**Verificación al cerrar la Etapa 10:**
- **Conjunto de control:** `COMPOSE_PROJECT_NAME=mc-ind scripts/etapa2/control.sh`, en verde: las cuatro fases con el
  DAG real y 26 citas de control en `bi.v_citas` (25 del OLTP y la de la dimensión tardía).
- **Pruebas pytest:** las 24 nuevas pasan en 4 min 15 s; la regresión completa da 138 pasan y 1 se salta (la de
  reinicio), en 44 min 21 s, con la pila `mc-ind` completa.
- **Esperados:** la tabla de citas de `datos-control.md` coincide con el OLTP cargado (25 citas, 0 diferencias) y con
  `esperados.yaml` (39 grupos, 0 diferencias), con un cruce hecho aparte, sin el código del pipeline. La revisión
  de un segundo integrante (R5) la hizo Emmanuel el 2026-12-06.
- **Rastreo:** `scripts/etapa2/rastrear.sh CTRL-A 900101` en `evidencias/rastreo-900101.txt`.
- **Regenerados:** `matriz-trazabilidad.md`, `evidencias/junit-olap.xml` y `diccionario-warehouse.md` (solo cambian
  las carpetas de versión vigentes: no hay tablas nuevas).
- **No hizo falta** la regresión de la Etapa 1: `fase1.sql` y `fase2.sql` agregan datos, pero no cambian el esquema
  del OLTP.

**Verificación al cerrar la Etapa 9:**
- **Pruebas pytest:** 114 pasan y 1 se salta, en 37 min 45 s, con la pila aislada `mc-dag` completa (Airflow incluido,
  con `MEDICITAS_PERMITIR_FALLAS=1`). Son las 107 anteriores y 7 nuevas: `test_dag_estructura.py`,
  `test_ejecucion_se_cierra_segun_el_ultimo_intento` y las 5 de `test_dag.py`. La que se salta es la de reinicio.
- **Corrida programada:** al despausar el DAG, Airflow creó `scheduled__2026-12-05T20:00:00+00:00`, que terminó
  `success` en ~2 min (`evidencias/dag-programado.txt`).
- **Falla simulada:** `aplicar_particiones` falló en sus 3 intentos (1, 2 y 3 en `ctl.metrica_tarea`), la corrida quedó
  `failed`, `ctl.ejecucion` en FALLIDA y `bi` bloqueada; la corrida siguiente recuperó la publicación.
- **Regenerados:** `matriz-trazabilidad.md`, `evidencias/junit-olap.xml` y `diccionario-warehouse.md`. Diagrama nuevo:
  `diagramas/etapa2-dag.drawio`.
- **No hizo falta** la regresión de la Etapa 1, porque no se tocó el OLTP.

**Verificación al cerrar la Etapa 8:**
- **Pruebas pytest:** 107 pasan y 1 se salta, en 21 min 18 s, con la pila aislada `mc-pub` (base, metastore y Thrift;
  todo `tests/`, incluido `test_catalogo.py`). Son las 99 anteriores y 9 nuevas en `test_publicacion.py`. La que se
  salta es `test_bloqueo_persiste_tras_reinicio`, que corre aparte.
- **Reinicio (CA1/CA4):** `COMPOSE_PROJECT_NAME=mc-pub scripts/etapa2/reinicio-ca1.sh`, en verde. Tras reiniciar
  `hive-metastore` y `spark-thrift`, `bi` sigue bloqueada (también después de `catalogo.crear()`) y `recuperar` da
  COMPLETADA sin perder citas.
- **Regenerados:** `matriz-trazabilidad.md`, `evidencias/junit-olap.xml` y `diccionario-warehouse.md`
  (`meta_carga` particionada y `meta_ejecucion` nueva). Diagrama nuevo: `diagramas/etapa2-publicacion.drawio`.
- **No se corrió** la carga inicial real con el protocolo nuevo sobre la pila principal: la hará el DAG (Etapa 9).
  Una pila con el catálogo de la Etapa 7 necesita `scripts/etapa2/limpiar.sh` antes (cambió `meta_carga`).
- **No hizo falta** la regresión de la Etapa 1, porque no se tocó el OLTP.

**Verificación al cerrar la Etapa 7:**
- **Pruebas pytest:** 97/97 en 23 min 45 s, en el proyecto aislado `mc-scd2` (`tests/unit` y `tests/integracion`,
  sin `test_catalogo.py`, que necesita Thrift y no se tocó). Son las 88 anteriores sin el catálogo más 9 nuevas: 8
  unitarias en `test_scd2.py` y 1 E2E en `test_scd2_e2e.py`, contra el OLTP real.
- **E2E:** cita A, nueva especialidad en el OLTP, cita B: A queda en la versión 1900, B en la versión nueva;
  cancelar A no la mueve y repetir el cambio no crea una tercera versión.
- **No hizo falta** la regresión de la Etapa 1, porque no se tocó el OLTP.
- La matriz y `evidencias/junit-olap.xml` se regeneraron al cerrar la Etapa 8.

**Verificación al cerrar la Etapa 6:**
- **Pruebas pytest:** 90/90 (`scripts/etapa2/pruebas.sh`, 6 min 39 s): las 63 anteriores y 27 nuevas, 24 unitarias y
  3 de integración.
- **Carga inicial real** (`scripts/etapa2/carga-inicial.sh`, después de `docker compose up --build -d`):
  - el lote 1 tiene la ventana `(0, 4078]` y 4060 citas;
  - la publicación 1 cubre 13 meses locales, de `2026-10` a `2028-11`, sin cuarentena ni inferidos.
- **Comprobación por Thrift, en una sesión nueva:**
  - `count(*)` de `wh.fact_cita` = 4060, igual que el lote;
  - todas las dimensiones tienen filas y ningún hecho queda sin la suya;
  - 29 citas tienen fecha local distinta de la fecha UTC;
  - las ubicaciones son `…/vNNNNNN`.
- **No hizo falta** la regresión de la Etapa 1, porque no se tocó el OLTP.

**Verificación al cerrar la Etapa 5:**
- **Pruebas pytest:** 63/63 (`scripts/etapa2/pruebas.sh`): las 53 anteriores y 10 nuevas, 8 unitarias y 2 de
  integración.
- **Arranque:** con `docker compose up --build -d` desde cero, `olap-init` crea las 8 tablas en `wh` y en `wh_perf`.
- **Catálogo:** `DESCRIBE TABLE EXTENDED wh.fact_cita`, en una sesión nueva de Thrift, muestra `Type EXTERNAL`,
  `Provider parquet`, la partición `mes_atencion` y la ubicación `file:/data/medicitas/warehouse/wh.db/fact_cita`.
- **No hizo falta** la regresión de la Etapa 1, porque no se tocó el OLTP.

**Verificación al cerrar la Etapa 4:**
- **Pruebas pytest:** 53/53 (`scripts/etapa2/pruebas.sh`).
- **Regresión de la Etapa 1:** 167/167 en el proyecto aislado (`scripts/etapa2/regresion-etapa1.sh`).
- **Prueba de humo:** completa (`scripts/etapa2/humo.sh`).
- **Carga inicial real:** lote 1, ventana `(0, 4046]`, 4030 citas.

La matriz requisito–prueba está en `docs/etapa2/matriz-trazabilidad.md`.

## Cómo levantar y comprobar que todo está bien

```bash
cp .env.example .env                       # si no existe
docker compose up --build -d               # OLTP + capa analítica; ~2 min con las imágenes ya descargadas
docker compose ps                          # todo "healthy"; db-migrate, volume-init, olap-init, airflow-init y superset-init en "Exited (0)"
scripts/etapa2/humo.sh                     # Parquet → metastore → sesión nueva de Thrift → reinicio
scripts/etapa2/pruebas.sh                  # pytest completo; actualiza la matriz y evidencias/junit-olap.xml
scripts/etapa2/carga-inicial.sh            # carga inicial real (falla si ya se hizo: usar "incremental")
```

- **Interfaces:** Airflow en http://localhost:8081 y Superset en http://localhost:8088. En ambos el usuario es `admin`
  con contraseña `admin_dev` (valores de `.env.example`).
- **Recursos:** la pila completa usa ~3 GiB de RAM en reposo y ~5–6 GiB durante un job.
- **Empezar de cero:** `scripts/etapa2/limpiar.sh`, que borra todos los volúmenes.

## Qué existe hoy (interfaces reales)

Todo el código Python está en el paquete `olap/medicitas_olap/`. Se instala en la imagen de Airflow, así que los jobs
corren con `docker compose exec airflow-scheduler python -m medicitas_olap <comando>`, y en la imagen de pruebas.

| Módulo | Para qué sirve | Interfaz pública |
|---|---|---|
| `config` | Rutas y bases | `ENTORNOS["principal" \| "perf"]` → `Entorno(nombre, base_hive, raiz, base_bi="bi")` (perf usa `bi_perf`) con `.raw`, `.staging` y `.dir_base`; `.ruta_staging(pub, tabla, particion="")` → `staging/p000017/tabla[/particion]` y `.ruta_publicada(pub, tabla, particion="")` → `<dir_base>/tabla[/particion]/v000017`; `nombre_publicacion(17) -> "p000017"` y `nombre_version(17) -> "v000017"`; `BASE_BI` (= `"bi"`); `uri(ruta)` antepone `file:` |
| `sesion` | Sesión Spark de los jobs | `crear_sesion(app) -> SparkSession`: modo local, Hive habilitado y configuración de `olap/conf/spark/` (UTC, sin caché de relaciones) |
| `thrift` | SQL contra el Spark Thrift Server (PyHive) | `ejecutar(sql, base="default") -> None` para DDL y ALTER; `consultar(sql, base="default") -> list[tuple]`. Cada llamada abre una sesión **nueva** |
| `catalogo` | Catálogo Hive y lectura del DDL (`sql/ddl/*.sql`, dentro del paquete) | `crear(entorno=None)` (nombre o `Entorno`) crea en cada entorno sus dos bases, las 9 tablas y las vistas `bi`, idempotente: primero la carpeta, después el DDL por Thrift; las vistas con `IF NOT EXISTS`, para no abrir una compuerta cerrada al arrancar. `tablas()`, `columnas(tabla) -> [(nombre, TIPO)]` y `particion(tabla)` leen el DDL, sin servicios. `describir(tabla, base) -> Descripcion(columnas, particion, detalle)` lee el metastore. `diccionario(entorno) -> str`. Vistas `bi` (Etapa 8): `vistas()`, `consulta_bi(vista, entorno)` (el SELECT de `sql/bi/<vista>.sql`), `columnas_bi(vista, entorno) -> [(nombre, tipo)]` (por `DESCRIBE QUERY`: la única fuente de sus columnas), `vista_normal(vista, entorno)` y `vista_bloqueada(vista, entorno, mensaje)` (mismo `DESCRIBE`, toda consulta falla) |
| `transformacion.claves` | Claves sustitutas deterministas | `sk(*cols) -> Column` = `xxhash64(concat_ws('\|', …))`, con un marcador para los nulos; `validar_unicidad_sk(df, sk, clave)` lanza `ColisionSK`; `validar_unicidad([(nombre, df, sk, clave), …])` hace lo mismo con varias tablas en una sola consulta |
| `transformacion.dimensiones` | Dimensiones (Spark) | `DIMENSIONES["clinica" \| "servicio" \| "profesional"]` → `Dimension(tabla, clave, sk, pendientes, scd2)`; `alinear(df, tabla)` (columnas y tipos del DDL); `construir_scd1(instantanea, previa, clave_natural, sk, expresion=None)` (SCD tipo 1 de clínica y servicio; `expresion` es una SK que no sale solo de la clave, y desde la Etapa 7 nadie la pasa); `miembros_inferidos(claves_faltantes, dim)`; `rango_fechas(df, columnas)`; `dim_fecha(spark, desde, hasta)`; `clave_fecha(fecha) -> yyyymmdd`; `dim_estado(spark)`; `ESTADOS` |
| `transformacion.validacion` | Validación y cuarentena | `validar_citas(crudas, dims) -> (validas, rechazadas)`: tipa con `try_cast` y pone el primer motivo que falla (tabla en [`transformacion.md`](transformacion.md#3-validación-y-cuarentena)); `validar_dimension(crudas, entidad, tabla, clave, marcas_de_tiempo=()) -> (validas, rechazadas)` (`marcas_de_tiempo`: campos que la tabla no guarda pero hacen falta, obligatorios y TIMESTAMP; profesionales pasa `cambio_en`); `a_cuarentena(...)` deja cualquier rechazo con las columnas de `wh.cuarentena`; clases `INVALIDO` y `CONFLICTO` |
| `transformacion.hechos` | Normalización al hecho | `normalizar(validas, dim_clinica) -> DataFrame` con las columnas de `fact_cita` (fechas locales por clínica, SK de las dimensiones, banderas de estado, `hash_contenido`); `profesional_sk` sale vacía; `asignar_profesional_sk(hechos, dim_profesional)` la llena con la versión vigente al crear la cita (`vigente_desde ≤ creada_en_utc < vigente_hasta`); `hash_contenido()` |
| `transformacion.scd2` | SCD tipo 2 de `dim_profesional` (Etapa 7) | `instantaneas(validas)` (una fila por profesional y lote, con `atributos_hash`); `fusionar(previa, instantaneas) -> ResultadoSCD2(dim, nuevas_versiones[profesional_id, vigente_desde])`; `validar_vigencias(dim)` y `validar_asociacion(hechos)` lanzan `VigenciaInvalida` (desde la Etapa 8 las usa `publicacion.validar_staging`). Detalle en [`scd2.md`](scd2.md) |
| `transformacion.fusion` | Orden total por `(version, hash_contenido)` | `deduplicar(entrantes) -> Deduplicacion(unicas, duplicados, obsoletos, conflictos)`; `resolver(unicas, existentes) -> Resolucion(ganadoras, sin_cambio, obsoletas, conflictos, desplazadas, particiones)`; `reconstruir_particiones(existentes, ganadoras, particiones)`; `reemplazar_particiones(fact, nuevas, particiones)`; `particiones_reasociadas(existentes, nuevas_versiones) -> [mes]` (meses publicados con citas que una versión nueva del profesional obliga a reasociar) |
| `transformacion.ejecutar` | La corrida completa | `aplicar(spark, citas_crudas, dims_crudas, previo: Estado) -> Resultado(fact, particiones, dimensiones, cuarentena, conteos)`, sin E/S (las particiones son las de las citas ganadoras más las reasociadas por el SCD2); `transformar(spark, control, run_id, entorno, lotes=None) -> publicacion_id \| None`: lee los lotes pendientes y el estado publicado, escribe `staging/pNNNNNN/` y deja la publicación en PREPARANDO (desde la Etapa 8 no valida SK ni SCD2: lo hace `validar_staging` sobre lo escrito). `Estado.vacio(spark)` y `Estado.leer(spark, base)`; `publicado(previo, resultado)` (estado después de publicar, para las pruebas) |
| `inyeccion` | Lotes armados a mano | `inyectar_lote(dir_jsonl, control, run_id, raiz_raw, modo="inyeccion") -> lote_id`: copia `<entidad>.jsonl` sin interpretarlo, escribe el manifiesto y deja el lote LISTO sin mover el punto de control. `citas.jsonl` es obligatorio |
| `publicacion` | Publicación con compuerta (Etapa 8) | `validar_staging(spark, control, entorno, pub)` (Spark; PREPARADA, o FALLIDA y lanza `ValidacionFallida`); `publicar(control, entorno, pub=None) -> pub` = `cerrar_compuerta` + `aplicar_particiones` + `verificar_y_abrir`; `limpiar_versiones(entorno, conservar=3) -> [Path]`; además `descartar`, `bloquear_vistas`, `abrir_vistas`, `drenar`, `apuntar`, `recontar` y `registrar_meta`. Puntos de falla `publicacion.tras_primera_particion` y `publicacion.antes_abrir`. Detalle en [`publicacion-recuperacion.md`](publicacion-recuperacion.md) |
| `recuperacion` | Recuperación (Etapa 8) | `recuperar(control, entorno) -> "NADA" \| "COMPLETADA" \| "REVERTIDA" \| "DESCARTADA"`; `staging_integro(control, entorno, pub)`; `revertir(control, entorno, pub)` |
| `superset_cache` | Caché de Superset (Etapa 8) | `invalidar() -> int`: login de `svc_etl`, CSRF y `POST /api/v1/cachekey/invalidate` con los datasets de `bi`. Sin `SUPERSET_URL` no hace nada |
| `ctl` | Base de control (`olap-db`, base `medicitas_ctl`, esquema `ctl`) | `migrar(dsn, esquema)`; clase `Control(dsn, esquema)`, detallada debajo |
| `bloqueo` | Una sola corrida a la vez | `with exclusion_etl(control):` lanza `EjecucionSolapada` si otra corrida tiene el bloqueo |
| `fallas` | Fallas inyectadas para las pruebas | `punto_de_falla(nombre)`: falla solo con `MEDICITAS_PERMITIR_FALLAS=1` y `MEDICITAS_FALLA=nombre` |
| `metricas` | Conteos por tarea | `Conteos(leidos, aplicados, sin_cambio, duplicados, obsoletos, conflictos, cuarentena, inferidos).verificar()` comprueba que la suma de destinos sea igual a `leidos` |
| `esquemas` | Contrato del crudo | `ENTIDADES` (entidad → vista y columnas); `CRUDO[entidad]` es el esquema de lectura (todo STRING más `_registro_corrupto`); `FORMATO_TIMESTAMP` |
| `manifiesto` | Manifiesto de cada lote | `escribir_atomico`, `leer`, `validar(dir) -> ResultadoValidacion(errores, filas, valido)`, `archivos_de_datos`, `describir_archivo` |
| `extraccion` | Extracción por lotes | `extraer(spark, control, run_id, modo, raiz_raw, oltp_dsn, al_cortar=None) -> lote_id`; `validar_lote_crudo(control, run_id, lote_id)`; `nombre_lote(id) -> "lote000042"` |
| `humo` | Prueba de humo | Lo usa `scripts/etapa2/humo.sh` |

Métodos de `Control`:
- **Punto de control:** `checkpoint()`.
- **Ciclo de vida del lote:** `crear_lote(modo, run_id) -> (lote_id, desde)`,
  `cerrar_lote(lote_id, hasta, corte_en, filas, ruta)`, `marcar_lote_listo_y_avanzar(lote_id)` y
  `descartar_lote(lote_id, motivo)`.
- **Consultas sobre lotes:** `lotes_pendientes(modos=None) -> [lote_id]` (LISTO, sin aplicar, en orden; `modos` filtra
  por modo, y `transformar` separa así los lotes `perf` de los demás), `lotes_en_extraccion()`,
  `ultimo_lote_escrito()` y `lote(lote_id) -> dict`.
- **Publicación (Etapa 6):** `crear_publicacion(run_id, lotes) -> id` (PREPARANDO; lanza `PublicacionEnCurso` si ya
  hay otra abierta), `publicacion(id)`, `publicacion_en_curso()`, `estado_publicacion(id, estado)`,
  `registrar_particion(pub, tabla, particion, anterior, nueva, filas)` (PENDIENTE), `marcar_particion(pub, tabla,
  particion, estado)`, `particiones(pub)` y `marcar_lotes_aplicados(pub)`. Etapa 8: `ubicaciones_vigentes(tabla) ->
  {particion: ubicacion}` (la de la última publicación COMPLETADA), `anotar_anterior(pub, tabla, particion,
  anterior)`, `lotes_de(pub)` y `metricas(run_id)`.
- **Métricas:** `registrar_metrica(run_id, tarea, conteos, inicio, fin, estado, intento=None, detalle=None)`. Sin
  `intento` toma `AIRFLOW_CTX_TRY_NUMBER` (o 1 fuera de Airflow), así que un reintento no pisa al anterior (Etapa 9).
- **Ejecuciones (Etapa 9):** `iniciar_ejecucion(run_id, modo)`, `cerrar_ejecucion(run_id, estado=None) -> estado`
  (FALLIDA si el último intento de alguna tarea falló; una ejecución FALLIDA no vuelve a EXITOSA), `ejecucion(run_id)`
  y `lotes_aplicados(modos)`.

Las tablas de control son `checkpoint`, `lote`, `publicacion`, `publicacion_particion`, `ejecucion`, `metrica_tarea` y
`migracion` (`olap/medicitas_olap/migraciones/V001__ctl.sql`).

Comandos del CLI (`python -m medicitas_olap ...`): `inicializar` (lo usa `olap-init`), `ctl --migrar`,
`catalogo --crear`, `diccionario [--entorno]`, `extraer --modo inicial|incremental [--run-id]`,
`validar-crudo [--lote N] [--run-id]`, `transformar [--entorno] [--lotes 1,2] [--meses 2025-01,…] [--run-id]`,
`validar-staging [--entorno] [--run-id]`, `publicar [--entorno] [--publicacion N]`, `recuperar [--entorno]`,
`limpiar-versiones [--entorno] [--conservar 3]`, `inyectar DIRECTORIO [--modo inyeccion|perf] [--entorno] [--run-id]`,
`rastrear --clinica CODIGO --cita ID [--entorno]` y `reiniciar --confirmar [--entorno perf]` (Etapa 10; `--entorno perf` en la revisión de la entrega) y `humo ...`.

Indicadores (Etapa 10): `indicadores.calcular(nombre, clinica_codigo, desde, hasta, desglose="ninguno",
entorno="principal") -> list[dict]`, con `nombre` en `indicadores.NOMBRES` (`estados`, `ausentismo`, `cancelacion`,
`anticipacion`) y `desglose` en `indicadores.DESGLOSES` (`ninguno`, `profesional`, `servicio`). Cada fila trae
`mes_atencion`, `grupo`, `grupo_nombre` y `valor` (en `estados`, `estado` y `citas` en lugar de `valor`).
`rastreo.rastrear(clinica_codigo, cita_id, entorno="principal", control=None, oltp_dsn=None) -> dict`, con las claves
`oltp`, `lotes`, `cuarentena`, `hecho`, `particion`, `profesional` y `bi`. El conjunto de control está en
`olap/datos/control/` (ids 9001–9003, 90001–90006, 9xxxxx) y su carga en `scripts/etapa2/control.sh`.

El warehouse (Etapa 5) es la estrella de [`modelo-dimensional.md`](modelo-dimensional.md):
- **las tablas:** `fact_cita`, que está particionada por `mes_atencion`; `dim_clinica`, `dim_servicio`,
  `dim_profesional`, `dim_fecha` y `dim_estado`; `cuarentena`, particionada por `lote`; y `meta_carga` y
  `meta_ejecucion`, particionadas por `publicacion_id` (Etapa 8);
- **las vistas `bi`** (Etapa 8, `olap/medicitas_olap/sql/bi/`): `v_citas`, `v_ultima_carga` y `v_calidad`;
- **su estado:** desde la Etapa 6 están cargadas con el lote inicial; `meta_carga` se llena desde la Etapa 8. Cada
  partición y cada dimensión vive en una carpeta de versión, `…/wh.db/fact_cita/mes_atencion=2025-03/v000001`, y el
  metastore apunta a ella.

El diccionario está en [`diccionario-warehouse.md`](diccionario-warehouse.md). Se genera desde el catálogo con
`docker compose exec -T airflow-scheduler python -m medicitas_olap diccionario > docs/etapa2/diccionario-warehouse.md`.

Cómo es un lote crudo real, por ejemplo `/data/medicitas/raw/lote000001/`:
- Una carpeta por entidad (`citas`, `clinicas`, `profesionales`, `servicios`) con archivos `part-*.json.gz`
  (JSON Lines). Las marcas de tiempo están en UTC con microsegundos y los nulos se escriben explícitos.
- Un `_MANIFIESTO.json` con la ventana, el esquema, las filas y el SHA-256 de cada archivo.
- Las citas traen el último estado confirmado (`reservada`, `atendida`, `ausente`, `cancelada` o `reprogramada`),
  `version` y `change_seq`. Las dimensiones son una instantánea completa.

## Desviaciones respecto al plan

| Lo que decía el plan | Lo que se hizo | Por qué |
|---|---|---|
| Conexiones `AIRFLOW_CONN_*` y conexión `spark_local` (Etapa 1) | No existen. Los jobs leen `MEDICITAS_OLTP_DSN`, `OLAP_CTL_DSN` y `THRIFT_HOST` del entorno del contenedor | Más simple, y el CLI ya crea su sesión Spark. La Etapa 9 lanza los jobs con `BashOperator` (`append_env=True`) y `python -m medicitas_olap ...` |
| `volume-init` con alpine | Usa la imagen de Airflow como root | Evita descargar otra imagen |
| `olap-tests` y el marcador `req` en la Etapa 3 | Se crearon en la Etapa 2 | Las pruebas del contrato los necesitaban |
| Migraciones en `olap/ctl/migraciones/` | `olap/medicitas_olap/migraciones/` | Viajan dentro del paquete instalado |
| `olap-init` ejecuta `catalogo --crear` | Ejecuta `inicializar` (migra `ctl` y luego crea el catálogo) | Un solo comando de arranque |
| `thrift.ejecutar(sql) -> list[tuple]` | `ejecutar()` sin resultado y `consultar()` con filas | PyHive falla si se le piden filas a un DDL de Spark |
| Base `medicitas_ctl_test` para las pruebas | Fixture `control`: un esquema temporal por prueba, que se borra al terminar | No requiere permiso para crear bases |
| `extraer(run_id, modo)` | `extraer(spark, control, run_id, modo, raiz_raw, oltp_dsn, al_cortar=None)` | Inyectar dependencias permite probarlo con una base y una carpeta temporales |
| DDL en `olap/sql/ddl/{00_bases,10_dimensiones,20_hechos,30_meta}.sql` | `olap/medicitas_olap/sql/ddl/{10_dimensiones,20_hechos,30_meta}.sql`; las bases siguen en `catalogo.BASES` | La imagen solo instala el paquete (misma razón que las migraciones de `ctl`) |
| `catalogo.columnas_bi(vista)` en la Etapa 5 | Llegó en la Etapa 8 y no lee un DDL: le pregunta a Spark (`DESCRIBE QUERY`) qué produce el SELECT de `sql/bi/<vista>.sql` | Las vistas `bi` se crean en la Etapa 8; así sus columnas nunca se desalinean de la consulta |
| `fact_cita` con `fecha_atencion` y `fecha_creacion` | Además `fecha_atencion_sk` y `fecha_creacion_sk` (yyyymmdd) | Los dos roles de `dim_fecha` se unen por clave |
| `dim_fecha` y `dim_estado` "con datos" | Se **construyen** con `dimensiones.dim_fecha` y `dim_estado`, pero se escriben en la Etapa 6, junto con las demás dimensiones | Esta etapa no escribe datos: la escritura pasa por staging y publicación |
| Reproceso por `meses` en la Etapa 6 | Pasa a la Etapa 9, junto con el parámetro del DAG | Decisión del responsable: la Etapa 6 ya era grande, y el reproceso solo tiene sentido con el DAG |
| `ejecutar.transformar(run_id, lotes)` | `aplicar(spark, citas, dims, previo) -> Resultado` sin E/S, y `transformar(spark, control, run_id, entorno, lotes=None)` alrededor | `aplicar` se prueba unitario; las dependencias se inyectan, como en `extraer` |
| `fusion.deduplicar -> (unicas, conflictos)` | Devuelve 4 conjuntos: únicas, duplicados, obsoletos y conflictos. `resolver` agrega las filas *desplazadas* | Los conteos necesitan cada destino por separado |
| `fusion.reconstruir_particion` (una) | `reconstruir_particiones` (todas las afectadas juntas) | Una sola escritura con `partitionBy` |
| Punto de falla `transformacion.tras_primera_particion` | `transformacion.staging_parcial`, después de escribir el hecho y antes de las dimensiones | El hecho se escribe con una sola escritura, no partición por partición |
| `publicacion_particion.ubicacion_anterior` al preparar | Se registra vacía; `ubicacion_nueva` ya es la ruta final `…/vNNNNNN` | La anota la Etapa 8, que es la que mueve con bitácora |
| Diagrama del flujo de transformación | No se hizo | Decisión del responsable: no hacía falta para esta etapa |
| Etapa 7 a cargo de Emmanuel | La hizo Sebastián, sobre el código de Emmanuel (Emmanuel va como coautor del commit) | Decisión del equipo para avanzar |
| Validaciones SCD2 en `publicacion.validar_staging` | En la Etapa 7 las llamaba `ejecutar.aplicar`; desde la Etapa 8 las llama `validar_staging`, sobre lo escrito, junto con la unicidad de las SK | Valida los archivos que se van a publicar, no el cálculo en memoria; y la transformación quedó más liviana |
| `bi.v_citas` con `profesional_nombre` (actual) y `especialidades_al_crear` (histórica) en la Etapa 7 | Se hizo en la Etapa 8 | Las vistas `bi` se crean en la Etapa 8 |
| `validar_staging(pub)`, `cerrar_compuerta(pub)`, … con un solo argumento | Reciben además `control` y `entorno` (y `spark` la validación) | Inyectar dependencias, como en `extraer` y `transformar`: las pruebas usan bases Hive y esquemas de control propios |
| `transformar` deja la publicación PREPARADA | La deja en PREPARANDO; `validar_staging` la pasa a PREPARADA | El plan dice que la publicación queda PREPARADA "si todo pasa" en `validar_staging` |
| `wh.meta_carga` sin particiones | `meta_carga` y la nueva `meta_ejecucion` se particionan por `publicacion_id` y se escriben con `pyarrow` | Thrift monta el volumen de solo lectura y no puede hacer `INSERT`; así cada publicación agrega su carpeta sin reescribir las anteriores. **Una pila con el catálogo de la Etapa 7 necesita `scripts/etapa2/limpiar.sh`** (la tabla vieja no se reemplaza con `IF NOT EXISTS`) |
| `bi` como única base de vistas | Cada `Entorno` tiene su `base_bi`: `bi`, `bi_perf` y una por prueba | Publicar en `wh_perf` no debe cerrar la compuerta de `bi`, y las pruebas no tocan las vistas reales |
| `sql/bi/*.sql` en `olap/sql/bi/` | `olap/medicitas_olap/sql/bi/`, solo con el SELECT | Viajan dentro del paquete, como el DDL; la vista normal y la bloqueada salen del mismo archivo |
| `validar_staging` con reglas de conservación "con la misma versión" | Conservación = toda cita publicada en un mes que se reemplaza sigue presente **y no retrocede** de versión | Distinguir "citas del lote" exigiría leer el crudo otra vez; que la versión no baje cubre el mismo riesgo |
| Prueba de que fallan las pruebas antes de implementar (Etapa 8) | Se escribieron antes del código, pero no se corrieron en rojo | Sin `recuperacion.py` todas fallaban al importar, sin informar nada útil |
| Prueba E2E del SCD2 "ejecutando el pipeline" | Cada corrida extrae del OLTP real, valida el lote y transforma; lo publicado se encadena en memoria con `ejecutar.publicado` | La publicación con compuerta es de la Etapa 8; lo que prueba la E2E son las fechas reales del OLTP |
| `scd2.fusionar(previa, instantanea)` con la instantánea más reciente | Recibe una fila por profesional **y lote**, y abre versiones en orden de lote | Si una corrida aplica varios lotes, mirar solo el último perdería cambios intermedios, y reconstruir desde todo el crudo no daría lo mismo |
| `registrar_metrica(..., intento=1)` | Sin `intento`, toma `AIRFLOW_CTX_TRY_NUMBER` (Etapa 9) | Los jobs Spark corren por `BashOperator` y no conocen su intento: el reintento pisaba la métrica del anterior |
| El vigilante solo falla | También deja `ctl.ejecucion` en FALLIDA, y `cerrar_ejecucion` nunca la vuelve a EXITOSA | Un job que muere sin registrar métrica (memoria) dejaría la ejecución EXITOSA |
| Reproceso por `meses` | `transformar --meses` toma todos los lotes aplicados y quita esos meses del estado previo antes de fusionar | Sin quitarlos, cada fila saldría "sin cambio" y no se reconstruiría nada |
| Consultas en `olap/sql/indicadores/` (Etapa 10) | `olap/medicitas_olap/sql/indicadores/` | Se instalan con el paquete, como `sql/ddl` y `sql/bi` |
| `control.sh` reinicia la capa analítica "mediante un job" | Con el comando `reiniciar --confirmar`: borra `wh`, `bi`, crudo, staging y `ctl` dentro del candado del ETL y recrea el catálogo | Un comando del CLI ya tiene acceso al volumen y a Thrift; no hace falta otro contenedor. No toca el OLTP ni `perf` (pero `ctl` es uno solo) |
| Esperados revisados por un segundo integrante (R5) | Los revisó Emmanuel el 2026-12-06, antes de la entrega y no al cerrar la etapa; la firma está al final de `datos-control.md` | La etapa se hizo sin el resto del equipo; además se cruzó la tabla de citas con `esperados.yaml` con un script aparte |
| `ejecutar-dag.sh` solo despausa y dispara (Etapa 9) | Si el DAG estaba pausado, espera la corrida programada que crea el despausado; `--activar` solo despausa y espera (Etapa 10) | Esa corrida, incremental desde el punto de control 0, hacía la carga completa antes que la `inicial` pedida, y esta se rechazaba |
| `MEDICITAS_PERMITIR_FALLAS=1` en Airflow | Llega desde la variable del mismo nombre al levantar; por defecto 0 | La demostración de fallas no queda encendida en la pila normal |
| `DATA_CACHE_CONFIG` en Redis DB `/1` y prefijo `superset_datos_` (Etapa 1) | Comparte DB `/0` y prefijo `superset_` con `CACHE_CONFIG` (Etapa 11) | En Superset 6.1, `POST /api/v1/cachekey/invalidate` borra en `cache_manager.cache` mientras `chart/data` escribe en `cache_manager.data_cache`; si divergen, la invalidación no borra los datos cacheados |
| `clinicas.yaml` solo con las 3 clínicas del seed | Incluye también `CTRL-A`, `CTRL-B` y `CTRL-C` (`analista.ctrl_*`) | Permite verificar CA6 y CA7 sobre el conjunto de control con cuentas restringidas de clínica |
| Tablero con un filtro nativo de desglose (Etapa 11) | Filtros de clínica, periodo, profesional y servicio, y dos tablas que agrupan por profesional y por servicio | Un filtro recorta filas pero no desglosa; las tablas muestran los cuatro indicadores por cada profesional o servicio (corrección de la revisión) |
| `pruebas.md` con una ficha por prueba generada desde los docstrings (Etapa 13) | Un resumen por criterio de aceptación; la ficha de cada prueba, con su docstring y su resultado, es la matriz generada | La matriz ya sale de los docstrings y del resultado de la última corrida; repetirla a mano se desactualiza |
| `ETL_Cache` solo con `can_invalidate` | Incluye `can_read` en `SecurityRestApi` y `Dataset`, y `datasource_access` en los 3 datasets de `bi` | `GET /api/v1/dataset/` solo lista datasets visibles; RLS Base `1 = 0` y ausencia de `can_explore_json` impiden leer filas |

## Pendientes heredados (no hechos en su etapa)

| Pendiente | Dónde se resuelve |
|---|---|
| Acelerar la suite: cada `aplicar` en Spark local tarda ~8–9 s por la latencia de cada job (hasta ~90 s en una máquina lenta), y las unitarias de las Etapas 6 y 7 suman muchos minutos | Futuro (optimización; no bloquea) |
| Capturas visuales de Superset en `docs/etapa2/evidencias/superset/` (apoyo visual de la Etapa 11; el plan dice que no reemplazan las pruebas) | Opcional, antes de la entrega |

## Problemas conocidos y cómo se resolvieron

| Problema | Solución, para no repetirlo |
|---|---|
| **El volumen es de solo lectura** para el Thrift Server y el metastore. Un `CREATE TABLE … LOCATION` o un `ADD PARTITION … LOCATION` sobre una carpeta que no existe falla, porque el metastore no puede crearla. El error dice `MetaException(message:file:/data/medicitas/… is not a directory or unable to create one)` (verificado) | Crear la carpeta antes del DDL, desde el contenedor de Airflow o desde el job (UID 50000). `volume-init` crea las carpetas de las bases; las de cada tabla y partición las crea quien escribe |
| Hive Metastore 4.x no funciona con Spark 3.5 | Se usa 3.1.3. No actualizarlo |
| `ADD --chmod`/`COPY --chmod` de Docker aplica el modo también a las carpetas que crea, y quedan sin permiso de ejecución | `install -d -m 755` antes del `ADD` |
| PyHive falla al pedir filas de un DDL de Spark | `thrift.ejecutar()` para DDL y `thrift.consultar()` para consultas |
| `beeline -e` se queda esperando si la entrada estándar está abierta | `</dev/null`; ver `consulta_thrift` en `scripts/etapa2/lib.sh` |
| Spark escribe JSON sin los campos nulos y con milisegundos | `ignoreNullFields=false` y `FORMATO_TIMESTAMP` con microsegundos |
| Spark exige `cache()` antes de filtrar por la columna del registro corrupto | Hacerlo al leer el crudo en la Etapa 6 |
| La suite de la Etapa 1 crea citas a ~100 años y clínicas aleatorias | Se corre aislada (`regresion-etapa1.sh`, proyecto `mc-ca8`). Las pruebas propias crean citas entre 2 y 24 meses adelante (`crear_cita` en `conftest.py`) |
| `git push` con `!` desde Claude Code falla si la llave SSH tiene contraseña | Hacer el push en una terminal propia, o cargar la llave antes con `ssh-agent` |
| GitHub propone el repo del grupo de la Etapa 1 como destino del PR, porque el repo OLAP es un fork | Crear siempre los PR con `-R Sebas0718/MediCitas-OLAP` |
| En Git Bash (Windows), MSYS convierte los argumentos que empiezan con `/` en rutas de Windows: `docker compose exec spark-thrift /opt/spark/bin/beeline` buscaba `C:/Program Files/Git/opt/…` y `pruebas.sh` no recibía resultados | `lib.sh` y `beeline.sh` exportan `MSYS_NO_PATHCONV=1`; `pruebas.sh` le pasa a Docker la ruta de Windows de su carpeta temporal (`pwd -W`) |
| La máquina no tiene `python3` (Windows), y la matriz de trazabilidad no se generaba | `pruebas.sh` corre `matriz.py` dentro de `olap-tests` si `python3` no funciona |
| Al despausar el DAG, Airflow crea sola la corrida programada del último intervalo. Es incremental y, con el punto de control en 0, hace la carga completa: una carga `inicial` pedida después falla con "ya hubo una carga inicial" (Etapa 10) | `ejecutar-dag.sh` espera esa corrida antes de disparar, y `control.sh` activa el DAG (`ejecutar-dag.sh --activar`) antes de reiniciar. Si aun así una corrida programada cae entre el reinicio y la fase 1, basta con volver a correr `control.sh` |
| `CREATE TABLE IF NOT EXISTS` no altera una tabla que ya existe: si cambia el DDL, el metastore queda con la versión vieja | `test_catalogo_coincide_con_ddl_y_tiene_comentarios` lo detecta. Agregar columnas con `ALTER TABLE … ADD COLUMNS` o, en desarrollo, empezar de cero con `limpiar.sh` |
| Al integrar dos PR apilados con `--delete-branch`, GitHub cerró el segundo | Integrar cada etapa antes de crear la rama de la siguiente |
| Encadenar estados en memoria (inicial → incremental → reaplicar) hacía crecer el plan de Spark sin límite: cada prueba de fusión tardaba ~45 s | `ejecutar.publicado` corta el linaje con `localCheckpoint()`. Los conteos salen de una sola consulta y las colisiones de SK de otra (`claves.validar_unicidad`) |
| `F.col(...)` a nivel de módulo falla al importar (`SparkContext._active_spark_context is not None`) | Construir las columnas dentro de funciones (`fusion._version()`, `fusion._hash()`) |
| Spark local tiene ~0.5 s de latencia por job: la suite unitaria de la Etapa 6 tarda minutos | El fixture `spark` usa 1 partición de shuffle, sin AQE ni *codegen*. Optimizar más queda pendiente |
| La suite completa se volvía cada vez más lenta y, pasada la media hora, una prueba cualquiera fallaba con `SparkOutOfMemoryError` (las mismas pruebas pasaban solas). Causa: las pruebas llaman `aplicar`, que deja tablas en caché (en producción las libera `transformar`), y `publicado` congela estados con `localCheckpoint`, que Spark solo suelta cuando Java recolecta basura, cada 30 min por defecto. Además, Spark guarda el plan de las últimas 1000 consultas aunque la UI esté apagada. Todo eso se acumulaba en la sesión compartida de 1 GB, y al final el recolector de basura de Java ocupaba el 97 % de la CPU (2026-12-05) | En `olap/tests/conftest.py`: el fixture automático `_liberar_memoria_spark` hace `clearCache()`, `gc.collect()` y `System.gc()` después de cada prueba que usa Spark, y la sesión de pruebas usa 2 GB e historial corto (`spark.sql.ui.retainedExecutions=20`). La suite pasó de no terminar en una hora a 23 min 45 s. Además, no correr la suite con otros programas pesados abiertos: con la CPU ocupada cada `aplicar` pasó de ~25 s a ~90 s |

| `wh_perf` tapaba la ubicación vigente de `wh`: el filtro por entorno iba después del `DISTINCT ON (particion)` de `ctl.ubicaciones_vigentes`, y la publicación más reciente de otro entorno ganaba (revisión de la entrega) | Filtrar dentro del SQL, antes del `DISTINCT ON`. En general: un `DISTINCT ON` elige primero y un filtro posterior ya no recupera lo descartado |
| `ctl-ejecuciones.txt` y `ctl-metricas.txt` quedaron en UTF-16 con CRLF y las evidencias de rendimiento con BOM: se generaron con redirecciones de PowerShell en Windows | `probar.sh` exporta `ctl` con `psql` desde bash; al BOM de rendimiento se le quitó sin cambiar el contenido. En Windows, correr los scripts desde Git Bash |
| `rendimiento.sh --rapido` escribía en `evidencias/rendimiento/` y reemplazaba los números del informe por los de una corrida de prueba | El modo rápido escribe en `evidencias/tmp/rendimiento-rapido/` (o en `EVIDENCIAS=…`) |
| Un `except Exception: pass` alrededor de un `assert` hace que la prueba nunca falle: también atrapa el `AssertionError` | Poner en el `try` solo la llamada que puede fallar por el entorno y saltar (`pytest.skip`) con el motivo |
| La corrida programada del DAG (cron `0 */2 * * *`) tomó el candado justo cuando `control.sh` inyectaba un lote, y la inyección falló con `EjecucionSolapada` (revisión de la entrega) | El candado sigue sin esperar, por diseño. `control.sh` espera las corridas en curso y reintenta solo ante ese error |
| Un script creado en Windows llega a git sin permiso de ejecución (modo 100644) y en Linux da `Permission denied` | Revisar con `git ls-files -s scripts/` que los scripts sean 100755; en Windows, `git update-index --chmod=+x <script>` antes del commit |
| El experimento de rendimiento midió sobre un tercio de los datos: `wh_perf` conservaba los profesionales de la corrida rápida de `probar.sh` (otros parámetros, mismos ids) y la regla `CLINICA_INCONSISTENTE` mandó a cuarentena 58 061 citas. A y B daban el mismo hash, así que nada avisaba | `rendimiento.sh` reinicia el entorno perf antes de generar (`olap reiniciar --entorno perf --confirmar`); de ctl borra solo los lotes `perf` y las publicaciones de `wh_perf` (`Control.olvidar_entorno`, prueba `test_olvidar_perf_no_toca_el_principal`) |
| `rastrear.sh` con una cita de número corto (`CR-SJ-001 1`) mostraba decenas de copias de otras: buscaba el texto `"cita_id":1`, que también está en `"cita_id":10`. Con las citas de control, todas de seis dígitos, no se notaba | Comparar el número completo (`rastreo.copias_en_lotes`, pruebas en `test_rastreo.py`) |
| Las cuentas de clínica no podían aplicar el filtro *Periodo de atención*: Superset respondía "Access is Denied" al convertir "mes actual" en fechas | Permiso `can_time_range` sobre `Api` en `PERMISOS_CLINICA_LECTOR` (solo calcula fechas, no lee datos) |
| Un `.env` viejo no tiene las variables nuevas (`SUPERSET_CLINICA_PASSWORD`, `SUPERSET_SVC_ETL_PASSWORD`) y Compose no arranca | Comparar con `.env.example` después de cada `git pull` |
| `diagramas/exportar.sh` deja las PNG con dueño root (el contenedor de draw.io corre como root) | Devolverles el dueño con el mismo contenedor: `docker run --rm --entrypoint chown -v "$PWD/diagramas/png:/d" rlespinasse/drawio-desktop-headless:v1.79.0 "$(id -u):$(id -g)" /d/<archivo>.png` |

## Convenciones del equipo

- **Protocolo:** el de `PLAN-ETAPA2.md`. Una etapa por vez y solo con la orden del responsable. Al terminar, detenerse
  y entregar un cierre con cinco partes: qué se hizo (con los resultados reales de las pruebas), qué aprender para la
  defensa, las decisiones tomadas y las pendientes, qué sigue, y el mensaje de commit.
- **Commits:** los hace el responsable de la etapa desde su cuenta (autoría, R9). La IA propone el mensaje y no
  ejecuta `git commit`, `git push` ni `git tag`. Formato convencional en español: `feat(olap): …`, `docs(etapa2): …`.
  **Nunca** se pone a la IA como coautora (`Co-Authored-By`); sí a otro integrante que trabajó en la pieza.
- **Ramas y PR:** una rama por etapa, `etapa2/NN-nombre-corto`, que sale de `main` actualizado. Un PR por etapa hacia
  `main` del fork, integrado con `--merge` (no *squash*) y revisado por el integrante que indica el plan:

  ```bash
  git push -u origin etapa2/05-modelo-dimensional
  gh pr create -R Sebas0718/MediCitas-OLAP --base main --head etapa2/05-modelo-dimensional -t "Etapa 5: …" -b "…"
  gh pr merge etapa2/05-modelo-dimensional -R Sebas0718/MediCitas-OLAP --merge --delete-branch
  git switch main && git pull --ff-only
  ```

- **Pruebas:**
  - Se escriben primero y se ven fallar. Cada una lleva `@pytest.mark.req("E2-x", "CAx", "SCD2")` y un docstring de
    una línea.
  - Las unitarias van en `olap/tests/unit/` (Spark local con el fixture `spark`, sin servicios); las de integración en
    `olap/tests/integracion/`.
  - Se ejecutan con `scripts/etapa2/pruebas.sh`. Si la etapa toca el OLTP, también con `regresion-etapa1.sh`.
- **Documentación:** cada etapa escribe su documento en `docs/etapa2/` (ver el índice) y actualiza este archivo, el
  bloque *Resultado* del plan y el índice. Todo en español y en lenguaje claro. Además, desde la corrección de la
  Etapa 1 (detalle en `CLAUDE.md`):
  - **Diagramas solo en draw.io,** sin Mermaid ni ASCII. Las fuentes `.drawio` y sus PNG viven en `diagramas/`, y las
    PNG se regeneran con `diagramas/exportar.sh`.
  - **Cada diagrama se separa en lógico** (qué hay y cómo se relaciona) **y físico** (contenedores, redes, puertos y
    volúmenes, o tablas con tipos, llaves e índices).
  - **El README es un índice corto.** El detalle va en `docs/`; el diseño de la base, en `docs/diseno-base-datos.md`.
  - **Las cifras se regeneran,** no se escriben a mano (conteos de pruebas, matrices, diccionario).
- **Reglas que no se rompen** (restricciones globales del plan):
  - **Nada de PII.**
  - **Transformaciones en Spark:** nada de pandas ni de bucles Python por fila.
  - **Zona horaria:** UTC en las sesiones y fecha local por clínica con `from_utc_timestamp`.
  - **Rutas:** las mismas en todos los contenedores, con `file:` explícito. Los directorios de versión no llevan `=`.
  - **Nunca** usar `MSCK REPAIR`.
  - **Archivos protegidos:** no tocar `k8s/` ni `db/init/00-init.sh`.
  - **Versiones:** fijadas por tag exacto.

## Próximo paso: la entrega

El plan está completo en código y documentación. Falta lo que solo puede hacer el equipo (*Pendientes del equipo*, al
principio de este archivo): el video, la práctica de la defensa, el tag `etapa2` y la subida a TecDigital. Antes del tag, volver a correr `scripts/etapa2/probar.sh` si
algo cambia en el código.

## Prompt sugerido para empezar con una IA

> Estoy en el repo MediCitas-OLAP, Etapa 2 del proyecto, con las 15 etapas del plan hechas. Lee `CLAUDE.md` y
> `docs/etapa2/ESTADO.md` completo. Si hay que corregir algo, crea una rama `etapa2/docs-…` o `etapa2/NN-…` desde `main`
> actualizado, escribe primero la prueba y mírala fallar, corrige, y detente con el cierre de cinco partes y el mensaje
> de commit. No hagas commits, pushes ni tags. Escribe siempre en español.
