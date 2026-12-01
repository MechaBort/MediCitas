# Cambios al OLTP en la Etapa 2 (contrato de extracción)

La versión entregada de la Etapa 1 es el tag `etapa1` (commit `4117bf9`). Este documento describe **todo** lo que
la Etapa 2 cambia en la base transaccional y por qué. El enunciado lo permite: *"Se permite agregar al OLTP una
versión y una marca de actualización mantenidas en la misma transacción de negocio"* (E2-1).

- Archivo: [`db/sql/06-etapa2-olap.sql`](../../db/sql/06-etapa2-olap.sql), idempotente.
- Migración: [`db/migrate/etapa2.sh`](../../db/migrate/etapa2.sh), que corre en el servicio one-shot `db-migrate`.
- Pruebas: [`olap/tests/integracion/test_contrato_oltp.py`](../../olap/tests/integracion/test_contrato_oltp.py), 20 pruebas.

## El problema: ¿qué cambió desde la última extracción?

`updated_at` no sirve como marca de agua. El trigger `set_updated_at()` le asigna `now()`, que es la hora de
**inicio** de la transacción, no la de su confirmación. Ejemplo:

| Hora | Transacción A (reserva lenta) | Extracción |
|---|---|---|
| 10:00:00 | `BEGIN`; actualiza la cita 7 → `updated_at = 10:00:00` | |
| 10:00:05 | | lee `updated_at > 09:00` y guarda la marca de agua `10:00:05` |
| 10:00:06 | `COMMIT` | |
| 10:05:00 | | lee `updated_at > 10:00:05` → **la cita 7 nunca se extrae** |

Lo mismo ocurre con cualquier contador que se asigne al escribir: el orden de **asignación** no es el de
**confirmación**. Además, `updated_at` no tiene índice y dos cambios pueden empatar.

## La solución

### 1. `version` y `change_seq` en `agenda.appointments`

| Columna | Qué es | Para qué |
|---|---|---|
| `version` | 1 al crear la cita, +1 en cada cambio | Orden de las versiones **de una cita**: en el ETL, una versión vieja (repetida o atrasada) nunca revierte una más nueva (E2-5, E2-8) |
| `change_seq` | Número **global y único** del último cambio, tomado de `agenda.appointments_change_seq` | Extracción incremental: "todo lo que cambió después del último corte" |

- **Las asigna un trigger**, `trg_appointments_40_olap_version` (BEFORE INSERT OR UPDATE), en la **misma transacción
  de negocio**.
  - Sobrescribe lo que envíe el cliente: ni la API ni un usuario pueden falsificar una versión.
  - Es `SECURITY DEFINER`: los perfiles de la Etapa 1 (`mc_reception`, …) no necesitan permiso sobre la secuencia.
  - No se tocó ninguna ruta de la API.
- **Dispara después de las validaciones** (triggers 10, 20 y 30). Un cambio rechazado no consume versión. Si la
  transacción aborta, el número que tomó queda sin usar: los huecos en `change_seq` no importan, solo el orden.
- **`CACHE 1`** en la secuencia: con caché, cada sesión reservaría bloques de números y dos sesiones podrían repartirlos
  fuera de orden.
- **Relleno de los datos existentes** con `ADD COLUMN … DEFAULT nextval(...)`. PostgreSQL evalúa ese valor fila por
  fila al reescribir la tabla, **sin disparar triggers**; un `UPDATE` de relleno fallaría con MC002 en las citas en estado
  final. Después se quita el `DEFAULT`, y el trigger queda como única fuente.

### 2. Corte consistente: `olap.registrar_corte()`

```sql
LOCK TABLE agenda.appointments IN SHARE MODE;   -- espera a los escritores en curso e impide nuevos
SELECT max(change_seq) ...;                     -- todo lo que está por debajo ya está confirmado
```

Un `INSERT` o `UPDATE` de citas toma el bloqueo `ROW EXCLUSIVE`, que es incompatible con `SHARE`. Al obtener `SHARE`:

1. Toda transacción que estaba escribiendo citas ya confirmó o abortó.
2. Ninguna nueva puede escribir hasta que el corte termine.

Por eso todo `change_seq ≤ corte` está confirmado, y todo cambio posterior recibirá un número mayor. La extracción pide
la ventana `(último corte, corte nuevo]`: **sin huecos** (no hay confirmaciones tardías) y **sin empates** (los
números son únicos). El enunciado lo permite: *"Se permite pausar brevemente las escrituras durante la extracción y
registrar un corte consistente"* (E2-2).

| Detalle | Motivo |
|---|---|
| La pausa dura milisegundos | Quien llama confirma justo después del corte; la lectura de las filas va fuera de esa transacción |
| `lock_timeout = 5s` como cláusula de la función | Si un escritor tarda más, el corte falla (y la tarea se reintenta) en lugar de dejar las reservas en cola. No afecta al resto de la sesión |
| `SECURITY DEFINER` | Pedir el modo `SHARE` exige permiso de escritura, y la cuenta de extracción no lo tiene |
| Exige `READ COMMITTED` | Allí cada sentencia ve una instantánea nueva, así que el `SELECT` posterior al `LOCK` ve lo que confirmaron los escritores esperados. En `REPEATABLE READ` la instantánea podría ser anterior al bloqueo |
| `idle_in_transaction_session_timeout = 10s` en el rol | Si el extractor muere con la transacción abierta, la sesión se corta y libera el bloqueo |

