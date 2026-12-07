---
name: rastrear-cita
description: Usar cuando hay que seguir una cita desde la API hasta el tablero, una cita no aparece en Superset o sale con otro estado, o el evaluador pide mostrar el recorrido de un registro.
argument-hint: "[clínica] [cita]"
---

# Rastrear una cita

```bash
scripts/etapa2/rastrear.sh CTRL-A 900101
```

Recibe el código de la clínica (`CR-SJ-001`, `CR-CA-001`, `CO-BO-001`, `CTRL-A`, `CTRL-B` o `CTRL-C`) y el número de la
cita. Solo lee. Las citas `CTRL-*` existen después de correr `scripts/etapa2/control.sh`.

## Cómo leer el resultado

| Sección | Qué es | Qué mirar |
|---|---|---|
| 1. OLTP | La cita en la base de la API | `version` (cuántas veces cambió) y `change_seq` |
| 2. Lotes crudos | Cada copia que se extrajo | `aplicado_en_pub=None`: ese lote todavía no se publicó |
| 3. Cuarentena | Si una copia se rechazó | El `motivo` |
| 4. `wh.fact_cita` | La cita en el warehouse | `version_aplicada` debe ser la mayor copia válida. La ubicación trae el mes (partición) y la versión de la carpeta |
| 5. SCD2 | El profesional **como era al reservar** | `vigente_desde` y `vigente_hasta` contienen la fecha de creación de la cita |
| 6. `bi.v_citas` | Lo que ve Superset | `estado`, `mes_atencion` y los `es_…` en 0 o 1, que son lo que suman los indicadores |

## Dónde se detuvo

| Está en | Falta en | Causa |
|---|---|---|
| 1 | 2 | Aún no se extrae: correr `scripts/etapa2/ejecutar-dag.sh` |
| 2, sin publicar | 4 | La publicación no terminó: skill `diagnosticar-etl` |
| 2 y 3 | 4 | Se rechazó: el motivo está en la 3 |
| 4 | 6 | Las vistas `bi` están bloqueadas: skill `diagnosticar-etl` |
| 6 | Superset | Filtros del tablero, o la cuenta es de otra clínica |
| Solo en 2 a 6 | 1 | Es un lote inyectado a mano (conjunto de control): normal |

## Los casos que mejor explican el sistema

| Cita | Qué demuestra |
|---|---|
| `CTRL-A 900101` | Después de la versión 2 llegó la 1, atrasada. El hecho sigue en la 2: **no retrocede** |
| `CTRL-A 900199` | Llegó con un estado que no existe: está en **cuarentena** y no en el warehouse |
| `CTRL-A 900109` y `900110` | Mismo profesional, antes y después de cambiar de especialidad: **SCD2** |
| `CTRL-A 900150` | Llegó antes que su profesional: **dimensión tardía** |
| `CTRL-B 900201` | 23:30 del 31 de enero en Bogotá, que en UTC ya es febrero: cuenta en **enero** |
