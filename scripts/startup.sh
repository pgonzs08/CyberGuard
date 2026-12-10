#!/usr/bin/env bash
# Arranque de la VM de CyberGuard. GCE lo ejecuta como root en CADA arranque.
# Es idempotente: instala lo que falte, monta el disco de datos y lanza el despliegue.
set -euo pipefail
exec > >(tee -a /var/log/cyberguard-startup.log) 2>&1

MD=http://metadata.google.internal/computeMetadata/v1
export DEBIAN_FRONTEND=noninteractive

echo "== CyberGuard: arranque $(date -Is) =="

# ---------------------------------------------------------------------------
# 1) Paquetes básicos
# ---------------------------------------------------------------------------
missing=()
for pkg in ca-certificates curl gnupg jq rsync; do
  dpkg -s "$pkg" >/dev/null 2>&1 || missing+=("$pkg")
done
if (( ${#missing[@]} )); then
  apt-get update -y
  apt-get install -y "${missing[@]}"
fi

# ---------------------------------------------------------------------------
# 2) Docker Engine y Compose (repositorio oficial de Docker)
# ---------------------------------------------------------------------------
if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  codename="$(. /etc/os-release && echo "$VERSION_CODENAME")"
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $codename stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi

# Rotación de logs de los contenedores: sin esto, el disco acaba llenándose.
install -d /etc/docker
desired='{"log-driver":"json-file","log-opts":{"max-size":"10m","max-file":"3"}}'
if [[ "$(cat /etc/docker/daemon.json 2>/dev/null || true)" != "$desired" ]]; then
  echo "$desired" > /etc/docker/daemon.json
  systemctl restart docker
fi
systemctl enable --now docker

# ---------------------------------------------------------------------------
# 3) Disco de datos persistente (MongoDB y Qdrant), separado del disco de arranque
# ---------------------------------------------------------------------------
DATA_DEV=/dev/disk/by-id/google-cyberguard-data
DATA_DIR=/mnt/data
mkdir -p "$DATA_DIR"
if ! blkid "$DATA_DEV" >/dev/null 2>&1; then
  echo "Formateando el disco de datos (solo la primera vez)..."
  mkfs.ext4 -m 0 -F -E lazy_itable_init=0,lazy_journal_init=0,discard "$DATA_DEV"
fi
uuid="$(blkid -s UUID -o value "$DATA_DEV")"
grep -q "$uuid" /etc/fstab || echo "UUID=$uuid $DATA_DIR ext4 discard,defaults,nofail 0 2" >> /etc/fstab
mountpoint -q "$DATA_DIR" || mount "$DATA_DIR"
mkdir -p "$DATA_DIR/mongo" "$DATA_DIR/qdrant"

# ---------------------------------------------------------------------------
# 4) Script de despliegue + comprobación periódica de versión nueva
# ---------------------------------------------------------------------------
curl -fsS -H "Metadata-Flavor: Google" "$MD/instance/attributes/deploy-script" -o /usr/local/bin/cyberguard-deploy
chmod 0755 /usr/local/bin/cyberguard-deploy

cat > /etc/systemd/system/cyberguard-sync.service << 'UNIT'
[Unit]
Description=Despliega CyberGuard si hay una versión nueva
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/bin/cyberguard-deploy
UNIT

cat > /etc/systemd/system/cyberguard-sync.timer << 'UNIT'
[Unit]
Description=Comprueba cada minuto si hay una versión nueva de CyberGuard

[Timer]
OnBootSec=2min
OnUnitActiveSec=1min

[Install]
WantedBy=timers.target
UNIT

systemctl daemon-reload
systemctl enable --now cyberguard-sync.timer

# ---------------------------------------------------------------------------
# 5) Primer despliegue de este arranque
# ---------------------------------------------------------------------------
/usr/local/bin/cyberguard-deploy || echo "AVISO: el despliegue falló; el temporizador lo reintentará. Ver /var/log/cyberguard-deploy.log"

echo "== CyberGuard: arranque terminado $(date -Is) =="
