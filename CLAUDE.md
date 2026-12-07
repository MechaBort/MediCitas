# CLAUDE.md

Guía para trabajar en este repositorio con Claude Code u otro asistente de IA. Sirve igual para una persona que llega
nueva al proyecto. Se mantiene al día junto con [`docs/etapa2/ESTADO.md`](docs/etapa2/ESTADO.md), que es la fuente del
estado real del trabajo.

## Qué es MediCitas

Proyecto del curso Bases de Datos II (TEC), en dos partes:

- **Etapa 1 (OLTP), entregada** (tag `etapa1`): sistema de citas médicas para varias clínicas.
  - Tres servicios Node 24 + Express 5 (`admin`, `agenda` y `clinical`) detrás de un gateway Nginx.
  - Keycloak emite los tokens y Redis guarda la caché de disponibilidad (RF7).
  - Una sola base PostgreSQL 18, con un schema por servicio. El tenant es la columna `clinic_id`, no el schema.
  - Corre en Docker Compose y en Kubernetes (minikube con CloudNativePG).
- **Etapa 2 (OLAP), construida y en cierre de entrega:** plataforma analítica sobre los datos del OLTP, en `olap/`. Usa extracción por lotes,
  Spark, Hive Metastore, Spark Thrift Server, Airflow y Superset. El avance por etapa está en `docs/etapa2/ESTADO.md`.

## Orden de lectura al empezar

1. Este archivo. Si es la primera vez en el proyecto, seguir después la skill `/empezar`
   ([`.claude/README.md`](.claude/README.md)).
2. [`docs/etapa2/ESTADO.md`](docs/etapa2/ESTADO.md) completo: qué está hecho, desviaciones, pendientes y problemas
   conocidos.
3. [`PLAN-ETAPA2.md`](PLAN-ETAPA2.md): el protocolo de ejecución (al inicio), las decisiones de arquitectura, las
   restricciones globales y la etapa que toca.
4. Para entender la Etapa 1: [`docs/diseno.md`](docs/diseno.md), que es la entrada al diseño, y
   [`docs/diagramas.md`](docs/diagramas.md).
5. El código de la parte que se va a tocar y sus pruebas.

Si el plan, `ESTADO.md` y el código no coinciden sobre algo ya construido, manda el código y después `ESTADO.md`.

## Protocolo de trabajo

- **Una tarea por vez,** y solo con la orden explícita del responsable. Al terminarla, detenerse.
- **Una rama por tarea,** que sale de `main` actualizado: `etapa2/NN-nombre-corto` para las etapas del plan y
  `etapa2/docs-…` para correcciones de documentación. La IA puede crear la rama.
- **La IA no ejecuta `git commit`, `git push` ni `git tag`.** Propone el mensaje y el responsable hace el commit
  desde su cuenta, porque la autoría cuenta en la evaluación.
- **Commits convencionales en español:** `feat(olap): …`, `docs(etapa2): …`, `fix: …`.
- **Nunca se pone a la IA como coautora** (`Co-Authored-By`) en commits ni PR. Sí se puede poner a otro
  integrante del grupo que trabajó en la pieza.
- **PR siempre con `-R Sebas0718/MediCitas-OLAP`.** El repo es un fork, y sin esa opción GitHub propone el repo del
  grupo de la Etapa 1. Se integran con `--merge`, no con *squash*.
- **Cierre en cinco partes** al terminar cada tarea:
  1. qué se hizo, con los resultados reales de las pruebas;
  2. qué aprender para la defensa;
  3. las decisiones tomadas y las que quedan pendientes;
  4. qué sigue;
  5. el mensaje de commit.
- **Idioma:** todo en español (documentación, comentarios, mensajes y respuestas), en lenguaje claro.

## Mapa del repositorio

