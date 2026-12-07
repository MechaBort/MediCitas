#!/bin/bash
# =============================================================================
# Arranque del Hive Metastore.
#
# El entrypoint de la imagen oficial decide con IS_RESUME si ejecuta "schematool -initSchema", así que
# habría que cambiar la variable entre el primer arranque y los siguientes: con false, un reinicio
# intenta recrear el esquema y el contenedor muere; con true, una instalación limpia nunca lo crea.
# Aquí se pregunta al propio catálogo: si "schematool -info" encuentra el esquema, se reutiliza; si no,
# se crea. Así el mismo contenedor sirve para la instalación limpia y para los reinicios (CA1).
# =============================================================================
set -Eeuo pipefail

: "${HIVE_METASTORE_DB_PASSWORD:?Falta HIVE_METASTORE_DB_PASSWORD}"

# Escapa la contraseña para XML. Sin patsub_replacement, '&' es literal en el reemplazo de bash 5.2+.
shopt -u patsub_replacement 2>/dev/null || true
escapar_xml() {
    local s=$1
    s=${s//&/&amp;}; s=${s//</&lt;}; s=${s//>/&gt;}; s=${s//\"/&quot;}
    printf '%s' "$s"
}
plantilla=$(cat /opt/medicitas/hive-site.xml.tpl)
# La imagen base trae un hive-site.xml de root: se borra (la carpeta es de hive) y se escribe el nuestro.
rm -f "$HIVE_HOME/conf/hive-site.xml"
printf '%s\n' "${plantilla//__HIVE_METASTORE_DB_PASSWORD__/$(escapar_xml "$HIVE_METASTORE_DB_PASSWORD")}" \
    > "$HIVE_HOME/conf/hive-site.xml"

export HIVE_CONF_DIR="$HIVE_HOME/conf"
export HADOOP_CLIENT_OPTS="${HADOOP_CLIENT_OPTS:-} -Xmx${METASTORE_HEAP:-512m}"

if "$HIVE_HOME/bin/schematool" -dbType postgres -info >/dev/null 2>&1; then
    echo "hive-metastore: el esquema del catálogo ya existe; se reutiliza"
else
    echo "hive-metastore: catálogo vacío; se crea el esquema"
    "$HIVE_HOME/bin/schematool" -dbType postgres -initSchema
fi

export METASTORE_PORT="${METASTORE_PORT:-9083}"
exec "$HIVE_HOME/bin/hive" --skiphadoopversion --skiphbasecp --service metastore
