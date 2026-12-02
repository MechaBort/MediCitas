# Extracción por lotes (E2-1 a E2-4)

| Pieza | Dónde |
|---|---|
| Contrato del OLTP (vistas `olap.*`, `registrar_corte()`, cuenta mínima) | [`cambios-oltp.md`](cambios-oltp.md) |
| Columnas que se extraen de cada vista | [`olap/medicitas_olap/esquemas.py`](../../olap/medicitas_olap/esquemas.py) |
| Job de extracción y validación | [`olap/medicitas_olap/extraccion.py`](../../olap/medicitas_olap/extraccion.py) |
| Manifiesto | [`olap/medicitas_olap/manifiesto.py`](../../olap/medicitas_olap/manifiesto.py) |
| Punto de control y estado de los lotes | [`olap/medicitas_olap/ctl.py`](../../olap/medicitas_olap/ctl.py), esquema `ctl` en `olap-db` |
| Pruebas | `olap/tests/integracion/test_extraccion.py`, `test_control.py` y `unit/test_manifiesto.py` |

```bash
scripts/etapa2/carga-inicial.sh               # carga inicial: extrae (0, corte] y valida el lote
scripts/etapa2/carga-inicial.sh incremental   # un lote incremental (el DAG de la Etapa 9 lo hace solo)
```

## 1. Esquema de extracción (E2-1)

Cada lote trae **la ventana de cambios de citas** y una **instantánea completa de las dimensiones**, que son tablas
pequeñas. Las columnas se piden por nombre, nunca con `SELECT *`.

| Entidad | Vista | Qué contiene |
|---|---|---|
| `citas` | `olap.v_citas` | Identificadores de clínica y cita, profesional, servicio, `estado` (el último confirmado), inicio y fin de la atención programada, creación, cancelación, `cita_origen_id` (reprogramación), `version` y `change_seq` |
| `clinicas` | `olap.v_clinicas` | Código, nombre y **zona horaria** (define el día y el mes locales) |
| `profesionales` | `olap.v_profesionales` | Nombre mostrado, especialidades activas (lista ordenada), activo y `cambio_en` |
| `servicios` | `olap.v_servicios` | Nombre, duración y especialidad |

Reglas del contrato:
- **Sin borrado físico.** Una cancelación o reprogramación es un cambio de `estado`, no un `DELETE`.
- **Último estado confirmado.** No se conservan los estados intermedios de cada cita (el enunciado no lo exige), sino el
  último confirmado y su `version`.
- **Reprogramación.** La cita original queda en `reprogramada`, y la nueva cita es otra fila con `cita_origen_id`.
- **Sin datos personales:** ni paciente, ni motivo de consulta, ni motivo de cancelación.

## 2. Selección incremental y punto de control (E2-2)

**Qué se extrae:** las citas con `change_seq` en la ventana `(checkpoint, corte]`.

| Pregunta del enunciado | Respuesta |
|---|---|
| ¿Cómo se detectan las citas nuevas o modificadas? | Cada INSERT o UPDATE recibe un `change_seq` nuevo en la misma transacción, de una secuencia global |
| ¿Por qué no basta el máximo id de cita? | Una cita antigua que se cancela conserva su id. Con `change_seq` recibe un número nuevo y entra en el siguiente lote (probado: `test_actualizacion_de_cita_antigua_es_capturada`) |
| ¿Límites de la ventana? | Excluye el inicio (el checkpoint, ya extraído) e incluye el fin (el corte) |
| ¿Empates? | No existen: `change_seq` es único (índice `UNIQUE`) |
| ¿Confirmaciones tardías? | El corte toma un bloqueo `SHARE` que **espera** a que terminen las transacciones que escriben citas. Todo `change_seq ≤ corte` ya está confirmado (probado: `test_corte_espera_escritor_en_curso`) |
| ¿Concurrencia durante la lectura? | Si una cita cambia después del corte, su nuevo `change_seq` es mayor que el corte: no entra en este lote y entra completa en el siguiente (probado: `test_cambio_tras_corte_llega_en_siguiente_lote`) |
| ¿Pausa de escrituras? | Sí, breve: la transacción del corte se confirma enseguida y Spark lee después. Un escritor de más de 5 s hace fallar el corte, y la tarea se reintenta |
| ¿Cuándo avanza el punto de control? | **Solo** al validar el lote contra su manifiesto, en la misma transacción que lo marca `LISTO`. Antes de eso, ninguna falla mueve el checkpoint |
| ¿Estado propio de la aplicación al warehouse? | Sí. Un lote `LISTO` queda pendiente (`aplicado_en_pub` en NULL) hasta que una publicación lo aplique (Etapas 6–8) |