| Ruta | Qué hay |
|---|---|
| `services/admin`, `services/agenda`, `services/clinical` | Los tres servicios Node de la Etapa 1 |
| `packages/common` | Código compartido: transacciones y roles (`db.js`), autenticación (`auth.js`) y errores (`errors.js`) |
| `gateway/nginx.conf` | El gateway: enruta cada prefijo a su servicio |
| `keycloak/medicitas-realm.json` | El realm que Keycloak importa al arrancar |
| `db/init/00-init.sh`, `db/sql/` | La base: roles, esquema, permisos, catálogos, datos de demostración, comentarios y el contrato `olap` de la Etapa 2 (`06-etapa2-olap.sql`) |
| `db/tools/` | Generador del diccionario de datos |
| `tests/` | Pruebas de integración de la Etapa 1, la prueba de carga (k6) y las herramientas de la matriz y la colección |
| `requests/medicitas.http` | Colección de peticiones que recorre todas las rutas |
| `k8s/` | Manifiestos y scripts de Kubernetes |
| `olap/` | Etapa 2: `compose.olap.yaml`, imágenes, configuración, el paquete `medicitas_olap`, los DAGs y las pruebas pytest |
| `scripts/etapa2/` | Scripts de operación de la Etapa 2 |
| `diagramas/` | Fuentes draw.io de todos los diagramas, sus PNG y el script que las exporta |
| `docs/` | Documentación de la Etapa 1; el índice está en el README |
| `docs/etapa2/` | Documentación de la Etapa 2; el índice está en `docs/etapa2/README.md` |
| `.claude/` | Guías paso a paso (*skills*), el agente revisor y los permisos del asistente; el índice está en `.claude/README.md` |

## Comandos

```bash
cp .env.example .env                               # una sola vez
docker compose up --build -d                       # OLTP + capa analítica (compose incluye olap/compose.olap.yaml)
docker compose down -v                             # apagar y borrar los volúmenes (la base se recrea desde db/)

# Etapa 1
npm run test:unit                                  # pruebas unitarias, sin servicios
docker compose --profile test run --rm tests       # suite completa de la Etapa 1 dentro de Compose
node tests/tools/matriz-cobertura.mjs --write      # regenera la matriz de docs/informe-pruebas.md
node tests/tools/correr-coleccion.mjs              # ejecuta la colección y compara cada código esperado
./db/tools/generar-diccionario.sh                  # regenera docs/diccionario-datos.md desde la base
./k8s/deploy.sh && ./k8s/run-tests.sh              # Kubernetes (ver docs/kubernetes.md)

# Etapa 2
scripts/etapa2/humo.sh                             # prueba de humo de la capa analítica
scripts/etapa2/pruebas.sh                          # pytest completo; actualiza la matriz de trazabilidad
scripts/etapa2/regresion-etapa1.sh                 # suite de la Etapa 1 en un proyecto aislado
scripts/etapa2/carga-inicial.sh                    # carga inicial real: extraer, validar, transformar y publicar
docker compose exec airflow-scheduler python -m medicitas_olap transformar   # lotes pendientes → staging
docker compose exec airflow-scheduler python -m medicitas_olap validar-staging   # revisa el staging → PREPARADA
docker compose exec airflow-scheduler python -m medicitas_olap publicar      # staging → warehouse, con compuerta
docker compose exec airflow-scheduler python -m medicitas_olap recuperar     # completa o revierte una caída
scripts/etapa2/reinicio-ca1.sh                     # el bloqueo de bi sobrevive a reiniciar metastore y Thrift
scripts/etapa2/ejecutar-dag.sh ['{"modo": "inicial"}']   # dispara el DAG medicitas_etl por la API REST y espera
scripts/etapa2/control.sh                          # conjunto de control con el DAG (reinicia wh, bi y ctl; no el OLTP)
scripts/etapa2/rastrear.sh CTRL-A 900101           # recorrido de una cita: OLTP, lotes, cuarentena, hecho, SCD2 y bi
docker compose exec airflow-scheduler python -m medicitas_olap inyectar DIR  # lote a mano desde <entidad>.jsonl
docker compose exec -T airflow-scheduler python -m medicitas_olap diccionario > docs/etapa2/diccionario-warehouse.md
                                                   # regenera el diccionario del warehouse desde el catálogo
scripts/etapa2/limpiar.sh                          # borra todos los volúmenes de la Etapa 2

# Diagramas
diagramas/exportar.sh                              # regenera todas las PNG desde los .drawio (usa Docker)
```

