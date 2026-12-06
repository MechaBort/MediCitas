# Guion del video de la Etapa 2 (10 minutos como máximo)

El enunciado (§7, entregable 4) pide un video que muestre el recorrido desde una operación del OLTP hasta su indicador
en Superset, el tablero con sus filtros, el DAG, una repetición sin duplicados y la recuperación de una carga
interrumpida. Este guion sigue el orden del plan (Etapa 14, paso 5). El enlace al video va en
[`LINK_VIDEO.md`](../../LINK_VIDEO.md).

No hace falta edición: basta grabar la pantalla en una sola toma. Cada escena dice qué se muestra, el comando exacto y
la frase que conviene decir. Los tiempos suman 9 min 30 s y dejan un margen.

## Antes de grabar (no sale en el video)

```bash
cp .env.example .env                                   # si no existe
MEDICITAS_PERMITIR_FALLAS=1 docker compose up --build -d   # la escena 5 necesita la falla simulada
scripts/etapa2/control.sh                              # ~15 min: carga el seed y las clínicas CTRL-* con el DAG real
```

Dejar abiertas cuatro ventanas:
1. una terminal en la raíz del repositorio;
2. el cliente HTTP con [`requests/medicitas.http`](../../requests/medicitas.http) (secciones 1.1 y 6);
3. Airflow en <http://localhost:8081> (`admin` / `admin_dev`);
4. Superset en <http://localhost:8088>, en una ventana privada con `analista.sanjose` (`clinica_dev`). Para la escena 6
   hace falta otra ventana privada con `analista.cartago`.

Anotar antes de empezar la cantidad de citas canceladas de San José en el tablero, para comparar en la escena 3.

## Escena 1 — Una cita nace y se cancela en la API (1 min 30 s)

- En el cliente HTTP: pedir el token de recepción (1.1), reservar una cita (6.5) y cancelarla (6.11).
- En la terminal, mostrar que el OLTP la registró con su versión y su `change_seq`:

  ```bash
  docker compose exec -T db psql -U mc_owner -d medicitas -c \
    "SELECT appointment_id, appointment_status_id, version, change_seq FROM agenda.appointments ORDER BY change_seq DESC LIMIT 3"
  ```

- **Decir:** "La API no cambió. Lo nuevo es que la base le da a cada cambio una versión y un número de secuencia en la
  misma transacción: así la extracción sabe qué cambió desde la última vez, sin depender de relojes."

## Escena 2 — El DAG extrae, transforma, valida y publica (2 min)

```bash
scripts/etapa2/ejecutar-dag.sh
```

- En Airflow, abrir la corrida: las tareas separadas (extraer, validar el crudo, transformar, validar el staging,
  publicar) y sus dependencias. Mostrar los parámetros del DAG (`modo`, `lotes`, `meses`, `falla_simulada`).
- En la terminal, las métricas de la corrida:

  ```bash
  docker compose exec -T olap-db psql -U olap_ctl -d medicitas_ctl -c \
    "SELECT tarea, intento, leidos, aplicados, sin_cambio, cuarentena, estado FROM ctl.metrica_tarea
      WHERE run_id = (SELECT run_id FROM ctl.ejecucion ORDER BY inicio DESC LIMIT 1) ORDER BY inicio"
  ```

- **Decir:** "Cada tarea registra cuántos registros leyó, cuántos aplicó y cuántos fueron a cuarentena. El punto de
  control solo avanza cuando el lote quedó escrito y validado."

## Escena 3 — El indicador cambia en Superset, con filtros (1 min 30 s)

- En la ventana de `analista.sanjose`, recargar el tablero **Indicadores de citas**: la cancelación ya se ve, sin
  forzar nada. Señalar la tabla **Última actualización (corte)**.
- Usar los filtros: periodo de atención, profesional y servicio. Bajar a las tablas **Indicadores por profesional** e
  **Indicadores por servicio**.
- **Decir:** "Al publicar, el DAG invalida la caché de Superset. Por eso el cambio aparece sin esperar a que la caché
  expire, y la tabla de corte dice hasta qué momento llegan los datos: no es tiempo real."

