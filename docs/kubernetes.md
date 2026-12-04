# Despliegue en Kubernetes (minikube)

El mismo sistema se despliega en Kubernetes con un solo comando. Usa el mismo `.env` y los mismos archivos de
`db/`, y **no corre a la vez que Compose**.

```bash
cp .env.example .env              # si todavía no existe
minikube start --cpus=6 --memory=8192
./k8s/deploy.sh
```

Los manifiestos están en `k8s/`, numerados en el orden en que se aplican. Las decisiones están en
[docs/diseno-servicios.md](diseno-servicios.md), sección 7.

| Paso | Qué despliega | Estado |
|---|---|---|
| 1 | PostgreSQL 18 con el operador CloudNativePG (`Cluster`), su inicialización con el mismo `db/init/00-init.sh` de Compose (Job `db-init`) y PgBouncer en modo transacción (`Pooler`) | Hecho |
| 2 | Los servicios `admin`, `agenda` y `clinical`, el gateway, Keycloak y Redis, con las imágenes construidas dentro de minikube y un Secret por componente | Hecho |
| 3 | `metrics-server` y el HPA de `agenda` (entre 2 y 6 copias según la CPU), con un PgBouncer propio para `agenda` | Hecho |
| 4 | Una base secundaria con replicación síncrona y failover automático: si la principal cae, el operador promueve la secundaria. La secundaria no atiende lecturas | Hecho |

Para usar la API desde esta máquina, se abren los puertos en otra terminal. Son los mismos que usa Compose, así que
**no puede estar Compose arriba a la vez**:

```bash
kubectl -n medicitas port-forward svc/gateway 3000:3000
kubectl -n medicitas port-forward svc/keycloak 8080:8080
```

Con eso, los `curl` de este README funcionan igual que en Compose, con el mismo `iss` en los tokens.

Para correr **la misma suite de pruebas dentro del clúster**, contra el gateway de Kubernetes:

```bash
./k8s/run-tests.sh
```

Para ver el **HPA** escalar `agenda` bajo carga: k6 corre `tests/load/availability.js` dentro del clúster y, cada 10 s,
el script muestra la CPU y las copias de `agenda` mientras suben y vuelven a bajar.

```bash
./k8s/load-test.sh                       # 100 usuarios durante 3 minutos
VUS=50 DURATION=2m ./k8s/load-test.sh
kubectl -n medicitas get hpa agenda -w   # en otra terminal, en vivo
```

Los resultados y por qué `agenda` tiene su propio PgBouncer están en
[docs/diseno-servicios.md](diseno-servicios.md), sección 7, "Decisiones del paso 3".

Para ver el **failover** de la base: el script simula la caída de la principal (borra su pod con 1 s de gracia),
mide cuánto tarda el operador en promover la secundaria y cuánto la API y el inicio de sesión en volver, comprueba
que no se perdió ninguna escritura confirmada y corre la suite contra la nueva principal. Usa los puertos 13000 y
18080, así que no choca con Compose.

```bash
./k8s/failover-test.sh                   # SKIP_TESTS=1 para no correr la suite al final
kubectl -n medicitas get cluster medicitas-db   # la principal actual y las instancias listas
```

En las mediciones del 2026-11-12, la promoción tardó ~20 s, se perdieron **cero** escrituras confirmadas, y durante el
corte la API respondió 503 ("la base no está disponible por un momento"), nunca 500. Durante los primeros ~30 s,
algunos inicios de sesión en Keycloak fallan; las sesiones abiertas siguen funcionando. Las decisiones (por qué
síncrona, por qué 503 sin reintentos y por qué no es un respaldo) están en
[docs/diseno-servicios.md](diseno-servicios.md), sección 7, "Decisiones del paso 4".

Para revisar el paso 1:

```bash
kubectl -n medicitas get cluster,pooler,pods
# Entrar a la base por PgBouncer como el usuario de agenda, igual que lo hará el servicio:
kubectl -n medicitas run psql --rm -it --image=postgres:18-alpine --env=PGPASSWORD=<DB_AGENDA_SVC_PASSWORD> -- \
  psql -h medicitas-db-pooler-rw -U mc_agenda_svc -d medicitas
```

`./k8s/deploy.sh` se puede repetir sin romper nada. Como en Compose, la base se inicializa **una sola vez**: para
recrearla después de cambiar algo en `db/`, se borra el namespace con `kubectl delete namespace medicitas` y se vuelve
a desplegar. `minikube delete` borra el clúster entero.

Un `.env` creado antes de la etapa 3 no tiene las contraseñas de los usuarios por servicio. En ese caso
`deploy.sh` dice qué variables faltan, y se copian desde `.env.example`.
