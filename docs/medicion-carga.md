# Medición de carga de RF7

`tests/load/availability.js` mide la consulta de disponibilidad (RF7) con [k6](https://k6.io), una herramienta de
pruebas de carga que corre en Docker, sin instalar nada. Con la pila arriba:

```bash
docker run --rm -i --network medicitas_default grafana/k6:1.3.0 run - < tests/load/availability.js
```

Durante 30 segundos, 50 usuarios simultáneos consultan sin pausas los espacios de un profesional en un día al azar
de las próximas dos semanas del seed, siempre a través del gateway y con un token real. Se mide cuántas consultas
por segundo se atienden y el **p95**, el tiempo dentro del cual responde el 95 % de las consultas. `cache_hits` es
el porcentaje de respuestas que salieron de la caché de Redis (header `X-MediCitas-Cache: hit`).

Para medir con varias copias de `agenda`, como las que agrega el HPA en Kubernetes, se levantan antes con
`docker compose up -d --scale agenda=3 --wait` y `docker compose restart gateway`, para que el gateway las vea a todas.

Resultados del 2026-11-11, sin errores en ninguna medición:

| Copias de `agenda` | Caché de RF7 | Consultas por segundo | p95 | CPU de PostgreSQL | Aciertos de la caché |
|---|---|---|---|---|---|
| 1 | No | ~716 | 111 ms | ~270 % | — |
| 1 | Sí | ~963 | 81 ms | ~190 % | 100 % |
| 3 | No | ~1 714 | 46 ms | ~820 % | — |
| 3 | Sí | ~2 415 | 37 ms | ~560 % | 99,9 % |

Lo que muestran:

- **La caché reduce a la mitad el trabajo de la base por consulta.** Con 3 copias, la base atendió un 41 % más de
  consultas usando un 30 % menos de CPU. Lo que sigue llegando a la base en cada consulta es la identidad del token
  y la validación del profesional y el servicio, que son búsquedas por índice.
- **El límite de cada copia es su CPU.** Cada copia de `agenda` usó ~105–115 % en todas las mediciones: el núcleo
  completo que aprovecha un proceso de Node. Por eso la capacidad crece con más copias, y la caché es lo que evita
  que la base se sature al agregarlas.
- **El porcentaje de aciertos es alto porque la prueba es pequeña:** 14 pares de profesional y día, consultados
  durante 30 segundos, menos que lo que dura una copia (60 s). Con más agendas distintas habría más cálculos en la
  base.

Todo corre en la misma máquina (16 hilos, Docker Desktop), incluso k6. Las cifras solo sirven para comparar entre
sí mediciones hechas en la misma máquina.
