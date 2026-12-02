#!/usr/bin/env bash
# Prueba de los controles de seguridad sobre la aplicación desplegada (RA9).
#
# Amenaza principal (docs/seguridad.md, A1): un estudiante autenticado cambia el id en la
# URL para leer el expediente de otro (IDOR). El script la ataca por la API y por la web, y
# además prueba CSRF, inyección SQL, escalamiento de privilegios, exposición de /metrics,
# cabeceras de seguridad y el endurecimiento del contenedor.
#
# Uso (en la instancia, desde la carpeta de la aplicación, con los datos de la ficha):
#   ./scripts/prueba_seguridad.sh
# Variables opcionales: APP_URL (http://localhost), IDS_MAX (40). No modifica datos.
set -uo pipefail
cd "$(dirname "$0")/.."

APP_URL="${APP_URL:-http://localhost}"
IDS_MAX="${IDS_MAX:-40}"
CLAVE="${DEMO_PASSWORD:-$(grep -E '^DEMO_PASSWORD=' .env | cut -d= -f2-)}"
[ -n "$CLAVE" ] || { echo "Defina DEMO_PASSWORD en .env" >&2; exit 1; }

version="$(git rev-parse --short HEAD 2>/dev/null || grep -E '^WEB_IMAGE=' .env | sed 's/.*://' || true)"
if git rev-parse --git-dir >/dev/null 2>&1 && [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  version="${version}-con-cambios-sin-commit"
fi
destino="pruebas/seguridad/resultados/$(date +%Y%m%d-%H%M)-${version:-sin-version}"
sesiones="$destino/.sesiones"
mkdir -p "$sesiones"
tabla="$destino/.tabla"
: > "$tabla"
fallos=0
dc() { docker compose "$@"; }

comprobar() {
  local amenaza="$1" descripcion="$2" esperado="$3" obtenido="$4" estado="OK"
  [ "$esperado" = "$obtenido" ] || { estado="FALLA"; fallos=$((fallos + 1)); }
  printf '| %s | %s | %s | %s | %s |\n' "$amenaza" "$descripcion" "$esperado" "$obtenido" "$estado" | tee -a "$tabla"
}
codigo() { curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$@" || echo 000; }
iniciar_sesion() {
  local frasco="$sesiones/$1" token
  token=$(curl -s -c "$frasco" "$APP_URL/cuentas/ingresar/" | sed -n 's/.*name="csrfmiddlewaretoken" value="\([^"]*\)".*/\1/p' | head -1)
  curl -s -b "$frasco" -c "$frasco" -o /dev/null -w '%{http_code}' "$APP_URL/cuentas/ingresar/" \
    --data-urlencode "username=$1" --data-urlencode "password=$CLAVE" --data-urlencode "csrfmiddlewaretoken=$token"
}
csrf() { awk '$6 == "csrftoken" {print $7}' "$sesiones/$1" | tail -1; }
codigo_propio() {
  curl -s -b "$sesiones/$1" "$APP_URL/api/perfil/" | python3 -c "import json,sys; print(json.load(sys.stdin)['estudiante']['id'])"
}

echo "| Amenaza | Prueba | Esperado | Obtenido | Resultado |" > "$destino/.encabezado"
echo "|---|---|---|---|---|" >> "$destino/.encabezado"
cat "$destino/.encabezado"

iniciar_sesion estudiante1 >/dev/null
iniciar_sesion coordinacion >/dev/null
propio=$(codigo_propio estudiante1)

# --- A1. Acceso a expedientes ajenos (IDOR) ---------------------------------------------
api=""; web=""
for i in $(seq 0 "$IDS_MAX"); do
  c=$(codigo -b "$sesiones/estudiante1" "$APP_URL/api/perfil/?estudiante_id=$i")
  [ "$c" = 200 ] && api="$api $i"
  c=$(codigo -b "$sesiones/estudiante1" "$APP_URL/perfil/?estudiante=$i")
  [ "$c" = 200 ] && web="$web $i"
done
comprobar A1 "API: ids 0–$IDS_MAX con respuesta 200 (estudiante1)" " $propio" "$api"
comprobar A1 "Web: ids 0–$IDS_MAX con respuesta 200 (estudiante1)" " $propio" "$web"
cuerpo_ajeno=$(curl -s -b "$sesiones/estudiante1" "$APP_URL/api/perfil/?estudiante_id=$((propio + 1))")
cuerpo_inexistente=$(curl -s -b "$sesiones/estudiante1" "$APP_URL/api/perfil/?estudiante_id=99999")
comprobar A1 "El 404 de un expediente ajeno es igual al de uno inexistente" "iguales" \
  "$([ "$cuerpo_ajeno" = "$cuerpo_inexistente" ] && echo iguales || echo distintos)"
comprobar A1 "Sin sesión: /api/perfil/" 401 "$(codigo "$APP_URL/api/perfil/")"

# --- A2. Escalamiento de privilegios ----------------------------------------------------
comprobar A2 "Estudiante: tablero de coordinación (API)" 403 "$(codigo -b "$sesiones/estudiante1" "$APP_URL/api/tablero/")"
comprobar A2 "Estudiante: tablero de coordinación (web)" 403 "$(codigo -b "$sesiones/estudiante1" "$APP_URL/tablero/")"
comprobar A2 "Estudiante: corregir una nota (API, con token CSRF)" 403 \
  "$(codigo -b "$sesiones/estudiante1" -X PATCH -H 'Content-Type: application/json' -H "X-CSRFToken: $(csrf estudiante1)" \
       -d '{"nota":"5.0","motivo":"ataque"}' "$APP_URL/api/calificaciones/1/")"
comprobar A2 "Estudiante: panel /admin/ (redirige al ingreso)" 302 "$(codigo -b "$sesiones/estudiante1" "$APP_URL/admin/")"

# --- A3. Falsificación de solicitudes (CSRF) --------------------------------------------
comprobar A3 "Coordinación sin token CSRF: corregir por la web" 403 \
  "$(codigo -b "$sesiones/coordinacion" -X POST -d 'nota=0.0&motivo=ataque' "$APP_URL/calificaciones/1/corregir/")"
comprobar A3 "Coordinación sin token CSRF: corregir por la API" 403 \
  "$(codigo -b "$sesiones/coordinacion" -X PATCH -H 'Content-Type: application/json' \
       -d '{"nota":"0.0","motivo":"ataque"}' "$APP_URL/api/calificaciones/1/")"

# --- A4. Inyección SQL ------------------------------------------------------------------
carga="2024-1' OR '1'='1"
totales=$(curl -s -b "$sesiones/coordinacion" -G --data-urlencode "cohorte=$carga" "$APP_URL/api/tablero/" \
  | python3 -c "import json,sys; print(json.load(sys.stdin)['totales'])")
comprobar A4 "Tablero con cohorte=$carga" "{'estudiantes': 0, 'cantidad_notas': 0}" "$totales"
comprobar A4 "Tablero con facultad=1 OR 1=1" 400 \
  "$(codigo -b "$sesiones/coordinacion" -G --data-urlencode 'facultad=1 OR 1=1' "$APP_URL/api/tablero/")"
comprobar A4 "Perfil con estudiante_id=1 OR 1=1" 400 \
  "$(codigo -b "$sesiones/estudiante1" -G --data-urlencode 'estudiante_id=1 OR 1=1' "$APP_URL/api/perfil/")"

# --- A5. Exposición de información ------------------------------------------------------
comprobar A5 "/metrics desde fuera de la red interna" 404 "$(codigo "$APP_URL/metrics")"
cabeceras=$(curl -s -D - -o /dev/null "$APP_URL/cuentas/ingresar/" | tr -d '\r')
comprobar A5 "Cabecera Content-Security-Policy" "sí" "$(echo "$cabeceras" | grep -qi "^content-security-policy: default-src 'self'" && echo sí || echo no)"
comprobar A5 "Cabecera X-Frame-Options: DENY" "sí" "$(echo "$cabeceras" | grep -qi '^x-frame-options: DENY' && echo sí || echo no)"
comprobar A5 "Cabecera X-Content-Type-Options: nosniff" "sí" "$(echo "$cabeceras" | grep -qi '^x-content-type-options: nosniff' && echo sí || echo no)"
comprobar A5 "Versión de Nginx oculta (Server)" "nginx" "$(echo "$cabeceras" | sed -n 's/^[Ss]erver: //p')"
cookies=$(curl -s -D - -o /dev/null -c /dev/null "$APP_URL/cuentas/ingresar/" | tr -d '\r' | grep -i '^set-cookie: csrftoken')
comprobar A5 "Cookie CSRF con HttpOnly y SameSite=Lax" "sí" \
  "$(echo "$cookies" | grep -qi 'httponly' && echo "$cookies" | grep -qi 'samesite=lax' && echo sí || echo no)"
error=$(curl -s "$APP_URL/no-existe-$$/")
comprobar A5 "Página 404 sin trazas ni configuración" "sí" \
  "$(echo "$error" | grep -qiE 'traceback|urlpatterns|DEBUG = True' && echo no || echo sí)"

# --- A6. Contenedor y secretos -----------------------------------------------------------
comprobar A6 "Proceso de la aplicación sin privilegios (uid)" "10001" "$(dc exec -T web id -u 2>/dev/null | tr -d '\r')"
comprobar A6 "Código de la aplicación de solo lectura" "denegado" \
  "$(dc exec -T web sh -c 'touch /app/config/x 2>/dev/null && echo permitido || echo denegado' | tr -d '\r')"
comprobar A6 "Sin compilador en la imagen" "ausente" "$(dc exec -T web sh -c 'command -v gcc >/dev/null && echo presente || echo ausente' | tr -d '\r')"
comprobar A6 "Sin .env dentro de la imagen" "ausente" "$(dc exec -T web sh -c 'test -e /app/.env && echo presente || echo ausente' | tr -d '\r')"
# (se guarda la salida antes de buscar: el comando falla a propósito y con pipefail ocultaría el grep)
arranque=$(dc run --rm --no-deps -T -e DJANGO_DEBUG=False -e DJANGO_SECRET_KEY=django-insecure-dev-key-change-in-production \
  web python manage.py check 2>&1 || true)
comprobar A6 "Django rechaza arrancar con la clave del repositorio" "rechaza" \
  "$(grep -q ImproperlyConfigured <<< "$arranque" && echo rechaza || echo arranca)"
publicos=$(dc ps --format json | python3 -c "
import json, sys
filas = [json.loads(l) for l in sys.stdin if l.strip()]
filas = filas[0] if len(filas) == 1 and isinstance(filas[0], list) else filas
print(' '.join(sorted({f['Service'] for f in filas for p in (f.get('Publishers') or [])
                       if p.get('PublishedPort') and p.get('URL') in ('0.0.0.0', '::', '')})))")
comprobar A6 "Servicios publicados hacia afuera (los demás solo en 127.0.0.1 o red interna)" "nginx" "$publicos"

{
  echo "# Prueba de controles de seguridad — versión \`${version}\`"
  echo
  echo "- Fecha: $(date -Iseconds) · aplicación: ${APP_URL}"
  echo "- Amenazas: ver [docs/seguridad.md](../../../../docs/seguridad.md). A1 es la amenaza principal (acceso a expedientes ajenos)."
  echo "- Cuenta atacante: \`estudiante1\` (id ${propio}); ids probados: 0 a ${IDS_MAX}."
  echo
  cat "$destino/.encabezado" "$tabla"
} > "$destino/resumen.md"
rm -rf "$sesiones" "$tabla" "$destino/.encabezado"

echo
echo "Resultado: $([ $fallos -eq 0 ] && echo 'todos los controles OK' || echo "$fallos controles fallaron")"
echo "Evidencia en $destino/resumen.md"
exit $((fallos > 0))
