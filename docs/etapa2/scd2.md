# Dimensión profesional SCD tipo 2 (Etapa 7)

> **Estado:** la dimensión guarda la historia de cada profesional y cada cita apunta a la versión vigente cuando se
> creó. Pruebas unitarias y prueba de punta a punta contra el OLTP real.
>
> **Desde la Etapa 8:**
> - `bi.v_citas` expone las dos vistas del profesional: `profesional_id` y `profesional_nombre` de la versión
>   **actual** (para desgloses estables) y `especialidades_al_crear` de la versión **histórica**
>   (`olap/medicitas_olap/sql/bi/v_citas.sql`).
> - Las validaciones de este documento las llama `publicacion.validar_staging` sobre lo escrito
>   en staging (ver [`publicacion-recuperacion.md`](publicacion-recuperacion.md)), y ya no `ejecutar.aplicar`.
>
> **Dónde está:**
> - El código, en `olap/medicitas_olap/transformacion/scd2.py`, más `hechos.asignar_profesional_sk` y
>   `fusion.particiones_reasociadas`.
> - Las pruebas, en `olap/tests/unit/test_scd2.py` y `olap/tests/integracion/test_scd2_e2e.py`.

## 1. El problema

Un profesional puede cambiar con el tiempo: gana o pierde una especialidad, cambia el nombre con que se muestra o
deja de estar activo. Si la dimensión solo guardara el dato de hoy (**SCD tipo 1**, como clínica y servicio), un
reporte de "citas reservadas por especialidad" contaría las citas del año pasado con las especialidades de hoy, y
el pasado cambiaría cada vez que alguien edita un perfil.

Un **SCD tipo 2** (*slowly changing dimension*, dimensión que cambia lentamente) resuelve eso: cuando cambia un dato
que importa para la historia, la fila no se sobrescribe. Se **cierra** la versión vigente y se **abre** una nueva.
Cada cita apunta a la versión que valía en su momento.

Ejemplo con Ana Mora, que el 5 de marzo a las 10:00 agrega Pediatría:

| profesional_sk | profesional_id | especialidades | vigente_desde | vigente_hasta | es_actual |
|---|---|---|---|---|---|
| sk(100, 1900-01-01) | 100 | Medicina general | 1900-01-01 | 2025-03-05 10:00 | false |
| sk(100, 2025-03-05 10:00) | 100 | Medicina general, Pediatría | 2025-03-05 10:00 | 9999-12-31 | true |

Una cita creada el 1 de marzo apunta a la primera fila y una creada el 6 de marzo, a la segunda.

## 2. Qué crea una versión nueva

- **Atributos tipo 2:** `especialidades`, `nombre_mostrado` y `activo`. Se resumen en un solo número,
  `atributos_hash` (xxhash64 de los tres). Comparar un número es más simple que comparar tres columnas, y el hash
  queda guardado en la fila para la próxima corrida.
- **Solo** se crea una versión si cambia el hash. `cambio_en` (de la vista `olap.v_profesionales`) se mueve con
  cualquier modificación del usuario o del profesional, aunque sea ajena, como un cambio de correo. Si solo se
  moviera `cambio_en`, aparecerían versiones idénticas sin ningún significado.
- `clinica_id` no versiona: un profesional no cambia de clínica en el OLTP.

## 3. Vigencias

- Los intervalos son **semiabiertos**, `[vigente_desde, vigente_hasta)`: incluyen el inicio y excluyen el fin. Así
  dos versiones seguidas se tocan sin compartir ningún instante: la primera termina justo donde empieza la segunda.
- La **primera** versión empieza en `1900-01-01`. Antes de la primera extracción no hay historia que distinguir, y
  así cualquier cita, por vieja que sea, cae en alguna versión.
- La versión **abierta** termina en `9999-12-31` y es la única con `es_actual = true`.
- La SK es `claves.sk(profesional_id, vigente_desde)`: la misma versión tiene la misma SK en cualquier corrida, sin
  mapa de claves (ver `modelo-dimensional.md`).

**Inicio de una versión nueva:** `greatest(cambio_en, vigente_desde de la anterior + 1 µs)`. Normalmente es
`cambio_en`. El `+ 1 µs` solo actúa si dos cambios llegan con el mismo `cambio_en` o con uno anterior: en ese caso
la versión nueva empieza un microsegundo después de la anterior, y no hay versiones de duración cero ni solapes.

Esa regla es recursiva: cada inicio depende del anterior. Spark no recorre filas una por una (y el plan prohíbe los
bucles en Python), así que `scd2._inicios` usa la forma cerrada de la misma regla, en microsegundos:

```
desde_n = max(instante_k − k, para k = 0..n) + n
```

Es un máximo acumulado sobre una ventana ordenada, que Spark calcula en una sola pasada. Se puede comprobar a mano:
con instantes 10, 10 y 50 da 10, 11 y 50, igual que aplicar la regla paso a paso.

## 4. Instante de negocio: la creación de la cita

Cada cita apunta a la versión vigente en su `creada_en_utc`:
`vigente_desde ≤ creada_en_utc < vigente_hasta` (`hechos.asignar_profesional_sk`).

