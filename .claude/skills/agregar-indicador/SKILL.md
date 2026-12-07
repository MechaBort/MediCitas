---
name: agregar-indicador
description: Usar cuando se pide un indicador, una métrica o un gráfico nuevo en el tablero de MediCitas, o cambiar la fórmula de uno existente.
---

# Agregar un indicador

Un indicador pasa por cinco lugares que deben dar **el mismo número**: la cuenta a mano, la prueba, la consulta SQL, la
métrica de Superset y la documentación. El ejemplo completo es `ausentismo`: buscarlo en cada archivo y copiar su forma.

## 1. Definirlo

Acordar con la persona la fórmula, qué estados cuentan y qué pasa si el denominador es 0 (aquí siempre es `NULL`, "sin
datos", nunca 0).

¿Alcanza con las columnas de `olap/medicitas_olap/sql/bi/v_citas.sql`? **Si falta una, detenerse y avisar:** ya no es solo
un indicador, hay que cambiar extracción, modelo y transformación.

## 2. La cuenta a mano y la prueba

1. En `docs/etapa2/datos-control.md`, calcular el valor para cada clínica, mes y desglose, desde la tabla de citas. **Sin
   usar el código**: si los dos caminos coinciden, la prueba vale.
2. Pasar los valores a `olap/datos/control/esperados.yaml`, como fracción (`"1/4"`).
3. En `olap/tests/integracion/test_conciliacion.py`, sumar el nombre a `TASAS`. En `olap/tests/unit/test_indicadores.py`,
   agregar la fórmula a `test_formulas_con_denominador_nulo`.
4. Verlas fallar. Otro integrante revisa la cuenta.

## 3. La consulta

- Crear `olap/medicitas_olap/sql/indicadores/<nombre>.sql` desde `ausentismo.sql`. Conservar los cuatro parámetros y
  `mes_atencion BETWEEN :desde AND :hasta`: es lo que permite leer solo esos meses.
- Agregar el nombre a `NOMBRES` en `olap/medicitas_olap/indicadores.py`.

```bash
docker compose --profile test run --build --rm olap-tests -q \
    tests/unit/test_indicadores.py tests/integracion/test_conciliacion.py
```

Las de conciliación necesitan el conjunto de control cargado (`scripts/etapa2/control.sh`).

## 4. El tablero

En `olap/superset/assets/`:

1. `datasets/Spark_SQL_MediCitas/v_citas.yaml`: la métrica, con **la misma fórmula** del SQL.
2. `charts/<Nombre>.yaml`: el gráfico, copiado de `Tasa_de_ausentismo.yaml`, con un `uuid` nuevo.
3. `dashboards/indicadores-citas.yaml`: su lugar en el tablero, con un `chartId` que no se repita.
4. `olap/tests/integracion/test_superset_dashboard.py`: sumarlo a los gráficos que se concilian.

```bash
docker compose up -d --build superset superset-init
```

Abrir el tablero con `analista.ctrl_a` y comparar con la cuenta a mano. Si se cambió algo que **ya existía** y no se
nota, comprobarlo en una instalación limpia con otro `COMPOSE_PROJECT_NAME`.

## 5. Cerrar

Actualizar `docs/etapa2/indicadores.md` (fórmula, qué significa y cuándo da `NULL`) y seguir con la skill
`trabajar-tarea` desde el paso 3.
