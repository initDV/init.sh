# init.sh — Studio de développement piloté par agents IA

Application native Linux (Python) qui orchestre une petite équipe d'agents IA —
un **Boss**, un **Architecte**, des agents **Frontend**, **Logique/JS** et
**Style/QA** — à partir d'un contrat unique `ARCHITECTURE.json`.

- Gratuité permanente : routage multi-fournisseurs gratuits (Groq, OpenRouter,
  Google AI Studio), cache de réponses, prompts ciblés.
- Pilotage terminal, vérifications mécaniques avant livraison.
- Périmètre durci : un agent ne peut pas écrire hors de sa zone (exception).

Feuille de route : [ROADMAP.md](ROADMAP.md)

## Installation

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
cp .env.example .env   # renseignez au moins une clé gratuite
```

## Configuration (gratuite)

Au moins une clé dans `.env` :

```bash
STUDIO_PROVIDER_PRIORITY=groq,openrouter,google
STUDIO_GROQ_API_KEY=...        # https://console.groq.com
STUDIO_OPENROUTER_API_KEY=...  # https://openrouter.ai/keys
STUDIO_GOOGLE_API_KEY=...      # https://aistudio.google.com/apikey
```

## Utilisation

```bash
studio info                          # configuration détectée
studio ask "Explique-moi bash"       # test du routeur (un appel réel)

# 1. L'Architecte produit le contrat, le Boss le valide (corrections bornées)
studio demande "une page web de présentation" --workspace studio_out/mon-projet

# 2. Les agents exécutent, le Boss vérifie (fichiers, critères, syntaxe)
studio run --workspace studio_out/mon-projet
```

`ARCHITECTURE.json` est généré dans le workspace et décrit le projet, les
agents, les fichiers et les tâches. Le détail d'un contrat : `studio demande`
affiche le plan ; le fichier JSON fait foi.

## Principes

- **Contrat unique** : schéma Pydantic strict, versionné, validé
  mécaniquement (pas de LLM dans la boucle de validation).
- **Hiérarchie stricte** : le Boss orchestre, tranche, vérifie.
- **Périmètre non négociable** : toute écriture hors zone lève une exception.
- **Économie de tokens** : chaque agent reçoit le contrat ciblé + sa tâche.

## Tests

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
```