## Escena 4 — Repetir un lote no duplica nada (1 min 30 s)

```bash
# Huella del contenido: el hash de cada fila, ordenados, y el hash de todos juntos (como test_conciliacion.py).
Q="SELECT count(*) AS citas, sha2(concat_ws(',', sort_array(collect_list(sha2(to_json(struct(*)), 256)))), 256) AS huella
     FROM bi.v_citas WHERE clinica_codigo LIKE 'CTRL-%'"
scripts/etapa2/beeline.sh --silent=true --outputformat=tsv2 -e "$Q"
scripts/etapa2/ejecutar-dag.sh '{"modo": "reprocesar", "lotes": [3]}'   # el lote de anomalías otra vez
docker compose exec -T airflow-scheduler python -m medicitas_olap inyectar /tmp/medicitas-control/lote-anomalias   # copiado por control.sh
scripts/etapa2/ejecutar-dag.sh                                         # y además inyectado como lote nuevo
scripts/etapa2/beeline.sh --silent=true --outputformat=tsv2 -e "$Q"
```

- Las dos consultas dan la misma cantidad y la misma huella. Si el lote de anomalías no es el 3, verlo con
  `scripts/etapa2/rastrear.sh CTRL-A 900101` (las líneas `modo=inyeccion`).
- **Decir:** "Cada cita se identifica por clínica y número, y solo se reemplaza si llega una versión mayor. Una versión
  igual con el mismo contenido cuenta como 'sin cambio', y una más vieja nunca revierte el estado."

## Escena 5 — Una publicación interrumpida y su recuperación (2 min)

```bash
scripts/etapa2/ejecutar-dag.sh '{"falla_simulada": "publicacion.tras_primera_particion"}'   # termina en failed
scripts/etapa2/beeline.sh --silent=true -e "SELECT count(*) FROM bi.v_citas"                # error: consultas bloqueadas
scripts/etapa2/ejecutar-dag.sh                                                              # la siguiente corrida recupera
scripts/etapa2/beeline.sh --silent=true -e "SELECT count(*) FROM bi.v_citas"                # vuelve, completa
```

- En Airflow, mostrar la tarea en rojo y que las siguientes no aparentan éxito. En Superset, el gráfico da error en vez
  de mostrar datos a medias.
- **Decir:** "La falla dejó una partición movida y otra no. Mientras tanto las vistas `bi` fallan a propósito: nadie ve
  una mezcla. La primera tarea de la siguiente corrida lee la bitácora de particiones y completa el cambio."

## Escena 6 — Una clínica no ve a otra (1 min)

- Con `analista.cartago`, el mismo tablero muestra solo Cartago. Intentar abrir el tablero **Operación ETL**: acceso
  denegado.
- **Decir:** "El filtro de clínica del tablero es solo comodidad. Quien aísla es la regla RLS de cada rol, que Superset
  agrega a todas las consultas, también a las que salen de la caché. Las pruebas automáticas intentan además saltarla
  con filtros manipulados y subconsultas."

## Después de grabar

1. Subir el video (Drive o YouTube, con acceso para el profesor) y pegar el enlace en [`LINK_VIDEO.md`](../../LINK_VIDEO.md).
2. Revisar que dure 10 minutos o menos.

## Práctica para la defensa (no va en el video)

Cada integrante debe poder hacerlo solo (plan, Etapa 14, paso 6):

- seguir una cita desde la transacción hasta el indicador: `scripts/etapa2/rastrear.sh CTRL-A 900101`;
- inyectar una versión antigua (`olap inyectar DIR` con un `citas.jsonl` de `version` menor) y mostrar que el hecho no
  retrocede;
- repetir un lote (escena 4) y explicar dónde se evita el duplicado: la clave de la cita y el orden
  `(version, hash_contenido)` en `transformacion/fusion.py`;
- mostrar el avance del punto de control: `SELECT * FROM ctl.checkpoint` antes y después de una corrida;
- responder qué pasa si se cae la publicación (escena 5 y [`publicacion-recuperacion.md`](publicacion-recuperacion.md)).
