#!/usr/bin/env bash
# cyberguard-deploy: descarga la versión de CyberGuard indicada en los metadatos de la VM
# y la levanta con Docker Compose.
#
#   cyberguard-deploy            despliega solo si hay una versión nueva
#   cyberguard-deploy --force    redespliega aunque sea la misma versión
#
# Lo ejecutan el script de arranque y un temporizador (cada minuto). Es idempotente y
# seguro frente a ejecuciones simultáneas.
set -euo pipefail

APP_ROOT=/opt/cyberguard
ENV_FILE=/etc/cyberguard/cyberguard.env
LOG=/var/log/cyberguard-deploy.log
MD=http://metadata.google.internal/computeMetadata/v1

mkdir -p "$APP_ROOT" /etc/cyberguard

# Un único despliegue a la vez.
exec 9>/var/lock/cyberguard-deploy.lock
if ! flock -n 9; then
  echo "Ya hay un despliegue en curso."
  exit 0
fi
exec > >(tee -a "$LOG") 2>&1

md()   { curl -fsS -H "Metadata-Flavor: Google" "$MD/$1"; }
attr() { md "instance/attributes/$1"; }

want="$(attr app-version)"
have="$(cat "$APP_ROOT/.version" 2>/dev/null || echo none)"
if [[ "$want" == "$have" && "${1:-}" != "--force" ]]; then
  exit 0
fi
echo "== $(date -Is) Desplegando la versión $want (actual: $have) =="

TOKEN="$(md instance/service-accounts/default/token | jq -r .access_token)"
PROJECT="$(md project/project-id)"
BUCKET="$(attr app-bucket)"
OBJECT="$(attr app-object)"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# ---------------------------------------------------------------------------
# 1) Descargar el paquete desde el bucket (privado) con la identidad de la VM
# ---------------------------------------------------------------------------
object_uri="$(jq -rn --arg o "$OBJECT" '$o|@uri')"
curl -fsS -H "Authorization: Bearer $TOKEN" -o "$work/app.tar.gz" \
  "https://storage.googleapis.com/storage/v1/b/$BUCKET/o/$object_uri?alt=media"
mkdir "$work/src"
tar -xzf "$work/app.tar.gz" -C "$work/src"

# El paquete puede venir de Windows (saltos de línea CRLF): se normalizan los archivos
# que Linux no tolera (scripts y configuración montada en contenedores).
find "$work/src" -type f \( -name '*.sh' -o -name 'Caddyfile' -o -name '*.conf' \) -exec sed -i 's/\r$//' {} +

# En el sitio y sin renombrar: los archivos montados en contenedores (Caddyfile) conservan su inodo.
mkdir -p "$APP_ROOT/app"
rsync -a --delete --inplace "$work/src/" "$APP_ROOT/app/"

# ---------------------------------------------------------------------------
# 2) Configuración y secretos -> archivo .env (solo legible por root)
# ---------------------------------------------------------------------------
secret() {
  curl -fsS -H "Authorization: Bearer $TOKEN" \
    "https://secretmanager.googleapis.com/v1/projects/$PROJECT/secrets/$1/versions/latest:access" \
    | jq -r '.payload.data' | base64 -d
}

nvidia_key="$(secret "$(attr secret-nvidia)")"   # si falla, `set -e` detiene el despliegue
[[ -n "$nvidia_key" ]] || { echo "ERROR: la clave de NVIDIA está vacía"; exit 1; }
nvd_secret="$(attr secret-nvd)"
nvd_key=""
if [[ "$nvd_secret" != "none" ]]; then
  nvd_key="$(secret "$nvd_secret")"
fi

umask 077
{
  printf "NVIDIA_API_KEY='%s'\n" "$nvidia_key"
  printf "NVIDIA_EMBEDDING_MODEL='%s'\n" "$(attr nvidia-embedding-model)"
  [[ -z "$nvd_key" ]] || printf "NVD_API_KEY='%s'\n" "$nvd_key"
  printf "NVD_BACKFILL_YEARS='%s'\n" "$(attr nvd-backfill-years)"
  printf "SYNC_INTERVAL_HOURS='%s'\n" "$(attr sync-interval-hours)"
  printf "PUBLIC_URL='%s'\n" "$(attr public-url)"
  printf "SITE_ADDRESS='%s'\n" "$(attr site-address)"
} > "$ENV_FILE.tmp"
mv "$ENV_FILE.tmp" "$ENV_FILE"

# ---------------------------------------------------------------------------
# 3) Construir y levantar
# ---------------------------------------------------------------------------
cd "$APP_ROOT/app"
COMPOSE=(docker compose -p cyberguard --project-directory "$APP_ROOT/app" --env-file "$ENV_FILE" -f compose.yml -f compose.prod.yml)

"${COMPOSE[@]}" config -q          # valida la configuración antes de tocar nada
"${COMPOSE[@]}" up -d --build --remove-orphans

# Caddy no relee su configuración solo.
docker exec cyberguard_proxy caddy reload --config /etc/caddy/Caddyfile >/dev/null 2>&1 || true

echo "Esperando a que el backend responda (la primera vez, hasta unos minutos)..."
healthy=0
for _ in $(seq 1 60); do
  if docker exec cyberguard_backend python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/', timeout=3)" >/dev/null 2>&1; then
    healthy=1
    break
  fi
  sleep 5
done
if (( healthy )); then
  echo "Backend operativo."
else
  echo "AVISO: el backend no respondió en 5 minutos. Revisa: docker compose -p cyberguard logs backend qdrant_service"
fi

# Se marca como desplegada aunque el backend no responda, para no reconstruir en bucle
# cada minuto una versión con un error. Para reintentar: cyberguard-deploy --force
echo "$want" > "$APP_ROOT/.version"
docker image prune -f >/dev/null 2>&1 || true
echo "== $(date -Is) Despliegue terminado =="
