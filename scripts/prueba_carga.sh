#!/usr/bin/env bash
# Prueba de escalamiento (ADR-001, sección 7): dos niveles de demanda × dos
# configuraciones (1 y 2 réplicas de Django detrás de Nginx) = cuatro ejecuciones,
# con la misma versión, los mismos datos iniciales y la misma mezcla de carga.
#
# ¡BORRA LOS DATOS DE LA BASE! Antes de cada ejecución deja la base en el mismo
# estado inicial (preparar_carga) y al final vuelve a cargar los datos de la ficha.
#
# Uso (en la instancia EC2, desde la raíz del repositorio):
#   BORRAR_DATOS=si ./scripts/prueba_carga.sh
#
# Variables opcionales (valores por defecto entre paréntesis):
#   NIVELES      usuarios virtuales por nivel   ("20 100")
#   REPLICAS     configuraciones a comparar      ("1 2")
#   DURACION     duración de cada ejecución      (5m)
#   ESTUDIANTES  estudiantes sintéticos          (300)
#   BASE_URL     dirección de la aplicación      (http://localhost)
#   CARGA_PASSWORD  contraseña de las cuentas de carga (DEMO_PASSWORD del .env)
set -euo pipefail
cd "$(dirname "$0")/.."

[ "${BORRAR_DATOS:-}" = "si" ] || { echo "Esta prueba BORRA la base. Ejecute con BORRAR_DATOS=si." >&2; exit 1; }
[ -f .env ] || { echo "Falta .env" >&2; exit 1; }

NIVELES="${NIVELES:-20 100}"
REPLICAS="${REPLICAS:-1 2}"
DURACION="${DURACION:-5m}"
ESTUDIANTES="${ESTUDIANTES:-300}"
COORDINADORES="${COORDINADORES:-5}"
BASE_URL="${BASE_URL:-http://localhost}"
K6_IMAGE="${K6_IMAGE:-grafana/k6:0.54.0}"
CARGA_PASSWORD="${CARGA_PASSWORD:-$(grep -E '^DEMO_PASSWORD=' .env | cut -d= -f2-)}"
export CARGA_PASSWORD
[ -n "$CARGA_PASSWORD" ] || { echo "Defina CARGA_PASSWORD o DEMO_PASSWORD en .env" >&2; exit 1; }

version="$(git rev-parse --short HEAD 2>/dev/null || true)"
if [ -n "$version" ] && [ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ]; then
  version="${version}-con-cambios-sin-commit"
fi
imagen="$(grep -E '^WEB_IMAGE=' .env | cut -d= -f2- || true)"
version="${version:-${imagen##*:}}"
destino="pruebas/carga/resultados/$(date +%Y%m%d-%H%M)-${version:-sin-version}"
mkdir -p "$destino"
dc() { docker compose "$@"; }

esperar_app() {
  for _ in $(seq 1 60); do
    curl -fsS -o /dev/null "$BASE_URL/cuentas/ingresar/" && return 0
    sleep 2
  done
  echo "La aplicación no respondió en $BASE_URL" >&2; return 1
}

