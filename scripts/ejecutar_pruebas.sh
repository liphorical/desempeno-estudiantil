#!/usr/bin/env bash
# Ejecuta las pruebas unitarias, de integración y de contrato contra PostgreSQL
# (base creada con las migraciones del proyecto) y guarda el informe con la
# versión de Git evaluada en pruebas/resultados/.
#
# Uso:  ./scripts/ejecutar_pruebas.sh
# Requiere Docker Compose y un archivo .env (ver .env.example).
set -euo pipefail
cd "$(dirname "$0")/.."

version=$(git rev-parse --short HEAD)
[ -n "$(git status --porcelain)" ] && version="${version}-con-cambios-sin-commit"
informe="pruebas/resultados/informe-${version}.txt"
mkdir -p pruebas/resultados

docker compose build web >/dev/null
{
  echo "Proyecto:  Desempeño estudiantil (Grupo 2)"
  echo "Versión:   ${version} ($(git log -1 --format=%s))"
  echo "Fecha:     $(date -Iseconds)"
  echo "Base:      PostgreSQL (docker compose, servicio db)"
  echo "Comando:   python manage.py test academics -v 2"
  echo "----------------------------------------------------------------------"
  docker compose run --rm -T web python manage.py test academics -v 2 2>&1
} | tee "$informe"
status=${PIPESTATUS[0]}
echo "Informe guardado en $informe"
exit $status
