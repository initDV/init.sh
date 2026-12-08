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

**Prérequis** : Linux, Python 3.11+, `pip`. Optionnel : `node` (vérifie les
`.js`), `python3` (vérifie les `.py`).

```bash
# Depuis la racine du dépôt
bash install.sh
```

Le script crée `.venv`, installe le studio (avec les extras `dev` et `tui`),
copie `.env.example` vers `.env`, puis affiche la marche à suivre. Équivalent
manuel :

```bash
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -e ".[dev,tui]"
cp .env.example .env
```

## Clés gratuites (une suffit)

Renseignez dans `.env` (jamais dans le chat, jamais versionné) :

| Fournisseur | Variable | Inscription |
|---|---|---|
| Groq | `STUDIO_GROQ_API_KEY` | https://console.groq.com/keys |
| OpenRouter | `STUDIO_OPENROUTER_API_KEY` | https://openrouter.ai/keys |
| Google AI Studio | `STUDIO_GOOGLE_API_KEY` | https://aistudio.google.com/apikey |

Plusieurs clés pour un même fournisseur (séparées par des virgules) sont
utilisées en rotation automatique.

## Tester

```bash
# 1. Vérifier la configuration (les clés ne sont jamais affichées)
.venv/bin/studio diagnostic

# 2. Boucle complète simulée, sans réseau ni clé (Architecte → agents → vérifs)
.venv/bin/studio selftest

# 3. Appel modèle réel à travers le routeur (nécessite une clé)
.venv/bin/studio selftest --reel

# 4. Un vrai projet, de bout en bout
.venv/bin/studio demande "une page web de présentation" --workspace studio_out/demo
.venv/bin/studio run --workspace studio_out/demo
.venv/bin/studio valider --workspace studio_out/demo
.venv/bin/studio watch --workspace studio_out/demo     # dashboard web
.venv/bin/studio tui --workspace studio_out/demo       # TUI (r, p, v, q)

# 5. Tests unitaires
.venv/bin/pytest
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

# Suivi
studio plan --workspace studio_out/mon-projet    # ordonnancement des tâches
studio status --workspace studio_out/mon-projet  # état de la session
studio logs --workspace studio_out/mon-projet    # journal (Boss, agents, vérifs)
studio valider --workspace studio_out/mon-projet # vérifier sans exécuter

# Visualisation
studio watch --workspace studio_out/mon-projet   # page web locale (port 8080)
studio watch --run --workspace studio_out/mon-projet  # exécute + visualise
studio tui --workspace studio_out/mon-projet     # TUI Textual (extra tui)
#   r = Relancer · p = Reprendre · v = Valider · q = Quitter

# La page web affiche les tâches (état en direct) et permet de
# « Relancer » ou « Reprendre » l'exécution depuis le navigateur.

# Reprise et gratuité
studio run --reprendre --workspace studio_out/mon-projet   # ne relance que l'inachevé
studio run --max-appels 20 --cache-dir ~/.cache/init-studio

# Projets multiples
studio projets                      # registre des projets (nom, version, dernier run)
studio projets --retirer demo       # retire un projet du registre
studio --state-dir /tmp/etat ...    # isole cache + registre
```

Chaque `demande`/`run`/`selftest` enregistre automatiquement le projet dans le
registre (par défaut `~/.cache/init-studio/projects.json`).

Le cache LLM persistant (défaut `~/.cache/init-studio`) réutilise les réponses
identiques : une reprise après interruption ne rappelle pas l'API. Plusieurs
clés par fournisseur (séparées par des virgules dans `.env`) sont utilisées en
rotation automatique.

`ARCHITECTURE.json` est généré dans le workspace et décrit le projet, les
agents, les fichiers et les tâches. Le détail d'un contrat : `studio demande`
affiche le plan ; le fichier JSON fait foi.

## Agents disponibles

Le registre associe le nom d'un agent du contrat à une spécialité :
`frontend` (HTML/CSS), `logic`/`js` (JavaScript), `backend`/`python` (Python),
`docs` (documentation), `qa`/`style` (qualité). Tout autre nom devient un
agent générique portant ce nom.

## Principes

- **Contrat unique** : schéma Pydantic strict, versionné, validé
  mécaniquement (pas de LLM dans la boucle de validation).
- **Hiérarchie stricte** : le Boss orchestre, tranche, vérifie.
- **Périmètre non négociable** : toute écriture hors zone lève une exception.
- **Économie de tokens** : chaque agent reçoit le contrat ciblé + sa tâche.

## Vérification avant un appel réel (ne affiche jamais les clés)
studio diagnostic            # clés présentes + modèle + joignabilité TLS
studio selftest --reel       # appel LLM réel via le routeur (bascule, cache)

# Test de bout en bout

```bash
# Sans clé : simulation complète (Architecte → agents → vérifications → reprise)
studio selftest --workspace studio_out/selftest

# Avec une clé dans .env : ajoute un appel LLM réel via le routeur
studio selftest --reel --workspace studio_out/selftest
```

## Tests unitaires

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
```
