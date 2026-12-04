# Diagramas de MediCitas

Todos los diagramas están hechos en [draw.io](https://app.diagrams.net/). La fuente editable de cada uno es un
`.drawio` en [`diagramas/`](../diagramas/README.md), y las imágenes de este documento salen de ahí con
`diagramas/exportar.sh`.

Cada diagrama se separa en dos vistas:

- **Lógica:** qué componentes o entidades hay y cómo se relacionan. No muestra puertos, contenedores, réplicas ni
  tipos de dato.
- **Física:** dónde y cómo corre o se guarda cada cosa. En la arquitectura, los contenedores, las redes, los puertos,
  los volúmenes y las réplicas. En la base de datos, las tablas reales con sus tipos, llaves, restricciones e índices.

Los diagramas de la capa analítica (Etapa 2) están en [`etapa2/arquitectura.md`](etapa2/arquitectura.md).

## 1. Arquitectura lógica

Qué componentes hay y cómo se comunican. Los números siguen el recorrido de una petición: el cliente pide un token
a Keycloak (1), llama al gateway con ese token (2), y el gateway la envía al servicio según el prefijo de la ruta
(3). El servicio valida el token con las llaves públicas de Keycloak (4) y consulta la base con la identidad del
usuario (5). `agenda` usa además la caché de disponibilidad (6), y `admin` crea los usuarios en Keycloak (7).

![Arquitectura lógica de la Etapa 1](../diagramas/png/etapa1-arquitectura-logica.png)

El `sub` de cada token es el `keycloak_sub` de una fila de `users`. Los ids de los usuarios de prueba están fijados en
`keycloak/medicitas-realm.json` y en `db/sql/04-seed.sql`, así que siempre coinciden.

## 2. Arquitectura física

### 2.1 Docker Compose

Los contenedores de la red `default`, los puertos publicados (solo en `127.0.0.1`), el usuario de base con que se
conecta cada servicio, el volumen de la base y los archivos que se montan al iniciar.

![Arquitectura física en Docker Compose](../diagramas/png/etapa1-arquitectura-fisica-docker-compose.png)

### 2.2 Kubernetes (minikube)

El namespace `medicitas`:

- los Deployments con sus réplicas, más el HPA de `agenda`;
- el clúster de CloudNativePG, con su réplica síncrona;
- los dos Poolers de PgBouncer;
- los Jobs, los Secrets y los ConfigMaps.

El detalle del despliegue está en [kubernetes.md](kubernetes.md).

![Arquitectura física en Kubernetes](../diagramas/png/etapa1-arquitectura-fisica-kubernetes.png)

## 3. Modelo lógico (entidad-relación)

Las 28 entidades, con sus atributos principales y sin tipos, y las relaciones en notación pata de gallo con su verbo.
El color indica el servicio dueño de cada tabla. Para que se pueda leer, no se dibujan:

- la relación `updatedBy → Users`, que tienen casi todas las tablas;
- el `clinicId` de las tablas que pertenecen a una clínica (está explicado en la leyenda).

![Modelo lógico](../diagramas/png/etapa1-datos-modelo-logico.png)

## 4. Modelo físico

Las tablas reales de PostgreSQL por schema: columnas, tipos, nulabilidad, llaves (PK, FK, UK), restricciones CHECK y
EXCLUDE, índices y triggers. Las FKs a tablas de otra página se indican con el nombre de la tabla destino
(`→ schema.tabla`). Las columnas y los tipos salen de `db/sql/01-schema.sql` y `db/sql/06-etapa2-olap.sql`.

El schema `admin` ocupa dos páginas para que se pueda leer.

### 4.1 Schema `admin` (1): clínicas, usuarios, roles y profesionales

![Modelo físico: admin (1)](../diagramas/png/etapa1-datos-modelo-fisico-admin-1.png)

### 4.2 Schema `admin` (2): servicios y especialidades

![Modelo físico: admin (2)](../diagramas/png/etapa1-datos-modelo-fisico-admin-2.png)

### 4.3 Schema `agenda`

![Modelo físico: agenda](../diagramas/png/etapa1-datos-modelo-fisico-agenda.png)

### 4.4 Schema `clinical`

![Modelo físico: clinical](../diagramas/png/etapa1-datos-modelo-fisico-clinical.png)

El porqué de cada tabla, la normalización y las desnormalizaciones están en
[diseno-base-datos.md](diseno-base-datos.md). Qué guarda cada columna está en
[diccionario-datos.md](diccionario-datos.md).
