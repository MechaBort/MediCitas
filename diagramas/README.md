# Diagramas

Fuentes editables de todos los diagramas del proyecto, hechas en draw.io (la arquitectura de la Etapa 2, también en
Excalidraw). Las imágenes están en `png/` y se muestran
en [`docs/diagramas.md`](../docs/diagramas.md) (Etapa 1) y en
[`docs/etapa2/arquitectura.md`](../docs/etapa2/arquitectura.md) (Etapa 2).

| Archivo | Páginas |
|---|---|
| `etapa1-arquitectura.drawio` | Lógica · Física – Docker Compose · Física – Kubernetes |
| `etapa1-datos.drawio` | Modelo lógico · Modelo físico – admin (1) · admin (2) · agenda · clinical |
| `etapa2-arquitectura.drawio` | Lógica · Física – Docker Compose |
| `etapa2-arquitectura.excalidraw` | Las mismas dos vistas, en formato Excalidraw (el que nombra el enunciado). Se abre en <https://excalidraw.com> con *Open*. Si cambia el `.drawio`, hay que actualizarlo también |
| `etapa2-modelo-dimensional.drawio` | Lógico · Físico (tablas `wh.*`) |
| `etapa2-publicacion.drawio` | Lógico – Estados (`ctl.publicacion` y `publicacion_particion`) · Físico – Carpetas y metastore (Etapa 8) |
| `etapa2-dag.drawio` | Lógico – Tareas · Físico – Contenedores (Etapa 9) |

## Convención

- **Lógico:** qué hay y cómo se relaciona. Cada caja lleva solo su nombre: sin tecnologías, rutas, SQL, puertos,
  contenedores, réplicas ni tipos.
- **Físico:** dónde y cómo corre o se guarda. Lleva contenedores, redes, puertos, volúmenes y réplicas, o las tablas
  reales con sus tipos, llaves, restricciones e índices.
- Cada página tiene título, fecha y leyenda, y usa un color por capa. Las flechas son ortogonales y van numeradas
  cuando muestran un recorrido.

## Editar y exportar

1. Abrir el `.drawio` en <https://app.diagrams.net> o con la extensión *Draw.io Integration* de VS Code.
2. Exportar las imágenes. Solo hace falta Docker:

   ```bash
   diagramas/exportar.sh                          # todas las páginas de todos los archivos
   diagramas/exportar.sh etapa1-datos.drawio      # solo un archivo
   ```

   Cada página queda en `png/<archivo>-<página>.png`.
3. Revisar la PNG y versionar las dos cosas: el `.drawio` y la PNG.
