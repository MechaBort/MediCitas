# Scripts de operación de la Etapa 2

Comandos de un solo paso para el evaluador y el equipo. Todos se ejecutan desde la raíz del repositorio con la pila
levantada (`docker compose up --build -d`).

| Script | Qué hace | Etapa |
|---|---|---|
| `humo.sh` | Prueba de humo: Parquet → metastore → consulta en sesión nueva de Thrift → reinicio | 1 |
| `regresion-etapa1.sh` | Suite de la Etapa 1 en un proyecto Compose aislado (CA8) | 2 |
| `pruebas.sh` | Pruebas pytest de la Etapa 2; guarda el JUnit y regenera la matriz de trazabilidad | 3 |
| `carga-inicial.sh` | Extracción inicial y validación del lote crudo | 4 |
| `ejecutar-dag.sh` | Dispara `medicitas_etl` (con `conf` JSON opcional) y espera su estado | 9 |
| `control.sh` | Reinicia la capa analítica y carga el conjunto de control por fases | 10 |
| `rendimiento.sh` | Genera los datos de rendimiento y ejecuta el experimento de optimización | 12 |
| `reinicio-ca1.sh` | Reinicia Thrift, el metastore y Superset y verifica la persistencia (CA1) | 13 |
| `probar.sh` | Comando único: instalación limpia más todas las pruebas y evidencias | 13 |
| `recursos.sh` | Guarda `docker stats` con los recursos medidos | 13 |
| `rastrear.sh` | Sigue una cita desde el OLTP hasta el indicador (apoyo para la defensa) | 10 |
| `beeline.sh` | Abre una sesión SQL contra Spark Thrift Server | 1 |
| `limpiar.sh` | `docker compose down -v`: borra contenedores y volúmenes | 1 |
