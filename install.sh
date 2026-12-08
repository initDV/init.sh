#!/usr/bin/env bash
# Installation du studio (Linux, Python 3.11+).
# Usage : bash install.sh
set -euo pipefail
cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"

echo "==> Vérification de Python"
if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "Python 3 introuvable. Installez Python 3.11+ (ex. : sudo apt install python3 python3-venv)." >&2
    exit 1
fi
if ! "$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
    echo "Python 3.11+ requis (trouvé : $("$PYTHON" --version))." >&2
    exit 1
fi
echo "    $("$PYTHON" --version)"

echo "==> Environnement virtuel"
if [ ! -d .venv ]; then
    "$PYTHON" -m venv .venv
fi
.venv/bin/pip install --upgrade pip >/dev/null

echo "==> Dépendances"
.venv/bin/pip install -e ".[dev,tui]" >/dev/null
echo "    installé."

echo "==> Configuration"
if [ ! -f .env ]; then
    cp .env.example .env
    echo "    .env créé depuis .env.example (clé encore vide)."
else
    echo "    .env déjà présent (non modifié)."
fi

echo
echo "Installation terminée."
echo
echo "1) Renseignez au moins une clé gratuite dans .env :"
echo "     Groq         https://console.groq.com/keys"
echo "     OpenRouter   https://openrouter.ai/keys"
echo "     Google AI    https://aistudio.google.com/apikey"
echo
echo "2) Vérifiez (les clés ne sont jamais affichées) :"
echo "     .venv/bin/studio diagnostic"
echo
echo "3) Testez :"
echo "     .venv/bin/studio selftest --reel     # appel modèle réel"
echo "     .venv/bin/studio demande \"une page web de présentation\" --workspace studio_out/demo"
echo "     .venv/bin/studio watch --workspace studio_out/demo"
