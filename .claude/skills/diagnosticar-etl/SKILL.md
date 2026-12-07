---
name: diagnosticar-etl
description: Usar cuando el DAG de MediCitas falla o no avanza, un contenedor no queda sano, Superset da error o muestra datos viejos, aparece "publicación en curso", EjecucionSolapada o "ya hubo una carga inicial", o hay citas en cuarentena.
---

# Diagnosticar la capa analítica

Primero la causa, después el arreglo. Estos pasos solo leen; borrar o reiniciar se consulta antes con la persona.

## 1. ¿Está todo arriba?

```bash
docker compose ps -a
docker compose logs --tail 50 <servicio>
```

Cinco servicios terminan en `Exited (0)` y está bien: `db-migrate`, `volume-init`, `olap-init`, `airflow-init` y
`superset-init`. Con otro código, el problema está en sus logs.

## 2. ¿Qué tarea falló?

```bash
ctl() { docker compose exec -T olap-db psql -U olap_ctl -d medicitas_ctl -P pager=off -c "$1"; }
ctl "SELECT run_id, modo, estado, inicio, fin FROM ctl.ejecucion ORDER BY inicio DESC LIMIT 5"
ctl "SELECT run_id, tarea, intento, left(detalle, 200) AS detalle FROM ctl.metrica_tarea WHERE estado = 'FALLIDA' ORDER BY inicio DESC LIMIT 5"
```

Las tareas de Spark (`extraer`, `transformar`, `validar_staging`) dejan el error completo en su log de Airflow.

## 3. ¿En qué quedaron los lotes y la publicación?

```bash
ctl "SELECT publicacion_id, estado, lotes, actualizada_en FROM ctl.publicacion ORDER BY publicacion_id DESC LIMIT 3"
ctl "SELECT lote_id, modo, estado, aplicado_en_pub FROM ctl.lote ORDER BY lote_id DESC LIMIT 5"
ctl "SELECT * FROM ctl.checkpoint"
```

| Estado de la publicación | Significa |
|---|---|
| `PREPARANDO`, `PREPARADA` | Todavía no tocó el warehouse |
| `PUBLICANDO` | Está cambiando carpetas; las vistas `bi` están bloqueadas |
| `COMPLETADA` | Terminó bien |
| `REVERTIDA`, `FALLIDA` | Se deshizo o se descartó; sus lotes siguen pendientes |

## Síntomas conocidos

| Síntoma | Causa | Qué hacer |
|---|---|---|
| `MediCitas: publicación en curso (pub N)` | Las vistas se bloquean a propósito mientras se publica | Si hay una corrida activa, esperar. Si murió, `scripts/etapa2/ejecutar-dag.sh`: su primera tarea recupera |
| `EjecucionSolapada` | Otra corrida tiene el candado; la programada sale cada 2 horas | Esperar y repetir |
| `ya hubo una carga inicial` | Se pidió `inicial` con datos cargados | Usar `incremental`. Para rehacer todo, `control.sh` (pedir permiso) |
| `falla_simulada` no hace nada | Falta la variable al levantar | `MEDICITAS_PERMITIR_FALLAS=1 docker compose up -d` |
| El DAG está en cola y no corre | Está pausado | `scripts/etapa2/ejecutar-dag.sh --activar` |
| Superset muestra datos viejos | La caché no se invalidó o no ha corrido el DAG | Mirar la tabla *Última actualización (corte)* del tablero |
| Compose no arranca tras un `git pull` | Al `.env` le faltan variables nuevas | La persona compara su `.env` con `.env.example` |
| 503 en la API tras recrear un servicio | El gateway guardó la dirección vieja | `docker compose restart gateway` |
| `Permission denied` al correr un script | Llegó de Windows sin permiso | `chmod +x <script>` y `git update-index --chmod=+x <script>` |
| Muchas citas en cuarentena | Registros inválidos o dimensiones de otra corrida | La consulta de abajo |

```bash
scripts/etapa2/beeline.sh -e "SELECT * FROM bi.v_calidad" </dev/null
```

Si no está aquí, buscar el mensaje en *Problemas conocidos* de `docs/etapa2/ESTADO.md`. Al resolver uno nuevo, agregarlo
allá: así la siguiente persona no lo repite.
