# MediCitas

MediCitas es una plataforma SaaS para gestionar las citas médicas de muchas clínicas a la vez (multi-tenant): agenda de
los profesionales, reservas, pacientes, notas clínicas y una bitácora de auditoría. Los datos de cada clínica quedan
aislados de los de las demás, y ese aislamiento lo garantiza la propia base de datos.

Este README explica cómo levantar y probar el sistema. El diseño y el detalle están en `docs/` (ver
[Documentación](#documentación)).

**¿Es la primera vez en el proyecto?** La guía [empezar](.claude/skills/empezar/SKILL.md) lleva paso a paso desde el
repositorio recién clonado hasta seguir una cita por todo el sistema. Con Claude Code, basta con escribir `/empezar`.

## Etapa 2: plataforma analítica OLAP

Sobre este mismo sistema se construye una capa analítica por lotes: **Airflow 3.4**, **PySpark 3.5.7**, **Hive Metastore 3.1.3**, **Spark Thrift Server** y **Apache Superset 6.1.0**, todo en el mismo `docker compose up --build -d` (sin depender de clics en consolas). La versión entregada de la Etapa 1 corresponde al tag `etapa1` (`4117bf9`).

- **Recursos medidos:** ~3 GiB de RAM en reposo y ~5–6 GiB durante un job Spark (probado en 12 núcleos / 8 GiB asignados a Docker; mínimo recomendado 6 GiB de RAM para Docker). Ver [docs/etapa2/evidencias/recursos.txt](docs/etapa2/evidencias/recursos.txt).
- **Arranque único:**
  ```bash
  cp .env.example .env
  docker compose up --build -d
  ```
- **URLs y cuentas (valores de `.env.example`, solo desarrollo):**
  | Servicio | URL | Cuentas |
  |---|---|---|
  | Apache Airflow | http://localhost:8081 | `admin` / `admin_dev` (solo evaluador; el DAG arranca pausado) |
  | Apache Superset | http://localhost:8088 | `admin` / `admin_dev` (solo evaluador); cuentas restringidas por clínica con RLS: `analista.sanjose`, `analista.cartago`, `analista.bogota`, `analista.ctrl_a`, `analista.ctrl_b`, `analista.ctrl_c` (contraseña `clinica_dev`) |
- **Comandos principales:**
  ```bash
  scripts/etapa2/control.sh          # carga conjunto de control con el DAG real (4 fases)
  scripts/etapa2/carga-inicial.sh    # carga inicial real desde el OLTP
  scripts/etapa2/ejecutar-dag.sh     # dispara el DAG medicitas_etl por la API REST v2
  scripts/etapa2/probar.sh           # suite completa de aceptación CA1–CA8 + regresión Etapa 1
  scripts/etapa2/rendimiento.sh      # experimento reproducible de poda de particiones (wh_perf)
  scripts/etapa2/rastrear.sh CTRL-A 900101  # traza una cita: OLTP → lote → hecho → SCD2 → bi
  scripts/etapa2/limpiar.sh          # down -v de la pila (reinicio limpio)
  ```
- **Documentación y entregables de la Etapa 2:**
  - Índice completo (§7.2): [docs/etapa2/README.md](docs/etapa2/README.md)
  - Estado y traspaso: [docs/etapa2/ESTADO.md](docs/etapa2/ESTADO.md) · Plan: [PLAN-ETAPA2.md](PLAN-ETAPA2.md)
  - Enlace al video (≤ 10 min): [LINK_VIDEO.md](LINK_VIDEO.md)
  - Código OLAP: [olap/README.md](olap/README.md) · Scripts: [scripts/etapa2/README.md](scripts/etapa2/README.md)

## Documentación

| Documento | Qué contiene |
|---|---|
| [docs/diseno.md](docs/diseno.md) | El **documento de diseño**, la entrada a todo lo demás: la arquitectura, el modelo entidad-relación, la comparación de multi-tenancy y la decisión de aislamiento con sus trade-offs |
| [docs/diagramas.md](docs/diagramas.md) | Los diagramas, hechos en draw.io: arquitectura lógica y física (Docker Compose y Kubernetes), y modelo lógico y físico de la base de datos |
| [docs/diseno-base-datos.md](docs/diseno-base-datos.md) | El diseño de la base de datos: convenciones, cada tabla, índices justificados con `EXPLAIN ANALYZE`, multi-tenancy, normalización, concurrencia y roles de base |
| [docs/diccionario-datos.md](docs/diccionario-datos.md) | El diccionario de datos, generado desde la base con `./db/tools/generar-diccionario.sh` (con la pila levantada); las descripciones están en `db/sql/05-comments.sql` |
| [docs/api.md](docs/api.md) | El contrato de la API: cada ruta con su entrada, su salida y sus códigos de respuesta |
| [docs/autenticacion.md](docs/autenticacion.md) | Keycloak y los tokens: qué se valida, cómo se asocia el usuario con su clínica, roles y permisos |
| [docs/informe-pruebas.md](docs/informe-pruebas.md) | El **informe de pruebas**: qué prueba cubre cada requisito funcional y cada invariante, el resultado de la suite y las mediciones |
| [docs/medicion-carga.md](docs/medicion-carga.md) | La medición de carga de RF7 con k6, con y sin la caché de Redis |
| [docs/kubernetes.md](docs/kubernetes.md) | El despliegue en Kubernetes (minikube): pasos, pruebas dentro del clúster, HPA y failover |
| [docs/diseno-servicios.md](docs/diseno-servicios.md) | El porqué de cada decisión: servicios, gateway, identidad, schemas, escala, Kubernetes, caché, pruebas y el módulo del §9 |
| [docs/comparacion-arquitecturas.md](docs/comparacion-arquitecturas.md) | Las tres arquitecturas que se compararon y el diseño de la caché de disponibilidad |
| [docs/guia-de-estudio.md](docs/guia-de-estudio.md) | La guía de estudio de la Etapa 1, con experimentos y preguntas de autoevaluación |
| [requests/medicitas.http](requests/medicitas.http) | La colección de peticiones, que recorre todas las rutas en orden |
| [Uso_de_IA.md](Uso_de_IA.md) | La declaración de uso de inteligencia artificial |
| [LINK_VIDEO.md](LINK_VIDEO.md) | Los enlaces a los videos de la Etapa 1 y de la Etapa 2 |
| [CLAUDE.md](CLAUDE.md) | El contexto y las reglas del proyecto para los asistentes de IA (Claude Code) |
| [.claude/](.claude/README.md) | Las guías paso a paso para trabajar en el proyecto, con o sin IA: levantarlo, entenderlo, probarlo, diagnosticarlo y cambiarlo |

## Cómo levantar el proyecto

```bash
cp .env.example .env
docker compose up --build
```

| Servicio | URL | Notas |
|---|---|---|
| API (gateway) | http://localhost:3000/health | Nginx: la única entrada de la API. Reparte cada ruta, según su prefijo, a uno de los tres servicios Node 24 + Express 5 (`admin`, `agenda` y `clinical`), que no publican puertos. El header `X-MediCitas-Service` de cada respuesta dice qué servicio contestó |
| Keycloak | http://localhost:8080 | Consola con `KEYCLOAK_ADMIN_USER` / `KEYCLOAK_ADMIN_PASSWORD` del `.env`; el realm `medicitas` se importa solo desde `keycloak/medicitas-realm.json` |
| PostgreSQL | `localhost:5432`, base `medicitas` | Esquema, permisos, catálogos y datos de demostración se cargan solos desde `db/` |
| Redis | solo dentro de la red de Compose | Caché de disponibilidad, sin persistencia. Inspeccionar con `docker compose exec redis redis-cli` |

La base y el realm se inicializan solo cuando el volumen de datos está vacío. Después de cambiar algo en
`db/sql/` o en `keycloak/`, recrear desde cero con `docker compose down -v`.

El gateway busca la dirección de cada servicio una sola vez, al arrancar. Si se recrea solo un servicio (por
ejemplo con `docker compose up --build agenda`) y sus rutas responden 503, reiniciar el gateway con
`docker compose restart gateway`. Una pila que todavía tenga el contenedor viejo
`medicitas-app-1` necesita `docker compose up --build --remove-orphans`.

### En Kubernetes (minikube)

El mismo sistema se despliega en Kubernetes con un solo comando. Usa el mismo `.env` y los mismos archivos de
`db/`, y **no corre a la vez que Compose**.

```bash
cp .env.example .env              # si todavía no existe
minikube start --cpus=6 --memory=8192
./k8s/deploy.sh
kubectl -n medicitas port-forward svc/gateway 3000:3000    # en otra terminal
kubectl -n medicitas port-forward svc/keycloak 8080:8080   # en otra terminal
```

Qué despliega cada paso, cómo correr la suite dentro del clúster (`./k8s/run-tests.sh`), la prueba de carga con el
HPA (`./k8s/load-test.sh`) y la del failover de la base (`./k8s/failover-test.sh`) está en
[docs/kubernetes.md](docs/kubernetes.md).

### Usuarios de prueba

Todos tienen la contraseña `medicitas` (solo para desarrollo). El `sub` del token es el `keycloak_sub` de
la tabla `users`, y de ahí sale la clínica del usuario.

| Usuario | Rol | Clínica | Notas |
|---|---|---|---|
| `plataforma` | platform_admin | — | |
| `admin.sanjose` · `admin.cartago` · `admin.bogota` | clinic_admin | la del nombre | |
| `recepcion.sanjose` · `recepcion.cartago` · `recepcion.bogota` | reception | la del nombre | |
| `laura.mora` · `andres.solis` · `daniela.rojas` · `mariana.quesada` | professional | CR-SJ-001 San José | |
| `carlos.brenes` · `sofia.aguilar` · `javier.calderon` | professional | CR-CA-001 Cartago | |
| `valentina.restrepo` · `santiago.ospina` · `camila.herrera` · `mateo.cardenas` | professional | CO-BO-001 Bogotá (otra zona horaria) | |
| `exrecepcion.sanjose` | reception | CR-SJ-001 | Dado de baja en `users` (`is_active = false`) aunque Keycloak lo deje entrar |
| `sinregistro` | reception | — | Existe en Keycloak pero no en `users`: un token válido sin usuario en el sistema |

Obtener un token (válido 15 minutos):

```bash
curl -s -X POST http://localhost:8080/realms/medicitas/protocol/openid-connect/token \
  -d grant_type=password -d client_id=medicitas-api \
  -d username=recepcion.sanjose -d password=medicitas
```

Cómo se usa el token y qué rutas hay: [docs/autenticacion.md](docs/autenticacion.md) y [docs/api.md](docs/api.md).

### Datos de demostración

`db/sql/04-seed.sql` crea 3 clínicas (dos en Costa Rica y una en Colombia), 11 profesionales, 80 pacientes
por clínica, horarios entre 8 semanas atrás y 4 semanas adelante de la fecha en que se levanta la base, y
unas 4 000 citas en todos los estados, con notas clínicas y bitácora. Es determinista: no usa `random()`,
así que dos personas que levanten el proyecto el mismo día obtienen los mismos datos. Incluye a propósito
4 citas en conflicto con un bloqueo registrado después de reservarlas (RF6) y una reprogramación por clínica (RF10).

## Pruebas

Un solo comando ejecuta las pruebas unitarias y las de integración. Las de integración corren contra la pila real,
entrando por el gateway y con tokens reales de Keycloak. No hace falta preparar datos.

```bash
docker compose --profile test run --rm tests
```

Solo necesita Docker: levanta la pila si no está arriba, y corre las pruebas dentro de un contenedor. Termina con
código 0 si todas pasan.

Con Node 24 instalado, las mismas pruebas corren desde la máquina, con la pila arriba:

```bash
npm ci
npm test                 # todas
npm run test:unit        # solo las unitarias, sin la pila
npm run test:integration # solo las de integración
```

- `API_URL` y `KEYCLOAK_URL` cambian las direcciones (por defecto `http://localhost:3000` y
  `http://localhost:8080`). `TEST_DATABASE_URL` es la conexión directa a la base como `mc_owner` (por defecto
  `postgres://mc_owner:mc_owner_dev@localhost:5432/medicitas`), que algunas pruebas usan solo para preparar datos y
  verificar el resultado; lo que se prueba siempre pasa por la API.
- El nombre de cada prueba empieza con los requisitos e invariantes que cubre, por ejemplo
  `I5: un usuario de otra clínica responde 404…`.
- Las pruebas usan los usuarios fijos del seed y crean clínicas, usuarios, horarios y citas con nombres o fechas
  únicas, sin modificar los del seed. Lo que crean queda en la base y en Keycloak hasta un `docker compose down -v`.
- La prueba de carrera (pregunta rectora) está en `tests/integration/appointments.test.js`: dos recepcionistas, y
  después diez clientes, reservan a la vez el último espacio de un profesional, y siempre se concede exactamente
  una reserva.
- Las pruebas de I7 e I8 están en `tests/integration/availability.test.js` y
  `tests/integration/availability-cache.test.js`. Consultan los espacios de un día, reservan, cancelan o reprograman
  uno de los espacios devueltos, y vuelven a consultar. La siguiente consulta tiene que reflejar el cambio. Las de la
  caché, además, comprueban con el header `X-MediCitas-Cache` que la segunda consulta sale de Redis (`hit`) y que el
  cambio la invalida (`miss`). Exigen que Redis esté arriba.

Qué prueba cubre cada requisito y cada invariante, y el resultado de la suite: [docs/informe-pruebas.md](docs/informe-pruebas.md).

### Medición de carga de RF7

`tests/load/availability.js` mide la consulta de disponibilidad (RF7) con [k6](https://k6.io): 50 usuarios
simultáneos durante 30 segundos, a través del gateway y con un token real. Resultados del 2026-11-11, sin errores en
ninguna medición:

| Copias de `agenda` | Caché de RF7 | Consultas por segundo | p95 | CPU de PostgreSQL | Aciertos de la caché |
|---|---|---|---|---|---|
| 1 | No | ~716 | 111 ms | ~270 % | — |
| 1 | Sí | ~963 | 81 ms | ~190 % | 100 % |
| 3 | No | ~1 714 | 46 ms | ~820 % | — |
| 3 | Sí | ~2 415 | 37 ms | ~560 % | 99,9 % |

Cómo correrla, las condiciones y lo que muestran los resultados: [docs/medicion-carga.md](docs/medicion-carga.md).
