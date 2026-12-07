# `.claude/`: cómo trabajar en MediCitas con un asistente de IA

Aquí está lo que el equipo aprendió construyendo el proyecto, escrito como **guías paso a paso** que lee tanto una
persona como un asistente de IA. Sirve para que alguien nuevo pueda levantar el sistema, entenderlo y cambiarlo sin
depender de quien lo hizo.

## Empezar

Con [Claude Code](https://code.claude.com/docs), desde la raíz del repositorio:

```
claude
/empezar
```

Con otro asistente, pedirle: *"Lee `CLAUDE.md` y sigue `.claude/skills/empezar/SKILL.md`"*. Sin IA, abrir
[ese archivo](skills/empezar/SKILL.md) y seguir los pasos: son comandos normales.

## Qué hay

Una *skill* es una guía que el asistente carga cuando la tarea lo pide, o cuando se escribe su nombre con `/`.

| Quiero… | Skill |
|---|---|
| Levantar el proyecto y saber por dónde empezar | [`/empezar`](skills/empezar/SKILL.md) |
| Entender una parte o practicar la defensa | [`/explicar`](skills/explicar/SKILL.md) |
| Seguir una cita desde la API hasta el tablero | [`/rastrear-cita`](skills/rastrear-cita/SKILL.md) |
| Saber por qué algo falla | [`/diagnosticar-etl`](skills/diagnosticar-etl/SKILL.md) |
| Hacer un cambio, de la rama al commit | [`/trabajar-tarea`](skills/trabajar-tarea/SKILL.md) |
| Saber qué pruebas correr | [`/probar`](skills/probar/SKILL.md) |
| Agregar un indicador al tablero | [`/agregar-indicador`](skills/agregar-indicador/SKILL.md) |

Además:

- [`agents/revisor.md`](agents/revisor.md): un segundo lector que busca errores en un cambio y no modifica nada.
- [`settings.json`](settings.json): qué puede hacer el asistente solo, qué debe preguntar y qué tiene prohibido.

## Dónde vive cada cosa

Cada dato está en un solo lugar, y las skills enlazan en vez de repetir:

| Qué | Dónde |
|---|---|
| Las reglas del proyecto y los comandos | [`CLAUDE.md`](../CLAUDE.md), que Claude Code carga solo |
| Qué está hecho, qué falta y qué problemas hubo | [`docs/etapa2/ESTADO.md`](../docs/etapa2/ESTADO.md) |
| Por qué se diseñó así | [`docs/etapa2/`](../docs/etapa2/README.md) y [`docs/diseno.md`](../docs/diseno.md) |
| Cómo se hace una tarea | Las skills de esta carpeta |
| Qué hizo la IA y qué verificó el equipo | [`Uso_de_IA.md`](../Uso_de_IA.md) |

## Las reglas, y cómo se hacen cumplir

| Regla del equipo | Cómo se aplica |
|---|---|
| Los commits son de las personas | `settings.json` obliga a preguntar antes de `git commit`, `push`, `tag` y los PR |
| La IA no figura como coautora | `attribution` está vacío |
| No se tocan `k8s/` ni `db/init/00-init.sh` | Edición denegada |
| Las contraseñas del `.env` no se leen | Lectura denegada |
| No se borran datos sin avisar | Se pregunta antes de `down`, `limpiar.sh`, `control.sh` y `probar.sh` |

Estos permisos son una ayuda, no una barrera de seguridad: quien trabaja sigue siendo responsable de lo que aprueba.

## Mantenerla

Si una guía no coincide con lo que pasa, **manda el código** y se corrige la guía en el mismo cambio. Los ajustes
personales van en `.claude/settings.local.json`, que git ignora.
