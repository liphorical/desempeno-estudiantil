#!/usr/bin/env bash
# Fallo controlado (RA8): se detiene PostgreSQL con la aplicación en uso, se sigue una
# solicitud fallida en los registros, las métricas y la traza, y tras el reinicio se
# verifica la recuperación y la persistencia de los datos.
#
# Uso (en la instancia EC2, desde la carpeta de la aplicación, con los datos de la ficha):
#   ./scripts/fallo_controlado.sh
# Variables opcionales: APP_URL (http://localhost), PROM_URL (http://127.0.0.1:9090),
#   JAEGER_URL (http://127.0.0.1:16686), CALIF_ID (3 = Cálculo Diferencial de Ana).
#
# No borra datos: hace una corrección de nota (queda auditada) para comprobar que una
# escritura confirmada justo antes del fallo sobrevive al reinicio.
set -euo pipefail
cd "$(dirname "$0")/.."

APP_URL="${APP_URL:-http://localhost}"
PROM_URL="${PROM_URL:-http://127.0.0.1:9090}"
JAEGER_URL="${JAEGER_URL:-http://127.0.0.1:16686}"
CALIF_ID="${CALIF_ID:-3}"
CLAVE="${DEMO_PASSWORD:-$(grep -E '^DEMO_PASSWORD=' .env | cut -d= -f2-)}"
[ -n "$CLAVE" ] || { echo "Defina DEMO_PASSWORD en .env" >&2; exit 1; }

