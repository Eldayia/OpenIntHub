#!/bin/sh
# Exporte le catalogue OpenINT Hub en markdown vers un coffre Obsidian.
# Sens unique : chaque execution ecrase le dossier OSINT/ du coffre.
#
# Variables d'environnement requises :
#   VAULT_DIR      chemin du coffre Obsidian (ex. /home/user/Obsidian/Coffre)
#   OPENINT_URL    URL publique du Hub (ex. https://osint.example.com)
#   OPENINT_TOKEN  jeton API avec le scope sources:read
#
# Usage :
#   VAULT_DIR=... OPENINT_URL=... OPENINT_TOKEN=... ./example-export.sh

set -eu

command -v curl >/dev/null 2>&1 || { echo "Erreur : curl est requis." >&2; exit 1; }
command -v unzip >/dev/null 2>&1 || { echo "Erreur : unzip est requis." >&2; exit 1; }

: "${VAULT_DIR:?VAULT_DIR doit etre defini (chemin du coffre Obsidian)}"
: "${OPENINT_URL:?OPENINT_URL doit etre defini (ex. https://osint.example.com)}"
: "${OPENINT_TOKEN:?OPENINT_TOKEN doit etre defini (jeton avec le scope sources:read)}"

# On retire un eventuel slash final pour eviter une URL en double slash.
OPENINT_URL="${OPENINT_URL%/}"

TARGET_DIR="$VAULT_DIR/OSINT"
ZIP_FILE="$(mktemp)"
trap 'rm -f "$ZIP_FILE"' EXIT

echo "Telechargement de l'export markdown depuis $OPENINT_URL ..."
curl -sf -H "Authorization: Bearer $OPENINT_TOKEN" \
    "$OPENINT_URL/api/v1/export?format=markdown" -o "$ZIP_FILE"

mkdir -p "$TARGET_DIR"

echo "Extraction dans $TARGET_DIR ..."
unzip -o "$ZIP_FILE" -d "$TARGET_DIR"

echo "Termine : $TARGET_DIR (dossier OSINT/ ecrase, notes locales perdues)."