*Alternativas descartadas:*
- **Marca de agua por `updated_at` con ventana de solape:** depende de la duración máxima de una transacción.
- **Instantáneas por `xid8` / `pg_visible_in_snapshot()`:** es correcta y no pausa nada, pero es más difícil de
  sustentar.
- **CDC (replicación lógica, Debezium):** está fuera del alcance de la etapa.

### 3. Esquema `olap`: el contrato de extracción

| Vista | Columnas |
|---|---|
| `olap.v_citas` | `clinica_id, cita_id, profesional_id, servicio_id, estado, atencion_inicio, atencion_fin, creada_en, cancelada_en, cita_origen_id, actualizada_en, version, change_seq` |
| `olap.v_clinicas` | `clinica_id, codigo, nombre, zona_horaria, activa, actualizada_en` |
| `olap.v_profesionales` | `profesional_id, clinica_id, nombre_mostrado, especialidades, activo, cambio_en` |
| `olap.v_servicios` | `servicio_id, clinica_id, nombre, duracion_min, especialidad_id, especialidad, activo, actualizada_en` |

- **Sin datos personales.** No salen paciente, motivo de consulta, motivo de cancelación, quién canceló, licencia ni
  contactos. Los indicadores no los necesitan (minimización de datos, E2-10).
- **Las vistas no filtran por `activo`.** El ETL necesita ver también las bajas lógicas.
- **Desacoplan la capa analítica del esquema interno.** Si la Etapa 1 renombra una columna, solo cambia la vista.
- **`v_profesionales.especialidades`** es la lista ordenada de especialidades activas, y `cambio_en` es el último
  cambio observado del profesional o de sus especialidades. Son la base de la dimensión SCD2 (Etapa 7).
  - Un borrado físico de una especialidad no deja huella en `specialties_per_professionals`. Por eso el trigger
    `trg_spp_40_touch_professional` (AFTER DELETE) actualiza `professionals.updated_at`.

### 4. Cuenta de extracción `mc_olap_extract`

| Propiedad | Valor |
|---|---|
| Atributos | `LOGIN NOINHERIT CONNECTION LIMIT 5` |
| Puede | `CONNECT`, `USAGE` sobre `olap`, `SELECT` sobre las 4 vistas, `EXECUTE` sobre `registrar_corte()` |
| No puede | Leer ninguna tabla de `admin`, `agenda` ni `clinical` (probado: `42501`) |
| Límites | `statement_timeout 15min`, `idle_in_transaction_session_timeout 10s`, `search_path = olap` |

Además, `EXECUTE` de las funciones nuevas está revocado a `PUBLIC`, como en `02-grants.sql`. Sin eso, cualquier
servicio de la Etapa 1 podría ejecutar el corte y bloquear las reservas; está probado que no puede.

## Cómo se aplica

| Caso | Qué ocurre |
|---|---|
| Instalación limpia | `00-init.sh` ejecuta `db/sql/*.sql`, incluida la `06`, cuando el rol todavía no existe (sus permisos se omiten). Luego `db-migrate` crea el rol y vuelve a aplicar la `06`, que concede los permisos |
| Base de la Etapa 1 con datos | `00-init.sh` no se repite (el volumen ya existe). `db-migrate` aplica todo: columnas con relleno, triggers, vistas, rol y permisos |
| Reinicios | `db-migrate` corre en cada `up` y no cambia nada (probado: mismas versiones y mismos números) |
| Kubernetes (`k8s/`, fuera del alcance) | El Job ejecuta `00-init.sh`, que incluye la `06`, sin el rol: se agregan las columnas y triggers y no se conceden permisos. `00-init.sh` y `k8s/` no se modificaron |

## Evidencia

| Prueba | Requisito | Resultado |
|---|---|---|
| `test_contrato_oltp.py` (20 pruebas: versión, falsificación, reprogramación, corte que espera al escritor, timeout sin efectos, cambio posterior al corte, cita antigua, READ COMMITTED, permisos, vistas sin PII, borrado de especialidad, idempotencia) | E2-1, E2-2, E2-8, E2-10, E2-11, CA4, SCD2 | 20/20 |
| Regresión completa de la Etapa 1 en un proyecto aislado ([`evidencias/regresion-etapa1-tras-oltp.txt`](evidencias/regresion-etapa1-tras-oltp.txt)) | CA8 | 167/167 |
| Diccionario de datos regenerado ([`../diccionario-datos.md`](../diccionario-datos.md)) | E2-1 | 8 líneas nuevas (columnas, índice y triggers) |