version="$(git rev-parse --short HEAD 2>/dev/null || grep -E '^WEB_IMAGE=' .env | sed 's/.*://' || true)"
if git rev-parse --git-dir >/dev/null 2>&1 && [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  version="${version}-con-cambios-sin-commit"
fi
destino="pruebas/observabilidad/resultados/$(date +%Y%m%d-%H%M)-${version:-sin-version}"
mkdir -p "$destino/solicitudes"
tabla="$destino/.tabla"
: > "$tabla"
fallos=0
dc() { docker compose "$@"; }
paso() { printf '\n=== %s\n' "$*"; }

# Registra una fila "| paso | esperado | obtenido | OK/FALLA |" en el resumen.
comprobar() {
  local descripcion="$1" esperado="$2" obtenido="$3"
  local estado="OK"
  [ "$esperado" = "$obtenido" ] || { estado="FALLA"; fallos=$((fallos + 1)); }
  printf '| %s | %s | %s | %s |\n' "$descripcion" "$esperado" "$obtenido" "$estado" | tee -a "$tabla"
}

# Sesión de Django por usuario (como un navegador). Con HTTP Basic cada solicitud recalcula el
# hash PBKDF2 de la contraseña (~0,5 s) y ninguna cumpliría la meta de 300 ms.
sesiones="$destino/.sesiones"
mkdir -p "$sesiones"
iniciar_sesion() {
  local usuario="$1" frasco="$sesiones/$1" token
  token=$(curl -s -c "$frasco" "$APP_URL/cuentas/ingresar/" | sed -n 's/.*name="csrfmiddlewaretoken" value="\([^"]*\)".*/\1/p' | head -1)
  curl -s -b "$frasco" -c "$frasco" -o /dev/null -w '%{http_code}' "$APP_URL/cuentas/ingresar/" \
    --data-urlencode "username=$usuario" --data-urlencode "password=$CLAVE" --data-urlencode "csrfmiddlewaretoken=$token"
}
csrf() { awk '$6 == "csrftoken" {print $7}' "$sesiones/$1" | tail -1; }

# pedir <usuario> <ruta> <nombre> [método] [cuerpo] → imprime el código HTTP; guarda cabeceras y cuerpo.
pedir() {
  local usuario="$1" ruta="$2" nombre="$3" metodo="${4:-GET}" cuerpo="${5:-}"
  local args=(-s -b "$sesiones/$usuario" -X "$metodo" -D "$destino/solicitudes/$nombre.cabeceras"
              -o "$destino/solicitudes/$nombre.cuerpo" -w '%{http_code}' --max-time 15)
  [ -n "$cuerpo" ] && args+=(-H 'Content-Type: application/json' -H "X-CSRFToken: $(csrf "$usuario")" -d "$cuerpo")
  curl "${args[@]}" "$APP_URL$ruta" || echo 000
}
cabecera() { grep -i "^$2:" "$destino/solicitudes/$1.cabeceras" | tail -1 | cut -d' ' -f2 | tr -d '\r'; }
salud() { curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$APP_URL/salud/" || echo 000; }
esperar_salud() {
  local inicio=$SECONDS
  until [ "$(salud)" = 200 ]; do
    [ $((SECONDS - inicio)) -lt 180 ] || { echo "sin recuperación en 180 s" >&2; return 1; }
    sleep 1
  done
  echo $((SECONDS - inicio))
}
estado_datos() {
  dc exec -T web python manage.py shell -c "
import json
from django.contrib.auth.models import User
from academics.models import Calificacion, Estudiante, HistorialCalificacion
c = Calificacion.objects.get(pk=$CALIF_ID)
print(json.dumps({'usuarios': User.objects.count(), 'estudiantes': Estudiante.objects.count(),
  'calificaciones': Calificacion.objects.count(), 'historial': HistorialCalificacion.objects.count(),
  'nota_calificacion_$CALIF_ID': str(c.nota)}, sort_keys=True))" 2>/dev/null | tail -1
}
prometheus() {  # prometheus <consulta> <archivo> → imprime el primer valor
  curl -s --max-time 10 -G "$PROM_URL/api/v1/query" --data-urlencode "query=$1" > "$destino/$2" || true
  python3 -c "import json,sys; r=json.load(open('$destino/$2'))['data']['result']; print(r[0]['value'][1] if r else 'sin datos')" \
    2>/dev/null || echo "sin datos"
}
trafico() {  # trafico <segundos> → consultas continuas (perfil y tablero) para alimentar las métricas
  local fin=$((SECONDS + $1)) i=0
  while [ $SECONDS -lt $fin ]; do
    pedir estudiante1 /api/perfil/ "trafico" >/dev/null
    pedir coordinacion /api/tablero/ "trafico" >/dev/null
    i=$((i + 1)); sleep 1
  done
}

{
  echo "version=${version}"; echo "fecha=$(date -Iseconds)"; echo "app=${APP_URL}"
  dc ps --format '{{.Service}} {{.Image}} {{.Status}}'
} > "$destino/configuracion.txt"

paso "1. Estado inicial"
comprobar "Salud antes del fallo (/salud/)" 200 "$(salud)"
comprobar "Ingreso de estudiante1 (sesión)" 302 "$(iniciar_sesion estudiante1)"
comprobar "Ingreso de coordinacion (sesión)" 302 "$(iniciar_sesion coordinacion)"
for i in $(seq 1 10); do pedir estudiante1 /api/perfil/ "base-perfil-$i" >/dev/null; done
comprobar "Consulta del perfil antes del fallo" 200 "$(pedir estudiante1 /api/perfil/ base-perfil)"
comprobar "Consulta del tablero antes del fallo" 200 "$(pedir coordinacion /api/tablero/ base-tablero)"

paso "2. Escritura confirmada justo antes del fallo"
nota_actual=$(python3 -c "import json; h=json.load(open('$destino/solicitudes/base-perfil.cuerpo'))['historial']; \
print(next((x['nota'] for x in h if x['id']==$CALIF_ID), '')) " 2>/dev/null || true)
nueva_nota=$([ "$nota_actual" = "4.4" ] && echo "3.3" || echo "4.4")
comprobar "Corrección de la calificación $CALIF_ID a $nueva_nota" 200 \
  "$(pedir coordinacion "/api/calificaciones/$CALIF_ID/" correccion PATCH "{\"nota\":\"$nueva_nota\",\"motivo\":\"Fallo controlado RA8\"}")"
antes=$(estado_datos)
echo "$antes" > "$destino/datos-antes.json"
echo "Datos antes del fallo: $antes"

paso "3. Fallo controlado: se detiene PostgreSQL"
inicio_fallo=$(date -u +%Y-%m-%dT%H:%M:%SZ)
dc stop db
comprobar "Consulta del perfil con la base detenida" 503 "$(pedir estudiante1 /api/perfil/ fallo-perfil)"
request_id=$(cabecera fallo-perfil x-request-id)
trace_id=$(cabecera fallo-perfil x-trace-id)
comprobar "La respuesta 503 incluye el request_id para seguirla" "$request_id" \
  "$(python3 -c "import json; print(json.load(open('$destino/solicitudes/fallo-perfil.cuerpo')).get('request_id',''))")"
comprobar "Salud con la base detenida (/salud/)" 503 "$(salud)"
echo "Solicitud a seguir: request_id=$request_id trace_id=$trace_id"
echo "Generando tráfico 45 s para que Prometheus evalúe el SLO..."
trafico 45

paso "4. Seguimiento de la solicitud $request_id"
dc logs --no-log-prefix --since "$inicio_fallo" web 2>&1 | grep -F "$request_id" > "$destino/registro-django.jsonl" || true
dc logs --no-log-prefix --since "$inicio_fallo" nginx 2>&1 | grep -F "$request_id" > "$destino/registro-nginx.jsonl" || true
comprobar "Registro de Django con el request_id (error + solicitud)" "sí" \
  "$(grep -q '"Base de datos no disponible"' "$destino/registro-django.jsonl" && grep -q '"estado": 503' "$destino/registro-django.jsonl" && echo sí || echo no)"
comprobar "Registro de Nginx con el request_id y la réplica" "sí" \
  "$(grep -q '"estado":503' "$destino/registro-nginx.jsonl" && grep -q '"replica":"[0-9]' "$destino/registro-nginx.jsonl" && echo sí || echo no)"
comprobar "El registro de Django lleva el mismo trace_id" "sí" \
  "$( [ -n "$trace_id" ] && grep -q "\"trace_id\": \"$trace_id\"" "$destino/registro-django.jsonl" && echo sí || echo no)"

errores_bd=$(prometheus 'sum(increase(app_errores_base_datos_total[2m]))' metrica-errores-bd.json)
sli=$(prometheus 'sli:consultas_buenas:ratio_1m' metrica-sli-durante-fallo.json)
prometheus 'ALERTS{alertstate="firing"}' alertas-durante-fallo.json >/dev/null
alertas=$(python3 -c "import json; print(','.join(sorted({a['metric']['alertname'] for a in json.load(open('$destino/alertas-durante-fallo.json'))['data']['result']})) or 'ninguna')" 2>/dev/null || echo "sin datos")
comprobar "Métrica: errores de base de datos en 2 min > 0" "sí" \
  "$(python3 -c "print('sí' if '$errores_bd' not in ('sin datos','') and float('$errores_bd') > 0 else 'no')")"
comprobar "Métrica: SLI de 1 min por debajo de la meta (99 %)" "sí" \
  "$(python3 -c "print('sí' if '$sli' not in ('sin datos','NaN') and float('$sli') < 0.99 else 'no')")"
comprobar "Alerta ConsumoRapidoDelPresupuesto disparada" "sí" "$(echo "$alertas" | grep -q ConsumoRapidoDelPresupuesto && echo sí || echo no)"
echo "SLI 1 min durante el fallo: $sli · errores de base de datos: $errores_bd · alertas: $alertas"

sleep 5  # el exportador de trazas envía por lotes
curl -s --max-time 10 "$JAEGER_URL/api/traces/$trace_id" > "$destino/traza.json" || true
resumen_traza=$(python3 - "$destino/traza.json" "$request_id" <<'PY' 2>/dev/null || echo "sin traza"
import json, sys
datos = json.load(open(sys.argv[1]))['data'][0]
spans = datos['spans']
etiquetas = lambda s: {t['key']: t['value'] for t in s['tags']}
raiz = min(spans, key=lambda s: s['startTime'])
print(f"{len(spans)} tramos; raíz '{raiz['operationName']}' con request.id={etiquetas(raiz).get('request.id')}, "
      f"http.status_code={etiquetas(raiz).get('http.status_code')}, error={etiquetas(raiz).get('error', False)}")
PY
)
comprobar "Traza en Jaeger con el mismo request.id y estado 503" "sí" \
  "$(echo "$resumen_traza" | grep -q "request.id=$request_id, http.status_code=503" && echo sí || echo no)"
echo "Traza: $resumen_traza"

paso "5. Recuperación: se reinicia PostgreSQL"
dc start db
segundos=$(esperar_salud)
comprobar "Salud después de reiniciar la base" 200 "$(salud)"
echo "Tiempo de recuperación (desde el arranque de la base hasta /salud/ 200): ${segundos} s"
comprobar "Consulta del perfil después de la recuperación" 200 "$(pedir estudiante1 /api/perfil/ recuperado-perfil)"
despues=$(estado_datos)
echo "$despues" > "$destino/datos-despues-reinicio-bd.json"
comprobar "Persistencia: datos iguales tras reiniciar la base" "$antes" "$despues"

paso "6. Reinicio completo de la aplicación (todos los contenedores)"
dc restart
segundos_total=$(esperar_salud)
final=$(estado_datos)
echo "$final" > "$destino/datos-despues-reinicio-total.json"
comprobar "Persistencia: datos iguales tras reiniciar todo" "$antes" "$final"
comprobar "La corrección previa al fallo sigue guardada" "\"$nueva_nota\"" \
  "$(python3 -c "import json; print(json.dumps(json.loads('$final')['nota_calificacion_$CALIF_ID']))")"
echo "Tiempo hasta /salud/ 200 tras el reinicio completo: ${segundos_total} s"

echo "Generando tráfico 70 s para ver el SLI recuperado en Prometheus..."
trafico 70
sli_final=$(prometheus 'sli:consultas_buenas:ratio_1m' metrica-sli-recuperado.json)
comprobar "Métrica: SLI de 1 min recuperado (≥ 99 %)" "sí" \
  "$(python3 -c "print('sí' if '$sli_final' not in ('sin datos','NaN') and float('$sli_final') >= 0.99 else 'no')")"

{
  echo "# Fallo controlado — versión \`${version}\`"
  echo
  echo "- Fecha: $(date -Iseconds)"
  echo "- Indicador (SLI): proporción de consultas (perfil y tablero) sin error 5xx y en 300 ms o menos."
  echo "- Meta (SLO): 99 % en ventanas de 5 minutos ([reglas](../../../../observabilidad/prometheus/reglas.yml))."
  echo "- Fallo provocado: \`docker compose stop db\` con la aplicación en uso."
  echo "- Solicitud seguida: \`request_id=${request_id}\` · \`trace_id=${trace_id}\`"
  echo "- SLI de 1 min durante el fallo: ${sli} · después de la recuperación: ${sli_final}"
  echo "- Alertas disparadas durante el fallo: ${alertas}"
  echo "- Tiempo de recuperación tras reiniciar la base: ${segundos} s · tras reiniciar todo: ${segundos_total} s"
  echo "- Traza: ${resumen_traza}"
  echo
  echo "| Paso | Esperado | Obtenido | Resultado |"
  echo "|---|---|---|---|"
  cat "$tabla"
  echo
  echo "Evidencia: \`registro-django.jsonl\` y \`registro-nginx.jsonl\` (líneas con el request_id), \`traza.json\`"
  echo "(Jaeger), \`metrica-*.json\` y \`alertas-durante-fallo.json\` (Prometheus), \`datos-*.json\` (conteos y nota"
  echo "corregida) y \`solicitudes/\` (cabeceras y cuerpos de cada respuesta)."
  echo
  echo "Para verlo en las interfaces durante la sustentación (túnel SSH desde el equipo del grupo):"
  echo
  echo '```bash'
  echo "ssh -i labsuser.pem -L 9090:127.0.0.1:9090 -L 16686:127.0.0.1:16686 ubuntu@<IP-EC2>"
  echo "# Prometheus: http://localhost:9090/alerts · Jaeger: http://localhost:16686/trace/${trace_id}"
  echo '```'
} > "$destino/resumen.md"
rm -rf "$tabla" "$sesiones"

echo
echo "Resultado: $([ $fallos -eq 0 ] && echo 'todas las comprobaciones OK' || echo "$fallos comprobaciones fallaron")"
echo "Evidencia en $destino/resumen.md"
exit $((fallos > 0))
