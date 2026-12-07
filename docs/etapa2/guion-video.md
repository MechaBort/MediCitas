# Guion del video: qué decir y qué pegar, paso a paso

Dura unos **8 minutos** (máximo 10). Todo está ensayado. Para grabarlo hacen falta unos **30 minutos**, porque hay que
pausar mientras el sistema trabaja.

| Marca | Qué significa |
|---|---|
| 🖱️ **HAZ** | Un clic o abrir algo |
| ⌨️ **PEGA** | Copiar el comando en la terminal y dar Enter |
| 👀 **DEBE SALIR** | Lo que tienes que ver. Si sale otra cosa, ve a [Si algo sale mal](#si-algo-sale-mal) |
| 🎙️ **DI** | Léelo en voz alta, tal cual |
| ⏸️ **PAUSA** | Pausar la grabación en OBS y esperar |

---

## Parte 1. Entiéndelo en 3 minutos

**El problema.** Varias clínicas usan MediCitas para agendar. Esa base (la de la Etapa 1) está hecha para reservar rápido.
Si además le pides estadísticas de miles de citas, la vuelves lenta para el que está reservando.

**La solución.** Hacer **otra base solo para estadísticas** y pasarle los datos cada dos horas. Piénsalo como una
cafetería: la caja registradora atiende clientes, y cada cierto rato alguien copia las ventas a un cuaderno para sacar
cuentas sin estorbar en la caja.

| En la cafetería | En el proyecto | Nombre técnico |
|---|---|---|
| La caja | La base de las citas | OLTP (PostgreSQL) |
| Copiar solo las ventas nuevas | Sacar las citas que cambiaron | Extracción por lotes |
| Revisar que estén bien escritas | Limpiar y validar | Transformación (Spark) |
| La hoja de "estas están raras" | Lo que viene malo se aparta, no se borra | Cuarentena |
| El cuaderno ordenado | La base de estadísticas | Warehouse |
| El que hace la copia a su hora | El que ordena los pasos | Airflow (el DAG) |
| La pizarra con los gráficos | El tablero | Superset |

**Las cuatro cosas que demuestra el video:**

1. **Un cambio llega hasta el tablero.** Cancelas una cita y el gráfico cambia.
2. **Repetir no duplica.** Si copias dos veces lo mismo, el resultado no cambia.
3. **Si se cae a la mitad, nadie ve datos malos.** El tablero se bloquea y luego se recupera solo.
4. **Una clínica no ve los datos de otra.**

---

## Parte 2. Preparación (no se graba, 5 minutos)

### 2.1 Encender el sistema

**En la computadora de Sebastián** (los datos ya están cargados):

```bash
cd ~/Work/MediCitas-OLAP
export COMPOSE_PROJECT_NAME=mc-video MEDICITAS_PERMITIR_FALLAS=1
docker compose up -d
```

<details>
<summary><b>En otra computadora</b> (hay que cargar los datos: unos 25 minutos)</summary>

Se necesita Docker, `jq` y una terminal bash (en Windows, Git Bash). Desde la carpeta del repositorio actualizado:

```bash
cp -n .env.example .env
export COMPOSE_PROJECT_NAME=mc-video MEDICITAS_PERMITIR_FALLAS=1
docker compose up --build -d
scripts/etapa2/control.sh
```

Debe terminar con `OK citas de control … (esperado=26, obtenido=26)`.
</details>

### 2.2 Preparar la terminal

⌨️ **PEGA** todo este bloque **en la misma terminal**. Agranda la letra con `Ctrl` y `+`.

```bash
consultar() { scripts/etapa2/beeline.sh --silent=true -e "$1" </dev/null 2>&1 | grep -oE '^[|+].*[|+]$|MediCitas: publicación en curso \(pub [0-9]+\)' | uniq; }
HUELLA="SELECT count(*) AS citas, left(sha2(concat_ws(',', sort_array(collect_list(sha2(to_json(struct(*)), 256)))), 256), 16) AS huella FROM bi.v_citas"
metricas() { docker compose exec -T olap-db psql -U olap_ctl -d medicitas_ctl -P pager=off -c "SELECT tarea, leidos, aplicados, sin_cambio, obsoletos, conflictos, cuarentena FROM ctl.metrica_tarea WHERE tarea IN ('extraer', 'transformar') AND run_id = (SELECT run_id FROM ctl.ejecucion ORDER BY inicio DESC LIMIT 1) ORDER BY inicio"; }
consultar "$HUELLA"
```

👀 **DEBE SALIR** una tablita con `citas` (4051 o un poco más) y `huella` (letras y números).

### 2.3 Abrir las ventanas

| # | Qué abrir | Cuenta |
|---|---|---|
| 1 | El diagrama: `diagramas/png/etapa2-arquitectura-logica.png` | — |
| 2 | Airflow: <http://localhost:8081/dags/medicitas_etl> | `admin` / `admin_dev` |
| 3 | Tablero de San José: <http://localhost:8088/superset/dashboard/indicadores-citas/> | `analista.sanjose` / `clinica_dev` |
| 4 | El mismo tablero, en una **ventana privada** (`Ctrl+Shift+N`) | `analista.cartago` / `clinica_dev` |

En los tableros, espera a que carguen todos los gráficos.

### 2.4 Justo antes de grabar

⌨️ **PEGA** esto. Es el permiso para usar la API y **vence a los 15 minutos**: si te atrasas, pégalo otra vez.

```bash
TOKEN=$(curl -s -d 'grant_type=password&client_id=medicitas-api&username=recepcion.sanjose&password=medicitas' http://localhost:8080/realms/medicitas/protocol/openid-connect/token | jq -r .access_token)
for d in $(seq 1 24); do HORA=$(curl -s -H "Authorization: Bearer $TOKEN" "http://localhost:3000/availability/professionals/6?serviceId=2&date=$(date -d "+$d day" +%F)" | jq -r '.slots[0].start // empty'); [ -n "$HORA" ] && break; done; clear; echo "Espacio libre: $HORA"
```

👀 **DEBE SALIR** `Espacio libre: 2026-12-…`, con una fecha.

> **No grabes cerca de las 6, 8 o 10 de la noche en punto:** a las horas pares el sistema corre solo y se cruzaría.

---

## Parte 3. El video

### Escena 0. Presentación (40 s)

🖱️ **HAZ:** muestra el diagrama (ventana 1). **Empieza a grabar.**

🎙️ **DI:**

> Hola, somos Sebastián Chaves, Emmanuel Blanco y Fabricio Hernández, y esta es la segunda etapa de MediCitas.
>
> En la primera etapa hicimos el sistema donde varias clínicas agendan sus citas. Esa base está hecha para reservar rápido,
> no para sacar estadísticas. Por eso construimos esta segunda parte: cada dos horas copiamos los cambios, los
> limpiamos con Spark y los guardamos en una base aparte, pensada solo para analizar. Airflow ordena todo el proceso, y los
> resultados se ven en Superset.
>
> Vamos a seguir una cita real por todo ese camino.

### Escena 1. Se cancela una cita (1 min 30 s)

🖱️ **HAZ:** ve al tablero de San José (ventana 3). Baja hasta **Indicadores por profesional** y señala, en la primera fila
(**2026-12, Laura Mora Jiménez**), la columna **Canceladas**.

🎙️ **DI:** *(donde dice [número], lee el que veas)*

> Este es el tablero de la clínica de San José. Fíjense en la doctora Laura Mora: en diciembre tiene [número] citas
> canceladas. Vamos a hacer que ese número cambie.
>
> Primero reservo una cita con ella, usando la API de la primera etapa.

🖱️ **HAZ:** ve a la terminal. ⌨️ **PEGA:**

```bash
curl -s -X POST http://localhost:3000/appointments -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d "{\"patientId\":1,\"professionalId\":6,\"serviceId\":2,\"start\":\"$HORA\"}" | tee /tmp/cita.json | jq
```

👀 **DEBE SALIR** un bloque con `"status": "reservada"`.

🎙️ **DI:**

> Quedó reservada. Ahora la cancelo.

⌨️ **PEGA:**

```bash
CITA=$(jq .appointmentId /tmp/cita.json); curl -s -X POST http://localhost:3000/appointments/$CITA/cancel -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"reason":"El paciente no puede asistir"}' | jq
```

👀 **DEBE SALIR** un bloque con `"status": "cancelada"`.

⌨️ **PEGA:**

```bash
docker compose exec -T db psql -U mc_owner -d medicitas -c "SELECT appointment_id, status_name, version, change_seq FROM agenda.appointments JOIN agenda.appointment_statuses USING (appointment_status_id) WHERE appointment_id = $CITA"
```

👀 **DEBE SALIR** una fila con `cancelada`, `version` 2 y un `change_seq`.

🎙️ **DI:**

> Así quedó en la base. Aquí hay dos números importantes. La versión dice cuántas veces cambió esta cita: es dos, porque se
> creó y se canceló. Y el change sequence es un contador que sube con cada cambio de cualquier cita. Con ese contador
> sabemos exactamente qué hay nuevo desde la última copia, sin depender del reloj.

### Escena 2. El proceso corre (2 min)

⌨️ **PEGA:**

```bash
scripts/etapa2/ejecutar-dag.sh
```

🖱️ **HAZ:** apenas empiece, cambia a Airflow (ventana 2) y recarga. Los cuadritos de la columna nueva se van poniendo en
verde. **No pauses:** tarda unos 2 minutos y mientras tanto hablas. Señala cada tarea cuando la menciones.

🎙️ **DI:** *(con calma)*

> Este es el proceso en Airflow. Corre solo cada dos horas, pero aquí lo disparé a mano. Cada fila es una tarea, y van en
> orden.
>
> La primera, recuperar publicación, revisa si la corrida anterior se cayó a la mitad. Ahorita la vamos a ver en acción.
>
> Después, extraer copia del sistema de citas solo lo que cambió. No trae nombres ni cédulas de pacientes: los datos personales
> nunca salen de la base original. Y validar lote crudo comprueba que la copia llegó completa.
>
> Transformar es la parte de Spark, y es la que más tarda. Revisa cada cita y aparta en una cuarentena las que vienen mal,
> con el motivo. También pasa las fechas a la hora local de cada clínica, y guarda la historia de los profesionales: si un
> doctor cambia de especialidad, las citas viejas conservan la que tenía.
>
> Validar staging revisa el resultado antes de publicarlo.
>
> Y las últimas publican: se cierra el acceso al tablero, se cambian los datos y se vuelve a abrir. Así nadie ve datos a medias.
>
> El vigilante, al final, solo se activa si algo falló. Por eso queda saltado.

🖱️ **HAZ:** vuelve a la terminal. Si no ha terminado, ⏸️ **PAUSA** hasta que diga `estado final: success`. ⌨️ **PEGA:**

```bash
metricas
```

👀 **DEBE SALIR** `extraer` con `leidos` 1 y `transformar` con `aplicados` 1.

🎙️ **DI:**

> Terminó bien. Y vean: de más de cuatro mil citas leyó solamente una, la que acabamos de cancelar.

### Escena 3. El tablero cambió (1 min 15 s)

🖱️ **HAZ:** tablero de San José (ventana 3). Recarga con `F5`, espera los gráficos y baja a la misma fila de Laura Mora.

👀 **DEBE SALIR** el número de **Canceladas** con **uno más** que antes.

🎙️ **DI:**

> Recargo el tablero, y la doctora Mora pasó a [número nuevo] canceladas. Ese es el recorrido completo: de la API hasta el
> indicador.

🖱️ **HAZ:** sube al inicio.

🎙️ **DI:**

> Arriba dice hasta qué momento llegan los datos, porque esto no es en tiempo real. Y estos son los cuatro
> indicadores: las citas por estado, la tasa de ausentismo, la tasa de cancelación, y con cuánta anticipación se reserva.

🖱️ **HAZ:** a la izquierda, en **Profesional**, elige **Laura Mora Jiménez** y clic en **Apply filters** (abajo).

🎙️ **DI:**

> Se puede filtrar, por ejemplo, por profesional.

🖱️ **HAZ:** clic en **Periodo de atención** → **Range type: Current** → **Current month** → **APPLY** → **Apply filters**.

🎙️ **DI:**

> Y por periodo: aquí queda solo el mes actual.

🖱️ **HAZ:** clic en **Clear all** y en **Apply filters**.

### Escena 4. Repetir no duplica (1 min)

🖱️ **HAZ:** terminal. ⌨️ **PEGA:**

```bash
clear; consultar "$HUELLA"
```

👀 **DEBE SALIR** la tablita con `citas` y `huella`.

🎙️ **DI:**

> Ahora, ¿qué pasa si un lote se procesa dos veces por error? Esta es la cantidad de citas, y esta es una huella: un código
> que se calcula con todo el contenido. Si cambia un solo dato, la huella cambia.
>
> Voy a procesar otra vez un lote que ya se había cargado.

⌨️ **PEGA:**

```bash
scripts/etapa2/ejecutar-dag.sh '{"modo": "reprocesar", "lotes": [3]}'
```

⏸️ **PAUSA** (2 minutos) hasta que diga `estado final: success`. **Sigue grabando** y ⌨️ **PEGA:**

```bash
metricas; consultar "$HUELLA"
```

👀 **DEBE SALIR** `transformar` con `leidos` 4 y `aplicados` **0**, y la **misma huella** de arriba.

🎙️ **DI:**

> Leyó cuatro registros y aplicó cero. Y la huella es idéntica. Esto funciona porque cada cita tiene su número de versión:
> solo se reemplaza si llega una versión más nueva. Una repetida no hace nada, y una vieja nunca pisa a la nueva.

### Escena 5. Se cae y se recupera (2 min)

🎙️ **DI:**

> Por último, el peor caso: que el sistema se caiga justo mientras publica. Voy a provocar esa falla a propósito.

⌨️ **PEGA:**

```bash
clear; scripts/etapa2/ejecutar-dag.sh '{"modo": "reprocesar", "meses": ["2025-01", "2025-02", "2025-03"], "falla_simulada": "publicacion.tras_primera_particion"}'
```

⏸️ **PAUSA.** Tarda unos **7 minutos**, porque Airflow lo reintenta dos veces antes de rendirse. Espera hasta que diga
`estado final: failed`. **Aquí fallar es lo correcto.** Sigue grabando.

🖱️ **HAZ:** muestra Airflow (ventana 2), recargado.

👀 **DEBE SALIR** `aplicar_particiones` en **rojo**.

🎙️ **DI:**

> Airflow lo reintentó dos veces y la corrida quedó en rojo. La publicación quedó a la mitad: unas partes son nuevas y otras
> todavía son viejas. ¿Qué ve ahora un usuario?

🖱️ **HAZ:** terminal. ⌨️ **PEGA:**

```bash
consultar "$HUELLA"
```

👀 **DEBE SALIR** `MediCitas: publicación en curso (pub …)`.

🎙️ **DI:**

> No ve nada. El sistema se bloquea a propósito, porque es mejor no mostrar datos que mostrar una mezcla equivocada.
>
> Para recuperarlo no hay que arreglar nada a mano. Basta con la siguiente corrida.

⌨️ **PEGA:**

```bash
scripts/etapa2/ejecutar-dag.sh
```

⏸️ **PAUSA** (2 minutos y medio) hasta que diga `estado final: success`. **Sigue grabando** y ⌨️ **PEGA:**

```bash
consultar "$HUELLA"
```

👀 **DEBE SALIR** la **misma huella** de la escena 4.

🎙️ **DI:**

> Se recuperó solo. La primera tarea, recuperar publicación, revisó una bitácora donde está anotado qué partes ya se habían
> cambiado, y completó las que faltaban. Y la huella es la misma de antes de la falla: no se perdió ni se duplicó nada.

### Escena 6. Cada clínica ve lo suyo (30 s)

🖱️ **HAZ:** muestra el tablero de Cartago (ventana 4), recargado, y señala la tabla de arriba.

👀 **DEBE SALIR** solo la clínica de Cartago, con otros números.

🎙️ **DI:**

> Este es el mismo tablero, pero con la cuenta de la clínica de Cartago. Solo ve sus datos. No es un filtro que se pueda
> quitar: Superset le agrega a cada consulta una regla de seguridad por clínica.

### Cierre (10 s)

🎙️ **DI:**

> Con esto vimos una cita desde que se cancela hasta su indicador, una repetición sin duplicados y la recuperación de
> una falla. Muchas gracias.

⏹️ **Detén la grabación.**

---

## Parte 4. Después de grabar

1. Revisa que dure **10 minutos o menos**.
2. Súbelo a YouTube como **No listado** (o a Drive con *Cualquier persona con el enlace*) y ábrelo en una ventana privada
   para comprobar que se ve.
3. Pega el enlace en `LINK_VIDEO.md`.

## Si algo sale mal

| Qué pasó | Qué hacer |
|---|---|
| `401` o `Unauthorized` al reservar o cancelar | Venció el permiso: pega otra vez el bloque 2.4 |
| `409` al reservar | Alguien ocupó ese espacio: pega otra vez el bloque 2.4 |
| `consultar: command not found` | Cambiaste de terminal: pega los bloques 2.1 y 2.2 |
| La consulta dice `publicación en curso` y no es la escena 5 | Hay una corrida en marcha: espera 2 minutos |
| La falla de la escena 5 terminó en `success` | Faltó la variable: pega el bloque 2.1 y repite la escena |
| El tablero dice error | Espera un minuto y recarga con `F5` |
| Te equivocaste hablando | Pausa, respira y repite desde el último 🎙️. No hace falta que quede perfecto |

---

## Para la defensa: las preguntas más probables

| Pregunta | Respuesta |
|---|---|
| ¿Por qué otra base y no consultar la original? | Las estadísticas leen miles de filas y harían lenta la reserva de citas. Además, guardan historia que la original no conserva |
| ¿Cómo saben qué cambió? | Con `change_seq`, un contador que sube con cada cambio. Guardamos hasta cuál se copió (el *punto de control*) |
| ¿Por qué no usar la fecha de modificación? | Dos transacciones pueden terminar en distinto orden del que empezaron, y se perdería un cambio |
| ¿Cuándo avanza el punto de control? | Solo cuando el lote quedó escrito y validado. Si falla antes, se vuelve a extraer |
| ¿Por qué no se duplica? | Cada cita se identifica por clínica y número, y solo gana una versión mayor |
| ¿Qué es la cuarentena? | Donde van los registros malos, con su motivo. No se borran, para poder explicar las diferencias |
| ¿Qué es SCD tipo 2? | Guardar la versión vieja de un profesional cuando cambia de especialidad, con sus fechas, en vez de pisarla |
| ¿Qué es la compuerta? | Las vistas del tablero fallan a propósito mientras se publica, para no mostrar datos a medias |
| ¿Qué es un hecho y una dimensión? | El hecho es lo que pasó (una cita). Las dimensiones lo describen: clínica, profesional, servicio y fecha |
| ¿Por qué dividir los datos por mes? | Para ver marzo solo se lee la carpeta de marzo |
| ¿Cómo aíslan las clínicas? | Con RLS en Superset: una regla por rol que se agrega a cada consulta |

Para mostrar una cita en vivo: `scripts/etapa2/rastrear.sh CTRL-A 900101`.
