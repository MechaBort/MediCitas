# Lote de anomalías (fase 3 del conjunto de control)

Se inyecta con `python -m medicitas_olap inyectar` después de la fase 2. Cada línea de `citas.jsonl`:

| Línea | Cita | Anomalía | Qué debe pasar | Efecto en los indicadores |
|---|---|---|---|---|
| 1 | 900112 | Duplicado exacto de lo publicado (versión 1, mismo contenido) | Sin cambio | Ninguno |
| 2 | 900101 | Versión atrasada: la versión 1 (reservada) de una cita ya atendida (versión 2) | Obsoleta: no revierte | Ninguno |
| 3 | 900199 | Estado `perdida`, que no existe | Cuarentena `ESTADO_INVALIDO` | Ninguno |
| 4 | 900109 | `CONFLICTO_VERSION`: misma versión que la publicada, solo cambia `actualizada_en` | Una fila en cuarentena `CONFLICTO_VERSION` (la entrante o la publicada, según el hash) | Ninguno: las dos dicen lo mismo de la cita |
