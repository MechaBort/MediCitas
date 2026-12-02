# Scripts de operación de la Etapa 2

Comandos de un solo paso para el evaluador y el equipo. Todos se ejecutan desde la raíz del repositorio con la pila
levantada (`docker compose up --build -d`).

| Script | Qué hace | Etapa | Existe |
|---|---|---|---|
| `humo.sh` | Prueba de humo: Parquet → metastore → consulta en sesión nueva de Thrift → reinicio | 1 | sí |
| `regresion-etapa1.sh` | Suite de la Etapa 1 en un proyecto Compose aislado (CA8) | 2 | sí |
| `pruebas.sh` | Pruebas pytest de la Etapa 2; guarda el JUnit y regenera la matriz de trazabilidad | 3 | sí |
| `carga-inicial.sh [incremental]` | Extracción (inicial por defecto) y validación del lote crudo | 4 | sí |
| `ejecutar-dag.sh` | Dispara `medicitas_etl` (con `conf` JSON opcional) y espera su estado | 9 | no |
| `control.sh` | Reinicia la capa analítica y carga el conjunto de control por fases | 10 | no |
| `rendimiento.sh` | Genera los datos de rendimiento y ejecuta el experimento de optimización | 12 | no |
| `reinicio-ca1.sh` | Reinicia Thrift, el metastore y Superset y verifica la persistencia (CA1) | 13 | no |
| `probar.sh` | Comando único: instalación limpia más todas las pruebas y evidencias | 13 | no |
| `recursos.sh` | Guarda `docker stats` con los recursos medidos | 13 | no |
| `rastrear.sh` | Sigue una cita desde el OLTP hasta el indicador (apoyo para la defensa) | 10 | no |
| `beeline.sh` | Abre una sesión SQL contra Spark Thrift Server | 1 | sí |
| `limpiar.sh` | `docker compose down -v`: borra contenedores y volúmenes | 1 | sí |

`lib.sh` reúne funciones comunes (`paso`, `ok`, `falla`, `verificar`, `esperar_sano`, `olap` y `consulta_thrift`); no se ejecuta solo.
