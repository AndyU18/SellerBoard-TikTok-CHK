#!/usr/bin/env bash
# Se ejecuta en la VM (lo lanza scripts/deploy-oracle.ps1). Espera en ~/incoming: chk.tar.gz, backend.env y root.env.
# Despliega en ~/chk sin mostrar nunca el contenido de los .env. Conserva volúmenes (tokens de TikTok, copias).
set -euo pipefail

APP="$HOME/chk"
IN="$HOME/incoming"
mkdir -p "$APP"

echo "==> Código"
# Reemplaza el código pero NO toca los .env ni los volúmenes de Docker.
tar -xzf "$IN/chk.tar.gz" -C "$APP"

echo "==> Variables (sin mostrarlas)"
install -m 600 "$IN/backend.env" "$APP/backend/.env"
install -m 600 "$IN/root.env" "$APP/.env"
rm -f "$IN/backend.env" "$IN/root.env" "$IN/chk.tar.gz"

echo "==> Construyendo y arrancando"
cd "$APP"
sudo docker compose -f docker-compose.prod.yml up -d --build

echo "==> Estado"
sudo docker compose -f docker-compose.prod.yml ps
sudo docker image prune -f >/dev/null
