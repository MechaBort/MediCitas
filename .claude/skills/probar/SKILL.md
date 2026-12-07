---
name: probar
description: Usar cuando hay que correr pruebas en MediCitas, decidir cuáles bastan para un cambio, regenerar la matriz de trazabilidad, o una prueba se salta, no aparece o falla sin razón clara.
---

# Probar MediCitas

Un cambio está listo cuando pasó la prueba que le toca y se leyó el resultado.

## Qué correr

| Situación | Comando | Duración |
|---|---|---|
| Mientras se programa: un archivo o una prueba | `docker compose --profile test run --build --rm olap-tests -q tests/unit/test_indicadores.py` | segundos o minutos |
| Todas las unitarias | `docker compose --profile test run --build --rm olap-tests -q tests/unit` | varios minutos |
| Antes del PR, si cambió algo en `olap/` | `scripts/etapa2/control.sh` y después `scripts/etapa2/pruebas.sh` | ~1 hora |
| Si cambió algo en `db/`, `services/` o `packages/` | `scripts/etapa2/regresion-etapa1.sh` | minutos, en un proyecto aparte |
| Antes de entregar | `scripts/etapa2/probar.sh --limpio` | ~70 minutos |

`probar.sh --limpio` **borra los volúmenes** del proyecto de Compose. Para conservar los datos de la persona, usar otro
nombre de proyecto y detener antes la pila normal, porque usan los mismos puertos:

```bash
docker compose stop
COMPOSE_PROJECT_NAME=mc-pruebas scripts/etapa2/probar.sh --limpio
```

## Pruebas primero

1. Escribir la prueba, con `@pytest.mark.req("E2-x")` y un docstring de una línea: de ahí sale la matriz.
2. Correrla y **verla fallar** por la razón esperada.
3. Implementar lo mínimo.
4. Verla pasar, y correr las del mismo archivo.

Van en `olap/tests/unit/` si no necesitan servicios, y en `olap/tests/integracion/` si los necesitan.

## Errores que ya costaron tiempo

| Síntoma | Causa | Solución |
|---|---|---|
| La prueba nueva no aparece, o el cambio no se nota | Las imágenes **copian** el código | `--build` en las pruebas; `docker compose up -d --build` para Airflow y Superset |
| La matriz perdió casi todas sus filas | `pruebas.sh` con un archivo o un `-k` la regenera solo con eso | Para una parte, usar `olap-tests` como en la tabla. Si ya pasó: `git checkout docs/etapa2/matriz-trazabilidad.md docs/etapa2/evidencias/` |
| La matriz perdió los scripts | `pruebas.sh` solo conoce pytest | `source scripts/etapa2/lib.sh && matriz_trazabilidad resultados-pytest.json resultados-scripts.json` |
| La prueba de la falla simulada se salta | La pila se levantó sin la variable | `MEDICITAS_PERMITIR_FALLAS=1 docker compose up -d` |
| Las de conciliación se saltan | Falta el conjunto de control | `scripts/etapa2/control.sh` |
| `test_bloqueo_persiste_tras_reinicio` se salta | Es lo normal: la corre `reinicio-ca1.sh` | Nada |
| `Logging error … Closing down clientserver connection` al final | Ruido de py4j al cerrar | Nada; leer la línea de resumen |
| Una prueba siempre pasa | Un `except Exception` que se traga el `assert` | Dejar en el `try` solo la llamada que puede fallar |

## Al informar

Copiar la línea de resumen de pytest y nombrar cada prueba saltada con su motivo. Si los documentos citan una cifra,
actualizarla con la de esta corrida.
