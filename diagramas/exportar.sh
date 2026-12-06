#!/usr/bin/env bash
# =============================================================================
# Exporta a PNG cada página de cada diagrama draw.io de esta carpeta.
# Usa la imagen de Docker de draw.io, así que no hay que instalar nada más que Docker.
#
# Uso: diagramas/exportar.sh [archivo.drawio ...]
#   - Sin argumentos exporta todos los .drawio y antes borra las PNG viejas, para que diagramas/png/
#     quede igual a las fuentes (una página renombrada no deja una imagen huérfana).
#   - Con argumentos exporta solo esos archivos.
#
# Cada página queda en diagramas/png/<archivo>-<página>.png, con el nombre de la página en minúsculas,
# sin acentos y con guiones: la página «Física – Docker Compose» de etapa1-arquitectura.drawio queda en
# png/etapa1-arquitectura-fisica-docker-compose.png.
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "$0")"

IMAGEN="rlespinasse/drawio-desktop-headless:v1.79.0"
ESCALA="1.5"
BORDE="20"

# En Git Bash (Windows), Docker necesita la ruta de Windows y que MSYS no convierta los argumentos.
export MSYS_NO_PATHCONV=1
carpeta="$(pwd -W 2>/dev/null || pwd)"

# Nombre de página → parte del nombre de archivo. Se trabaja por bytes (LC_ALL=C) para que el resultado
# no dependa del locale de la máquina.
slug() {
  printf '%s' "$1" | LC_ALL=C sed \
    -e 's/á/a/g; s/é/e/g; s/í/i/g; s/ó/o/g; s/ú/u/g; s/ü/u/g; s/ñ/n/g' \
    -e 's/Á/a/g; s/É/e/g; s/Í/i/g; s/Ó/o/g; s/Ú/u/g; s/Ñ/n/g' \
    | LC_ALL=C tr '[:upper:]' '[:lower:]' \
    | LC_ALL=C sed -e 's/[^a-z0-9]\{1,\}/-/g' -e 's/^-//' -e 's/-$//'
}

# Nombres de las páginas de un .drawio, en orden (la página 1 es la primera).
paginas() {
  grep -o '<diagram [^>]*name="[^"]*"' "$1" | sed 's/.*name="\([^"]*\)".*/\1/'
}

if [ "$#" -eq 0 ]; then
  archivos=(*.drawio)
  mkdir -p png
  rm -f png/*.png
else
  archivos=("$@")
  mkdir -p png
fi

total=0
for archivo in "${archivos[@]}"; do
  base="$(basename "$archivo" .drawio)"
  [ -f "${base}.drawio" ] || { echo "ERROR: no existe diagramas/${base}.drawio" >&2; exit 1; }
  n=0
  while IFS= read -r pagina; do
    n=$((n + 1))
    salida="png/${base}-$(slug "$pagina").png"
    rm -f "$salida"
    echo "→ ${base}.drawio, página ${n} «${pagina}» → diagramas/${salida}"
    # --shm-size y el tiempo límite evitan que el renderizador de Electron se caiga con páginas grandes.
    if ! log="$(docker run --rm --shm-size=1g -e DRAWIO_DESKTOP_COMMAND_TIMEOUT=90s \
        -v "${carpeta}:/data" "$IMAGEN" \
        -x -f png -p "$n" -s "$ESCALA" -b "$BORDE" -o "/data/${salida}" "/data/${base}.drawio" 2>&1)" \
        || [ ! -s "$salida" ]; then
      echo "$log" >&2
      echo "ERROR: no se pudo exportar la página ${n} de ${base}.drawio" >&2
      exit 1
    fi
    total=$((total + 1))
  done < <(paginas "${base}.drawio")
  [ "$n" -gt 0 ] || { echo "ERROR: ${base}.drawio no tiene páginas" >&2; exit 1; }
done

echo "Listo: ${total} páginas exportadas en diagramas/png/."
