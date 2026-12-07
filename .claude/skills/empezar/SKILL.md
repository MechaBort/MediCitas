---
name: empezar
description: Usar cuando una persona llega nueva a MediCitas, quiere levantar el proyecto desde cero en su máquina, pregunta por dónde empezar o retoma el trabajo después de un tiempo.
---

# Empezar en MediCitas

Lleva a la persona desde el repositorio recién clonado hasta seguir una cita real por todo el sistema. Avanza **un paso
por vez**: di qué va a pasar, corre el comando, muestra el resultado y sigue solo si coincide con lo esperado.

## 1. La idea en un minuto

Cuéntala antes del primer comando:

> Varias clínicas usan MediCitas para agendar (Etapa 1, el **OLTP**). Esa base está hecha para reservar rápido, no para
> sacar estadísticas. La Etapa 2 copia los cambios cada dos horas, los limpia y los ordena en otra base pensada para
> analizar (el **warehouse**). Los tableros leen de ahí, y cada clínica ve solo lo suyo.

Recorrido: API → PostgreSQL → lote crudo → Spark → warehouse en Parquet → vistas `bi` → Superset. Airflow lo dispara en
orden. Los diagramas están en `docs/etapa2/arquitectura.md`.

## 2. Requisitos

```bash
docker compose version
docker info --format '{{.NCPU}} CPU, {{.MemTotal}} bytes'
docker ps --format '{{.Names}}  {{.Ports}}'
```

- Docker con Compose y **6 GiB de RAM o más** para Docker. La primera vez descarga entre 5 y 6 GB.
- Libres los puertos 3000, 5432, 8080, 8081 y 8088. Si otro proyecto los usa, preguntar antes de detenerlo.
- En Windows, usar Git Bash: los scripts son de bash.

Node y Python no hacen falta: todo corre en contenedores.

## 3. Levantar

```bash
cp -n .env.example .env
docker compose up --build -d
docker compose ps -a
```

**Esperado:** los servicios en `healthy`, y cinco en `Exited (0)`, que son tareas de una sola vez: `db-migrate`,
`volume-init`, `olap-init`, `airflow-init` y `superset-init`. Superset es el último en estar listo.

## 4. Comprobar y cargar datos

```bash
scripts/etapa2/humo.sh       # ¿las piezas hablan entre sí?
scripts/etapa2/control.sh    # unos 10 minutos: carga los datos con el DAG real
```

`control.sh` borra y rehace el warehouse (no las citas del OLTP). En una instalación nueva no hay nada que perder; si ya
tiene datos, preguntar antes.

**Esperado al final:** `OK citas de control (25 del OLTP + 1 de la dimensión tardía) (esperado=26, obtenido=26)`.

## 5. Verlo funcionar

```bash
scripts/etapa2/rastrear.sh CTRL-A 900101
```

Muestra la misma cita en las seis capas. Para interpretarla, usar la skill `rastrear-cita`. Después, abrir:

| Qué | Dónde | Cuenta |
|---|---|---|
| El proceso (DAG `medicitas_etl`) | http://localhost:8081 | `admin` / `admin_dev` |
| El tablero, como una clínica | http://localhost:8088/superset/dashboard/indicadores-citas/ | `analista.sanjose` / `clinica_dev` |

## 6. Qué leer según lo que va a hacer

| Va a… | Leer |
|---|---|
| Entender el proyecto | `docs/etapa2/guia-estudio-etapas-0-4.md` y `docs/etapa2/arquitectura.md` |
| Retomar el trabajo | `docs/etapa2/ESTADO.md` |
| Tocar la copia de datos | `docs/etapa2/extraccion.md` y `docs/etapa2/cambios-oltp.md` |
| Tocar transformaciones o el modelo | `docs/etapa2/modelo-dimensional.md`, `transformacion.md` y `scd2.md` |
| Tocar la publicación o el DAG | `docs/etapa2/publicacion-recuperacion.md` y `dag.md` |
| Tocar indicadores o tableros | `docs/etapa2/indicadores.md` y `seguridad.md` |
| Tocar la API o la base de la Etapa 1 | `docs/diseno.md` y `docs/diseno-base-datos.md` |

## 7. ¿Ya puede trabajar?

Está lista si responde con sus palabras estas cinco preguntas. Si alguna cuesta, usar la skill `explicar`:

1. ¿Por qué no se sacan las estadísticas directo de la base de la API?
2. ¿Cómo sabe el sistema qué citas cambiaron desde la última copia?
3. ¿Por qué cargar dos veces el mismo lote no duplica nada?
4. ¿Qué ve un usuario del tablero si la publicación se cae a la mitad?
5. ¿Qué impide que una clínica vea los datos de otra?

Si un paso no da lo esperado, usar la skill `diagnosticar-etl`. Para el primer cambio, la skill `trabajar-tarea`.