| Instante | Por qué sí o por qué no |
|---|---|
| **`creada_en` (elegido)** | Es cuando el paciente eligió al profesional, con las especialidades que tenía entonces. No cambia nunca: cancelar, atender o mover la cita no la cambia de versión |
| `atencion_inicio` | Una cita a 6 meses quedaría asociada a una versión que todavía no existe cuando se reserva, y reprogramarla la movería de versión |
| `actualizada_en` | Cada cambio de estado movería la cita de versión: cancelar una cita de marzo en junio la pasaría a la versión de junio |

## 5. Cómo se arma en una corrida (`scd2.fusionar`)

Cada lote trae una **instantánea completa** de profesionales. Una corrida puede aplicar varios lotes juntos (por
ejemplo, si el DAG estuvo detenido), así que `fusionar` no mira solo el último:

1. `instantaneas()` deja una fila por profesional y lote, con su `atributos_hash`.
2. Por profesional se arma una secuencia: su versión actual publicada y después cada instantánea, **en orden de
   lote**. Una fila abre versión si su hash es distinto del de la fila anterior.
3. Se calculan las vigencias (sección 3). Las versiones ya cerradas no se tocan.

Por eso aplicar los lotes de uno en uno o todos en una corrida deja las mismas versiones, SK y vigencias
(`test_reconstruccion_desde_todo_el_crudo_igual_a_vigente`). Si `fusionar` mirara solo el último lote, perdería
los cambios intermedios.

**Miembro inferido.** Si una cita llega antes que su profesional, la Etapa 5 crea un miembro inferido: la versión
inicial con atributos "Pendiente", vigente desde 1900. Cuando llega el profesional real, su versión inicial **ocupa
el lugar** del inferido con la misma SK (también empieza en 1900), y las citas no se tocan. No cuenta como versión
nueva.

## 6. Reasociación tardía (`fusion.particiones_reasociadas`)

Una versión nueva puede cambiar la versión de citas **ya publicadas**: las de ese profesional creadas desde que
empieza (`creada_en_utc ≥ vigente_desde`). Pasa cuando el cambio del profesional se observa en un lote posterior al
de la cita.

Esas citas no cambiaron, así que no vienen en el lote. Por eso `aplicar` agrega sus meses a las particiones
afectadas, y al reconstruir cada partición afectada recalcula la SK del profesional de **todas** sus filas.
Recalcular toda la partición es simple y correcto porque la SK es determinista: las filas que no cambian de versión
quedan con la misma SK. El costo es reescribir meses enteros, que es lo que la publicación ya hace por partición.
Solo se tocan los meses con citas afectadas (`test_reasociacion_tardia`).

## 7. Validaciones antes de publicar

`publicacion.validar_staging` rechaza la publicación (queda FALLIDA y no se publica nada) si:

- `scd2.validar_vigencias`: algún profesional tiene una versión sin duración, una primera versión que no empieza
  en 1900, un solape o un hueco con la anterior, o no tiene **exactamente una** versión actual (la abierta);
- alguna cita no cae en la vigencia de la versión a la que apunta (`vigente_desde ≤ creada_en_utc < vigente_hasta`);
- `claves.validar_unicidad`: dos versiones distintas producen la misma SK.

## 8. Límites (se aceptan y se documentan)

- **Varias modificaciones entre dos extracciones colapsan en una versión.** La extracción toma una foto por lote:
  si Ana agrega Pediatría a las 10:00 y Cardiología a las 11:00, y la extracción corre a las 12:00, se ve un solo
  cambio. Para tener cada cambio habría que leer un historial de cambios del OLTP (CDC), que está fuera del alcance.
- **`cambio_en` es la última modificación observada**, no la del atributo que cambió. Si a las 10:00 cambia la
  especialidad y a las 11:00 el correo, la versión empieza a las 11:00, y una cita creada a las 10:30 cae en la
  versión anterior.
- **Antes de la primera extracción solo existe la versión 1900.** El warehouse no conoce la historia anterior a su
  primera carga.
- **Las citas del seed creadas antes del alta del profesional caen en la versión inicial**, porque la versión
  inicial empieza en 1900 y no en la fecha de alta.

## 9. Pruebas

| Prueba | Qué demuestra |
|---|---|
| `test_cambio_crea_version_sin_solape` | Un cambio cierra la versión y abre otra desde `cambio_en`; el mismo `cambio_en` repetido abre la siguiente 1 µs después |
| `test_repetir_cambio_no_crea_version` | Recibir los mismos atributos otra vez no crea versiones |
| `test_cambio_ajeno_no_crea_version` | Si solo se mueve `cambio_en`, no hay versión nueva |
| `test_reconstruccion_desde_todo_el_crudo_igual_a_vigente` | Lote a lote o todo junto: mismas versiones, SK y vigencias |
| `test_vigencias_rotas_se_detectan` | `validar_vigencias` rechaza solapes, huecos y dos versiones actuales |
| `test_hecho_anterior_y_posterior_al_cambio` | Cita creada antes → v1; creada después → v2 |
| `test_actualizar_estado_no_mueve_asociacion` | Cancelar la cita después del cambio no la mueve de versión |
| `test_reasociacion_tardia` | Una cita publicada pasa a la versión nueva y solo se reconstruye su mes |
| `test_scd2_de_punta_a_punta` | Lo mismo con fechas reales del OLTP: A → v1, nueva especialidad, B → v2, cancelar A no la mueve, repetir el cambio no crea v3 |
