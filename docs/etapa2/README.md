# Etapa 2 — Plataforma analítica OLAP de MediCitas

Índice de la documentación de la Etapa 2. Cada documento se completa **en la etapa del plan que lo produce**, no
al final. La columna *Estado* se actualiza al cerrar cada etapa.

- **Para retomar el trabajo (personas o IA), empezar por [`ESTADO.md`](ESTADO.md):** estado por etapa, desviaciones
  respecto al plan, pendientes heredados, problemas conocidos y convenciones del equipo.
- Plan de implementación: [`PLAN-ETAPA2.md`](../../PLAN-ETAPA2.md)
- Explicación sencilla de lo construido hasta la Etapa 4: [`guia-estudio-etapas-0-4.md`](guia-estudio-etapas-0-4.md)
- Versión entregada de la Etapa 1: tag `etapa1` (commit `4117bf9`)

| Documento | Contenido | Etapa | Estado |
|---|---|---|---|
| `ESTADO.md` | Estado real del trabajo y traspaso entre integrantes | todas | Al día (Etapa 14 y correcciones de la revisión) |
| `guia-estudio-etapas-0-4.md` | Guía de estudio de las Etapas 0 a 4 en lenguaje sencillo | 0–4 | Lista |
| `arquitectura.md` | Arquitectura lógica y física en draw.io (`diagramas/etapa2-arquitectura.drawio`) y decisiones de infraestructura | 1, 14 | Listo: diagramas lógico y físico al día con lo construido hasta la Etapa 14 |
| `operacion.md` | Versiones exactas, puertos, recursos medidos y comandos | 1 | Listo (se amplía con los comandos de cada etapa) |
| `cambios-oltp.md` | Qué cambió en el OLTP respecto a la Etapa 1 y por qué | 2 | Listo |
| `extraccion.md` | Contrato de extracción, corte consistente, lotes crudos, manifiesto y punto de control | 4 | Listo |
| `modelo-dimensional.md` | Estrella, grano, medidas, claves, roles de fecha, particionamiento y miembros inferidos | 5 | Listo |
| `diccionario-warehouse.md` | Diccionario generado desde el catálogo | 5 | Generado |
| `transformacion.md` | Validación y cuarentena, normalización, orden total `(version, hash_contenido)`, reconstrucción por partición, conteos y lotes inyectados | 6 | Listo |
| `scd2.md` | Dimensión profesional SCD tipo 2: instante de negocio, vigencias, reasociación y límites | 7 | Listo |
| `publicacion-recuperacion.md` | Compuerta, publicación por particiones, bitácora, recuperación, `meta_carga` y retención (draw.io: `diagramas/etapa2-publicacion.drawio`) | 8 | Listo |
| `dag.md` | Tareas, dependencias, parámetros, reintentos, concurrencia, reproceso y métricas | 9 | Listo |
| `indicadores.md` | Las cuatro fórmulas, qué representan, nulos y limitaciones | 10 | Listo |
| `datos-control.md` | Conjunto de control y derivación a mano de los valores esperados | 10 | Listo (falta la revisión de un segundo integrante, R5) |
| `seguridad.md` | Cuentas de servicio, redes, roles y RLS de Superset, caché y privacidad | 11 | Listo |
| `rendimiento.md` | Experimento de optimización: condiciones, plan, mediciones y limitaciones | 12 | Listo |
| `pruebas.md` | Ficha por prueba: requisitos, preparación, esperado y obtenido | 13 | Listo |
| `matriz-trazabilidad.md` | Matriz requisito–prueba–evidencia, generada desde pytest y las verificaciones en shell de `probar.sh` | 3, 13 | Generada en la última corrida de `probar.sh` |
| `guion-video.md` | Guion del video de 10 minutos como máximo, en el orden del plan, y práctica para la defensa | 14 | Listo (falta grabar el video) |
| `evidencias/` | Reportes de pruebas, logs relevantes y resultados de rendimiento | 1–13 | Listo: humo, recursos, regresiones de la Etapa 1, rendimiento, `ctl`, `junit-olap.xml`, resultados por prueba y el registro de cada verificación en shell (`scripts/`). Sin capturas de Superset (opcionales en el plan) |
