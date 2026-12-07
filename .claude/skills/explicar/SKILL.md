---
name: explicar
description: Usar cuando alguien pide entender cómo o por qué funciona una parte de MediCitas, no conoce un término (OLAP, lote, SCD2, compuerta, RLS), o quiere practicar para la defensa.
argument-hint: "[tema]"
---

# Explicar una parte de MediCitas

La explicación sirve si la persona puede repetirla con sus palabras y mostrarla funcionando.

## Forma de la respuesta

1. **La idea en una frase**, sin términos técnicos.
2. **El problema que resuelve**: qué saldría mal sin eso, con un ejemplo de citas.
3. **Cómo funciona aquí**, en tres a cinco pasos, con el archivo y la línea.
4. **Cómo verlo**: un comando y qué mirar en el resultado.
5. **Qué se descartó y por qué**, tomado del documento de la tabla.
6. **Una pregunta** como la haría el evaluador. Esperar la respuesta y corregirla.

Leer el documento y el código antes de responder. Si el porqué de una decisión no está escrito en el repositorio,
decirlo así: en la defensa, una razón inventada se nota.

## Dónde está cada tema

| Tema | Documento (`docs/etapa2/`) | Código (`olap/medicitas_olap/`) | Cómo verlo |
|---|---|---|---|
| Qué citas cambiaron | `cambios-oltp.md`, `extraccion.md` | `extraccion.py` | `SELECT * FROM ctl.checkpoint` (abajo) |
| Validación y cuarentena | `transformacion.md` | `transformacion/validacion.py` | `rastrear.sh CTRL-A 900199` |
| No duplicar ni retroceder | `transformacion.md` | `transformacion/fusion.py` | `rastrear.sh CTRL-A 900101` |
| Modelo en estrella | `modelo-dimensional.md` | `sql/ddl/` | `beeline.sh -e "SHOW TABLES IN wh"` |
| Historia de un profesional (SCD2) | `scd2.md` | `transformacion/scd2.py` | `rastrear.sh CTRL-A 900109` y `900110` |
| Publicación y caídas | `publicacion-recuperacion.md` | `publicacion.py`, `recuperacion.py` | `SELECT * FROM ctl.publicacion` (abajo) |
| Orquestación | `dag.md` | `../dags/medicitas_etl.py` | Airflow |
| Indicadores | `indicadores.md`, `datos-control.md` | `sql/indicadores/` | El tablero |
| Aislamiento entre clínicas | `seguridad.md` | `../superset/bootstrap_seguridad.py` | Entrar con dos cuentas `analista.*` |
| Rendimiento | `rendimiento.md` | `../bench/experimento.py` | `evidencias/rendimiento/` |

```bash
docker compose exec -T olap-db psql -U olap_ctl -d medicitas_ctl -c "SELECT * FROM ctl.checkpoint"
```

## Glosario

| Término | En palabras simples |
|---|---|
| OLTP / OLAP | La base del día a día (reservar, cancelar) / la base para analizar |
| ETL | Sacar los datos de una base, limpiarlos y cargarlos en otra |
| Lote | Un paquete con los cambios de una copia |
| `change_seq` | Número que sube con cada cambio de una cita. Dice qué hay de nuevo |
| `version` | Cuántas veces cambió **esa** cita. Entre dos copias gana la mayor |
| Punto de control | Hasta qué `change_seq` ya se copió |
| Cuarentena | Donde quedan los registros con errores, con su motivo |
| Hecho / dimensión | Lo que pasó (una cita) / los datos para describirlo (clínica, profesional, fecha) |
| SCD tipo 2 | Guardar la versión vieja de un dato que cambia, con sus fechas, en vez de borrarla |
| Parquet | Archivo que guarda los datos por columnas; se lee rápido para sumar o contar |
| Partición | Una carpeta por mes. Para ver marzo solo se abre la de marzo |
| Metastore | El índice que dice en qué carpeta está cada tabla |
| Compuerta | Las vistas `bi` fallan a propósito mientras se publica, para no mostrar datos a medias |
| Idempotente | Repetirlo da el mismo resultado que hacerlo una vez |
| DAG | La lista de tareas de Airflow con su orden |
| RLS | Regla que le agrega a cada consulta "solo las filas de tu clínica" |