## Reglas que no se rompen

- **Nada de PII** en la capa analítica.
- **Transformaciones en Spark:** nada de pandas ni de bucles Python por fila.
- **Zona horaria:** UTC en las sesiones, y la fecha local de cada clínica con `from_utc_timestamp`.
- **Rutas:** las mismas en todos los contenedores, con `file:` explícito. Nunca usar `MSCK REPAIR`.
- **Archivos protegidos:** no tocar `k8s/` ni `db/init/00-init.sh`.
- **Versiones** de imágenes y paquetes fijadas por tag exacto, nunca `latest`.
- **La base garantiza las reglas** (restricciones, FKs compuestas, triggers) y la API solo traduce sus errores. Una
  regla de negocio nueva se pone primero en PostgreSQL.
- **Pruebas primero:** se escriben, se ven fallar y después se implementa.

## Convenciones de documentación

Salen de la corrección de la Etapa 1, donde se perdieron puntos en documentación y en diagramas.

- **Diagramas solo en draw.io.** No se usa Mermaid ni ASCII para diagramas. La única copia en otro formato es
  `diagramas/etapa2-arquitectura.excalidraw`, porque el enunciado nombra ese archivo. La fuente editable es el `.drawio` de
  `diagramas/`, y la imagen que se muestra en los documentos es su PNG en `diagramas/png/`.
- **Cada diagrama se separa en lógico y físico.**
  - *Lógico:* qué componentes o entidades hay y cómo se relacionan. Cada caja lleva solo su nombre: sin tecnologías,
    rutas, SQL, puertos, contenedores, réplicas ni tipos.
  - *Físico:* dónde y cómo corre o se guarda: contenedores, redes, puertos, volúmenes y réplicas, o tablas reales
    con tipos, llaves, restricciones e índices.
- **Completos y con poco texto:** la arquitectura muestra todas las piezas (también el gateway), y las explicaciones van
  en el documento, no dentro de las cajas.
- **Estilo:** título y fecha en cada página, leyenda, un color por capa, flechas ortogonales numeradas cuando hay un
  recorrido, y sin cruces innecesarios.
- **Después de editar un `.drawio`,** volver a exportar con `diagramas/exportar.sh` y revisar la PNG. Se versionan las
  dos cosas.
- **El README es corto:** describe el proyecto, cómo levantarlo, los usuarios de prueba y las pruebas, y enlaza al
  detalle. El detalle va en `docs/`:
  - el diseño de la base, en [`docs/diseno-base-datos.md`](docs/diseno-base-datos.md);
  - la autenticación, en [`docs/autenticacion.md`](docs/autenticacion.md);
  - el contrato de la API, en [`docs/api.md`](docs/api.md);
  - el despliegue en Kubernetes, en [`docs/kubernetes.md`](docs/kubernetes.md);
  - las mediciones de carga, en [`docs/medicion-carga.md`](docs/medicion-carga.md).
- **Las cifras se regeneran, no se escriben a mano:** conteos de pruebas, la matriz de cobertura y el diccionario de
  datos. Si un documento cita un número, debe coincidir con la última corrida.
- **Cada prueba lleva un docstring** (pytest) o un nombre que empieza con los requisitos que cubre (Node: `"RF9, I5:
  …"`). De ahí salen las matrices.
- **Al mover o renombrar una sección,** buscar los enlaces que apuntaban a ella (`grep -rn` en `*.md` y en los
  comentarios del código) y actualizarlos.
