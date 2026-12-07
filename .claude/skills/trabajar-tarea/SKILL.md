---
name: trabajar-tarea
description: Usar cuando se va a cambiar algo en MediCitas, sea código, base de datos, tableros o documentación, desde crear la rama hasta proponer el commit.
argument-hint: "[qué hay que hacer]"
---

# Trabajar una tarea

Es el protocolo del equipo (`CLAUDE.md`) en orden. **Quien responde por el cambio debe poder defenderlo sin la IA.**

## 1. Antes de escribir

- Actualizar y crear la rama: `git switch main && git pull --ff-only && git switch -c etapa2/NN-nombre-corto`. Para
  documentación, `etapa2/docs-…`.
- Leer en `docs/etapa2/ESTADO.md` los pendientes, las desviaciones y los problemas conocidos de esa parte.
- Decir en tres líneas qué se va a hacer, qué archivos cambian y cómo se va a comprobar. Si hay más de un camino
  razonable, explicar la diferencia y dejar que la persona decida.

## 2. Hacerlo

Pruebas primero, con la skill `probar`. Antes de seguir, revisar lo que se rompe con más facilidad:

| Si toca… | Cuidar |
|---|---|
| Datos que salen del OLTP | Que no salga ningún dato personal de pacientes |
| Transformaciones | Todo en Spark: ni pandas ni recorrer filas en Python |
| Fechas | UTC por dentro; el mes es el **local de la clínica** |
| Una regla de negocio | Va primero en PostgreSQL; la API traduce el error |
| Tablas del warehouse | `CREATE TABLE IF NOT EXISTS` no altera una que ya existe |
| `ctl` | Es una sola base para `wh` y `wh_perf`: filtrar por entorno |
| Diagramas | Solo draw.io, lógico y físico por separado, y exportar con `diagramas/exportar.sh` |
| `k8s/`, `db/init/00-init.sh` | No se tocan |

## 3. Comprobarlo

Correr lo que indica la skill `probar`, leer el resultado y revisar `git diff`. En cambios grandes, pedirle una segunda
lectura al agente `revisor`.

## 4. Documentarlo

- El documento de `docs/etapa2/` que describe esa parte.
- `docs/etapa2/ESTADO.md`: qué cambió, qué quedó pendiente y qué problema se resolvió.
- `Uso_de_IA.md`, si la IA participó.
- Si se movió o renombró una sección, los enlaces que apuntaban a ella.

## 5. Cerrar

Entregar el cierre con estas cinco partes y **detenerse**:

1. **Qué se hizo**, con los resultados reales de las pruebas.
2. **Qué aprender para la defensa.**
3. **Decisiones**, las tomadas y las pendientes.
4. **Qué sigue.**
5. **Mensaje de commit**, convencional y en español: `feat(olap): …`, `fix: …`, `docs(etapa2): …`.

El commit lo hace la persona desde su cuenta. El PR va con `-R Sebas0718/MediCitas-OLAP`, porque el repositorio es un
fork, y se integra con `--merge`.