{
  echo "version=${version}"
  echo "imagen=${imagen:-construida localmente}"
  echo "fecha=$(date -Iseconds)"
  echo "duracion=${DURACION}"
  echo "niveles=${NIVELES}"
  echo "replicas=${REPLICAS}"
  echo "estudiantes=${ESTUDIANTES}"
  echo "coordinadores=${COORDINADORES}"
  echo "k6=${K6_IMAGE}"
  echo "mezcla=60% perfil, 2% perfil ajeno, 28% tablero, 10% corrección (90% lecturas / 10% escrituras)"
  echo "host=$(hostname)"
  echo "cpus=$(nproc)"
  echo "memoria=$(free -m | awk '/^Mem:/ {print $2 " MB"}')"
  # IMDSv2: la raíz responde 401 sin token, así que se pide el token primero
  if tk=$(curl -fsS -m 2 -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' 2>/dev/null); then
    echo "instancia=$(curl -fsS -m 2 -H "X-aws-ec2-metadata-token: $tk" http://169.254.169.254/latest/meta-data/instance-type || echo '?')"
    echo "region=$(curl -fsS -m 2 -H "X-aws-ec2-metadata-token: $tk" http://169.254.169.254/latest/meta-data/placement/region || echo '?')"
  fi
} > "$destino/configuracion.txt"
cat "$destino/configuracion.txt"

for replicas in $REPLICAS; do
  echo "=== ${replicas} réplica(s) de Django"
  dc up -d --scale web="$replicas"
  dc restart nginx >/dev/null   # Nginx resuelve las réplicas al arrancar
  esperar_app

  for vus in $NIVELES; do
    ejecucion="$destino/${replicas}rep-${vus}vu"
    mkdir -p "$ejecucion"
    echo "--- ${replicas} réplica(s), ${vus} usuarios virtuales, ${DURACION}"

    dc exec -T -e CARGA_PASSWORD web python manage.py preparar_carga --si-borrar-datos \
      --estudiantes "$ESTUDIANTES" --coordinadores "$COORDINADORES" | tee "$ejecucion/datos.txt"
    calif_desde=$(grep '^CALIF_DESDE=' "$ejecucion/datos.txt" | cut -d= -f2)
    calif_hasta=$(grep '^CALIF_HASTA=' "$ejecucion/datos.txt" | cut -d= -f2)

    inicio=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    # Muestreo de CPU y memoria por contenedor durante el ensayo
    # (solo los contenedores de este proyecto y el generador k6)
    ( while true; do
        # shellcheck disable=SC2046
        docker stats --no-stream --format '{{.Name}},{{.CPUPerc}},{{.MemUsage}}' \
          $(dc ps -q) $(docker ps -q -f name=carga-k6) | sed "s/^/$(date +%s),/"
      done ) > "$ejecucion/recursos.csv" 2>/dev/null &
    muestreo=$!

    set +e
    docker run --rm -i --name carga-k6 --network host -u "$(id -u)" \
      -v "$PWD/pruebas/carga:/carga:ro" -v "$PWD/$ejecucion:/salida" \
      -e BASE_URL="$BASE_URL" -e VUS="$vus" -e DURACION="$DURACION" -e CARGA_PASSWORD \
      -e ESTUDIANTES="$ESTUDIANTES" -e COORDINADORES="$COORDINADORES" \
      -e CALIF_DESDE="$calif_desde" -e CALIF_HASTA="$calif_hasta" -e SALIDA=/salida/k6.json \
      "$K6_IMAGE" run --quiet /carga/carga.js 2>&1 | tee "$ejecucion/k6.txt"
    codigo_k6=${PIPESTATUS[0]}
    set -e
    kill "$muestreo" 2>/dev/null || true
    wait "$muestreo" 2>/dev/null || true
    echo "codigo_k6=${codigo_k6}" > "$ejecucion/estado.txt"   # 99 = no se cumplieron los umbrales

    # Solicitudes atendidas por cada réplica (registro de acceso de Gunicorn)
    for c in $(dc ps -q web); do
      nombre=$(docker inspect -f '{{.Name}}' "$c" | tr -d /)
      echo "${nombre},$(docker logs --since "$inicio" "$c" 2>&1 | grep -c '"mensaje": "solicitud"' || true)"
    done > "$ejecucion/replicas.csv"
    cat "$ejecucion/replicas.csv"

    correcciones=$(python3 -c "import json;print(int(json.load(open('$ejecucion/k6.json'))['metrics'].get('correcciones_ok',{}).get('values',{}).get('count',0)))")
    set +e
    dc exec -T web python manage.py verificar_consistencia --correcciones "$correcciones" > "$ejecucion/verificacion.txt" 2>&1
    echo "codigo_verificacion=$?" >> "$ejecucion/estado.txt"
    set -e
    tail -1 "$ejecucion/verificacion.txt"
  done
done

echo "=== Restaurando: 1 réplica y datos de la ficha"
dc up -d --scale web=1
dc restart nginx >/dev/null
esperar_app
dc exec -T web python manage.py flush --noinput
dc exec -T web python manage.py cargar_datos_prueba

python3 scripts/resumen_carga.py "$destino"
echo "Resultados en $destino/resumen.md"
