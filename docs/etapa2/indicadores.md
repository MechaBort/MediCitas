# Indicadores (Etapa 10)

> **Estado:** los cuatro indicadores del enunciado (E2-9) están en Spark SQL sobre `bi.v_citas` y coinciden con los
> esperados calculados a mano del [conjunto de control](datos-control.md).
>
> **Dónde está:**
> - Las consultas, en `olap/medicitas_olap/sql/indicadores/`; quien las ejecuta, en
>   `olap/medicitas_olap/indicadores.py`.
> - El rastreo de una cita, en `olap/medicitas_olap/rastreo.py`.
> - Las pruebas, en `olap/tests/integracion/test_conciliacion.py` y `test_calidad.py`.

## 1. Cómo se calculan

Cada indicador es una consulta de Spark SQL sobre la vista `bi.v_citas`, que corre en el Thrift Server: el mismo
motor y la misma vista que usa Superset. Así, el número de la prueba es el que muestra el tablero.

**Parámetros nombrados:**

| Parámetro | Valores | Para qué |
|---|---|---|
| `:clinica_codigo` | `CTRL-A`, `CR-SJ-001`, … | Una clínica a la vez: los indicadores nunca mezclan clínicas |
| `:desde`, `:hasta` | `YYYY-MM`, inclusivos | El periodo, como `mes_atencion BETWEEN :desde AND :hasta`. `mes_atencion` es la partición del hecho, así que Spark solo lee esos meses (Etapa 12) |
| `:desglose` | `ninguno`, `profesional`, `servicio` | El grupo de cada fila: `total`, el `profesional_id` o el `servicio_id`, con su nombre actual |

`indicadores.calcular(nombre, clinica_codigo, desde, hasta, desglose)` pasa los parámetros a PyHive, que escapa cada
valor: nunca se pega texto del usuario dentro del SQL. El desglose no puede ser un parámetro de columna, así que las
consultas eligen la columna con `CASE :desglose`.

```bash
docker compose exec airflow-scheduler python -c "from medicitas_olap import indicadores
print(indicadores.calcular('ausentismo', 'CTRL-A', '2025-01', '2025-03', 'profesional'))"
```

## 2. Los cuatro indicadores

**El periodo es siempre el mes local de la atención programada** (`mes_atencion`). Por ejemplo, una cita a las
23:30 del 31 de enero en Bogotá cuenta en enero, aunque en UTC ya sea 1 de febrero.

| | Indicador | Fórmula | Qué representa |
|---|---|---|---|
| a | Citas por estado | `count(*)` por `estado` | Cuántas citas de cada estado se programaron para atenderse en el mes. `reprogramada` es un estado propio: la cita original queda así y la nueva cuenta con su propio estado |
| b | Ausentismo | `SUM(es_ausente) / NULLIF(SUM(es_atendida) + SUM(es_ausente), 0)` | De las citas con desenlace, qué parte no se presentó. Las reservadas todavía no tienen desenlace y las canceladas nunca lo tendrán |
| c | Cancelación | `SUM(es_cancelada) / NULLIF(SUM(es_reservada + es_atendida + es_ausente + es_cancelada), 0)` | De las citas que siguen siendo del mes, qué parte se canceló. La reprogramada no cuenta: no se canceló, se movió, y la cita nueva ya está en su mes |
| d | Anticipación promedio | `AVG(CASE WHEN es_reprogramada = 0 THEN anticipacion_horas END)` | Cuántas horas antes de la atención se reservó, en promedio. La cita nueva de una reprogramación usa su propia creación, no la de la original |

`anticipacion_horas` es `(atencion_inicio − creada_en)` en horas, calculado en UTC en la transformación.

## 3. Los nulos: "sin datos" no es 0

- **Grupo sin citas:** no aparece. Un mes sin citas no devuelve filas (CTRL-C en febrero), y no un 0 inventado.
- **Denominador 0:** `NULLIF(…, 0)` convierte la división en `NULL`. Un 0 % de ausentismo diría que todos vinieron;
  `NULL` dice que todavía no hay desenlaces. Pasa, por ejemplo, con un grupo que solo tiene canceladas (b) o solo
  reprogramadas (b, c y d).
- **Superset** muestra `NULL` como celda vacía o "sin datos", nunca como 0 (Etapa 11).

## 4. Límites

| Límite | Consecuencia |
|---|---|
| No es tiempo real | Los datos tienen el atraso de la última corrida del DAG (cada 2 horas). `bi.v_ultima_carga` dice hasta qué corte llegan |
| El periodo es la fecha de atención programada | Una cancelación de enero para una cita de marzo cuenta en marzo. No hay indicadores por fecha de creación ni por fecha de cancelación |
| No hay ocupación de agenda | El warehouse no tiene los horarios de los profesionales, solo las citas: no se puede calcular qué parte de la agenda se usó |
| Los desgloses usan el nombre actual | Si un profesional cambia de especialidad, sus citas no se parten en dos grupos. Las especialidades de cuando se creó cada cita están en `especialidades_al_crear` |
| Las tasas son de un mes y un grupo | Promediar tasas de varios meses no da la tasa del trimestre: hay que pedir el periodo completo (`desde` y `hasta`) |

## 5. Rastreo de una cita (defensa)

```bash
scripts/etapa2/rastrear.sh CTRL-A 900101   # o: python -m medicitas_olap rastrear --clinica CTRL-A --cita 900101
```

Muestra en orden:

1. la fila del OLTP (versión y `change_seq`);
2. cada copia de la cita en los lotes crudos, con su versión;
3. la cuarentena;
4. la fila de `wh.fact_cita`, con su partición y la carpeta de versión vigente;
5. la versión SCD2 del profesional a la que apunta;
6. la fila de `bi.v_citas`.

Con 900101 se ve la copia atrasada del lote de anomalías (versión 1), que no reemplazó a la versión 2.

## 6. En Superset: el tablero `indicadores-citas`

El tablero **Indicadores de citas (MediCitas)** (`olap/superset/assets/dashboards/indicadores-citas.yaml`) muestra las
mismas fórmulas, guardadas como métricas del dataset `v_citas`, sobre `bi.v_citas`:

| Fila | Gráficos | Qué responde |
|---|---|---|
| 1 | Última actualización (corte) | Hasta qué momento llegan los datos (`bi.v_ultima_carga`): no es tiempo real |
| 2 y 3 | Citas por estado; tasa de ausentismo; tasa de cancelación; anticipación promedio | Los cuatro indicadores por mes local de atención |
| 4 | **Indicadores por profesional** (tabla) | Los cuatro indicadores por mes y profesional: una columna por estado, las dos tasas y la anticipación |
| 5 | **Indicadores por servicio** (tabla) | Lo mismo por mes y servicio |

- **El desglose es una agrupación, no un filtro.** Los filtros nativos (clínica, periodo, profesional y servicio)
  recortan las filas; las tablas de las filas 4 y 5 agrupan por `profesional_id` o `servicio_id`, como el parámetro
  `desglose` de la sección 1. El profesional se muestra con su nombre actual (SCD2: el desglose no se parte cuando
  cambia el perfil).
- **El filtro de clínica es solo comodidad.** Lo que aísla es la regla RLS de cada rol ([`seguridad.md`](seguridad.md)).
- **Se concilia gráfico por gráfico.** `test_superset_dashboard.py` lee la configuración guardada de cada gráfico
  (agrupación y métricas), la consulta con la cuenta de cada clínica y compara con `esperados.yaml`, también los
  desgloses: si alguien cambia un gráfico en la UI y lo exporta, la prueba lo nota.
