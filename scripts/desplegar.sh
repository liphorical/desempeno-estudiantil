#!/usr/bin/env bash
# Despliega una imagen ya construida. Se ejecuta EN la instancia EC2: lo invoca
# la CI por SSH (job "despliegue"), o se puede correr a mano.
#
# Uso:
#   WEB_IMAGE=ghcr.io/<dueño>/desempeno-estudiantil:<commit> ./scripts/desplegar.sh
# Opcional: GHCR_USER para descargar de un registro privado. El token se toma de
#           GHCR_TOKEN o, si no está definido, de la entrada estándar (así lo
#           envía la CI, para que no aparezca en la lista de procesos).
#           APP_URL para la comprobación final (por defecto http://localhost).
#
# Los secretos viven solo en el .env de la instancia; nunca en la imagen ni en el repo.
set -euo pipefail
cd "$(dirname "$0")/.."

: "${WEB_IMAGE:?Defina WEB_IMAGE con la imagen a desplegar}"
APP_URL="${APP_URL:-http://localhost}"
[ -f .env ] || { echo "Falta .env: copie .env.example y complete los secretos." >&2; exit 1; }

# Fija la imagen en .env para que los comandos posteriores (logs, exec) usen la misma.
if grep -q '^WEB_IMAGE=' .env; then
  sed -i "s|^WEB_IMAGE=.*|WEB_IMAGE=${WEB_IMAGE}|" .env
else
  printf '\nWEB_IMAGE=%s\n' "$WEB_IMAGE" >> .env
fi

sesion_ghcr=false
if [ -n "${GHCR_USER:-}" ]; then
  if [ -n "${GHCR_TOKEN:-}" ]; then
    printf '%s' "$GHCR_TOKEN" | docker login ghcr.io -u "$GHCR_USER" --password-stdin
  else
    docker login ghcr.io -u "$GHCR_USER" --password-stdin
  fi
  sesion_ghcr=true
fi

echo "Desplegando ${WEB_IMAGE}"
docker compose pull web
# La imagen corre sin root (uid 10001). Un volumen de estáticos creado por una versión anterior
# pertenece a root: se ajusta el dueño una vez (idempotente) para que collectstatic pueda escribir.
docker compose run --rm --no-deps -T -u 0 --entrypoint chown web -R 10001 /app/staticfiles
docker compose up -d --no-build --remove-orphans
# nginx.conf y la configuración de Prometheus se montan desde archivos que el despliegue acaba de
# reemplazar: se recrean esos contenedores para que lean la versión nueva.
docker compose up -d --no-build --force-recreate --no-deps nginx prometheus
docker compose exec -T web python manage.py migrate --noinput

if [ "$sesion_ghcr" = true ]; then docker logout ghcr.io >/dev/null; fi

for _ in $(seq 1 30); do
  if curl -fsS -o /dev/null "${APP_URL}/salud/"; then
    echo "Despliegue correcto: ${WEB_IMAGE} responde en ${APP_URL}"
    exit 0
  fi
  sleep 2
done
echo "La aplicación no respondió en ${APP_URL}" >&2
docker compose logs --tail 50 web >&2
exit 1
