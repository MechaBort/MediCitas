#!/usr/bin/env bash
# Abre una consola SQL (beeline) contra Spark Thrift Server, para el evaluador. El puerto 10000 no se
# publica en la máquina: se entra por dentro del contenedor.
# Uso: scripts/etapa2/beeline.sh            (interactivo)
#      scripts/etapa2/beeline.sh -e "SHOW DATABASES"
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
export MSYS_NO_PATHCONV=1   # Git Bash: que /opt/spark/bin/beeline no se convierta en una ruta de Windows
exec docker compose exec spark-thrift /opt/spark/bin/beeline -u jdbc:hive2://localhost:10000 -n evaluador "$@"