**Ventanas contiguas.** Un lote solo pasa a `LISTO` si empieza exactamente donde está el checkpoint. Así nunca queda un
hueco entre dos lotes ni se aplican fuera de orden (`test_ventana_no_contigua_se_rechaza`).

## 3. Lotes recuperables (E2-3)

```
/data/medicitas/raw/
  _tmp/lote000042-1a2b3c4d/     escritura en curso (nunca se lee)
  lote000042/
    citas/part-*.json.gz         JSON Lines + gzip, marcas ISO 8601 en UTC con microsegundos
    clinicas/  profesionales/  servicios/
    _MANIFIESTO.json             se escribe al final
```

**Contenido del manifiesto:**
- `lote_id`, `modo`, `ventana` (`desde_excl`, `hasta_incl`) y `corte_en`;
- `esquema_version` y formato;
- por entidad: vista, esquema y filas, más cada archivo con sus filas y su SHA-256;
- `estado: "COMPLETO"` y `run_id`.

**Por qué JSON Lines y no Parquet en la zona cruda:**
- Es texto auditable: se lee con cualquier herramienta.
- Conserva el valor tal como salió del origen.
- La transformación lo lee con un **esquema explícito** en el que todo es texto, más `_registro_corrupto`, así un valor
  mal formado llega a la cuarentena con su motivo en vez de convertirse en NULL en silencio (Etapa 6).
- El warehouse sí es Parquet.

**Recuperación ante fallas, probada con fallas inyectadas:**

| Dónde se cae | Qué queda | Qué hace el reintento |
|---|---|---|
| Mientras escribe (`extraccion.durante_escritura`) | Archivos solo en `_tmp/`; el lote en `EXTRAYENDO` | Descarta el lote, borra `_tmp/` y vuelve a extraer **la misma ventana** |
| Después del renombre y antes del manifiesto (`extraccion.antes_manifiesto`) | `loteN/` sin manifiesto; la validación lo rechaza: **no es un lote listo** | Igual: descarta el lote y re-extrae. El directorio incompleto queda para auditoría |
| Un archivo alterado o truncado después de escrito | La validación detecta filas o SHA-256 distintos | El lote pasa a `DESCARTADO` con su motivo; el checkpoint no se mueve y la ventana se vuelve a pedir |
| Entre marcar `LISTO` y mover el checkpoint (`ctl.entre_lote_y_checkpoint`) | Nada: es una sola transacción | Marca ambos |

Se admiten relecturas, porque una ventana puede extraerse más de una vez. Las versiones repetidas se resuelven en el ETL
por `version`. Lo que nunca ocurre es una pérdida silenciosa: el checkpoint solo avanza sobre lotes completos y
validados.

## 4. Corte entre la carga inicial y la incremental (E2-4)

| | Carga inicial | Incremental |
|---|---|---|
| Ventana | `(0, corte₀]`: todas las citas | `(corteₙ₋₁, corteₙ]` |
| Mecanismo | El mismo: `registrar_corte()` + JDBC por rango de `change_seq` | El mismo |
| Escrituras | Pausa de milisegundos (el bloqueo del corte); no hace falta detener la API | Igual |

- **El punto de corte entre ambas es `corte₀`.** Queda guardado en el manifiesto del lote inicial, en
  `ctl.lote.hasta_seq` y en el checkpoint.
- **Por qué no hay huecos:** el primer incremental empieza exactamente en `corte₀`, y la regla de ventanas contiguas lo
  exige.
- **Registros que aparecen en ambas cargas:** una cita leída en la inicial y modificada después vuelve a aparecer en
  un incremental con una `version` mayor. El ETL conserva la mayor, así que el resultado es el mismo sin importar el
  orden.
- **La carga inicial se hace una sola vez.** Una segunda se rechaza; para rehacer un periodo se usa el reproceso
  (Etapa 9).

## Verificación en el entorno real

Primera ejecución de `scripts/etapa2/carga-inicial.sh`:

```
extraccion: lote 1 (inicial) ventana (0, 4046] filas {'citas': 4030, 'clinicas': 3, 'profesionales': 11, 'servicios': 12}
extraccion: lote 1 validado; checkpoint en 4046
```

Hay 4030 citas y no 4046 porque los números que consumieron transacciones abortadas, o filas que cambiaron después,
quedan sin usar. Los huecos en `change_seq` no importan; solo importa el orden. Un incremental sin cambios produce un
lote vacío pero válido: ventana `(4046, 4046]`, 0 citas.
