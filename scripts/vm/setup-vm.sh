#!/usr/bin/env bash
# Se ejecuta UNA vez en la VM Ubuntu (lo lanza scripts/deploy-oracle.ps1 -Setup). Es idempotente.
# Instala Docker, abre los puertos 80/443 en el firewall de la VM y crea swap para compilar con poca RAM.
set -euo pipefail

echo "==> Docker"
if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sudo sh
fi
sudo usermod -aG docker "$USER"

echo "==> Firewall de la VM (las imágenes de Oracle bloquean 80/443 por defecto con iptables)"
for port in 80 443; do
  if ! sudo iptables -C INPUT -p tcp --dport "$port" -j ACCEPT 2>/dev/null; then
    sudo iptables -I INPUT 5 -p tcp --dport "$port" -j ACCEPT
  fi
done
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y iptables-persistent >/dev/null
sudo netfilter-persistent save >/dev/null

echo "==> Swap de 2 GB (si no existe)"
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null
  sudo swapon /swapfile
  grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "==> Listo. Docker: $(docker --version)"
