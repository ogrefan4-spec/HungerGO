#!/usr/bin/env bash
# Installe HungerGO comme service sur le Raspberry Pi (à lancer depuis le dossier HungerGO).
set -euo pipefail
cd "$(dirname "$0")/.."
DOSSIER="$(pwd)"
UTILISATEUR="$(whoami)"

echo "1/4 Fuseau horaire Europe/Paris (pour l'heure de la notification)"
sudo timedatectl set-timezone Europe/Paris

echo "2/4 Environnement Python"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

echo "3/4 Service systemd"
sed -e "s|/home/UTILISATEUR/HungerGO|$DOSSIER|g" -e "s|User=UTILISATEUR|User=$UTILISATEUR|" \
  deploy/hungergo.service | sudo tee /etc/systemd/system/hungergo.service > /dev/null
sudo systemctl daemon-reload
sudo systemctl enable --now hungergo

echo "4/4 Vérification"
sleep 3
if curl -fsS http://127.0.0.1:8000/manifest.webmanifest > /dev/null; then
  echo "HungerGO tourne sur http://127.0.0.1:8000"
else
  echo "Le service ne répond pas. Regarde les journaux : journalctl -u hungergo -n 50"
  exit 1
fi
echo
echo "Étape suivante : le HTTPS avec Tailscale (voir README)."
