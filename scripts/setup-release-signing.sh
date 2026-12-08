#!/usr/bin/env bash
# One-time setup: create the Companion release keystore and store it as GitHub Actions secrets.
# Run on your own computer. Nothing is printed or uploaded except the four secrets (via `gh`).
# Needs: keytool (any JDK), base64, gh (GitHub CLI, logged in: `gh auth login`).
set -euo pipefail

REPO="${REPO:-V0val0x/DroidPath}"
ALIAS="${DROIDPATH_KEY_ALIAS:-droidpath}"
OUT="${1:-$HOME/droidpath-release.jks}"

command -v keytool >/dev/null || { echo "keytool not found: install a JDK (brew install openjdk@17)"; exit 1; }
command -v gh >/dev/null || { echo "gh not found: brew install gh && gh auth login"; exit 1; }
[ -e "$OUT" ] && { echo "$OUT already exists, refusing to overwrite it."; exit 1; }

read -r -s -p "Choose a keystore password (min 8 chars; save it in your password manager): " PASS; echo
read -r -s -p "Repeat it: " PASS2; echo
[ "$PASS" = "$PASS2" ] || { echo "Passwords differ."; exit 1; }
[ "${#PASS}" -ge 8 ] || { echo "Too short."; exit 1; }

keytool -genkeypair -keystore "$OUT" -alias "$ALIAS" -keyalg RSA -keysize 4096 -validity 10000 \
  -storepass "$PASS" -keypass "$PASS" -dname "CN=DroidPath, O=DroidPath, C=AT"

base64 < "$OUT" | tr -d '\n' | gh secret set DROIDPATH_KEYSTORE_BASE64 --repo "$REPO"
printf '%s' "$PASS" | gh secret set DROIDPATH_KEYSTORE_PASSWORD --repo "$REPO"
printf '%s' "$ALIAS" | gh secret set DROIDPATH_KEY_ALIAS --repo "$REPO"
printf '%s' "$PASS" | gh secret set DROIDPATH_KEY_PASSWORD --repo "$REPO"

echo
echo "Done. Four secrets set on $REPO."
echo "BACK UP $OUT now (password manager + a USB stick). If it is lost, installed users cannot update the app."
