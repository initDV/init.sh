# Feuille de route — Studio de développement piloté par agents IA

> Application native Linux (Python) qui orchestre une petite équipe d'agents IA
> (Boss, Architecte, Frontend, Logique/JS, Style/QA) à partir d'un contrat unique
> `ARCHITECTURE.json`. Gratuité permanente, pilotage terminal, vérifications
> systématiques avant livraison.

## État d'avancement

| Jalon | Statut | Contenu |
|---|---|---|
| J0 Fondations | ✅ terminé | `pyproject.toml`, config `.env`, CLI `demande`/`info` |
| J1 Routeur gratuit | ✅ terminé | Groq / OpenRouter / Google, bascule 429/5xx, cache, `studio ask` |
| J2 Contrat | ✅ terminé | schéma Pydantic strict, versionné, validation mécanique |
| J3 Architecte | ✅ terminé | production du contrat + boucle de correction bornée |
| J4 Découpage | ✅ terminé | ordonnancement topologique, concurrence, suivi d'état |
| J5 Agents + périmètre | ✅ terminé | Frontend/Logique/QA, workspace à périmètre durci (exception) |
| J6 Vérifications | ✅ terminé | fichiers, critères d'acceptation, syntaxe, réaffectation bornée |
| J7 Pilotage terminal | ✅ terminé | `demande`, `run`, `plan`, `valider`, `status`, `logs`, session persistée |
| J8 Visualisation | ✅ terminé | `studio watch` (mini-web stdlib), `studio tui` (Textual) |
| J9 Robustesse | ✅ terminé | cache persistant, quotas, rotation de clés, `run --reprendre` |

---

## 1. Vision et principes

- **Un seul contrat** (`ARCHITECTURE.json`) décrit le produit à construire, les
  conventions, la structure et les responsabilités. Toute l'équipe le lit ; le
  Boss le valide.
- **Contrat formel et mécanique** : schéma **Pydantic strict**, **numéro de
  version**, validation **purement mécanique** par le Boss (aucune
  interprétation). C'est le jalon 2, au même niveau d'importance que le
  routeur de providers.
- **Hiérarchie stricte** : le Boss orchestre, tranche et vérifie ; les agents
  exécutent dans un périmètre de fichiers explicite.
- **Périmètre non négociable** : un agent qui tente d'écrire hors de sa zone
  **échoue durement** (exception / rejet de la tâche). Pas de simple
  « encouragement » via le prompt.
- **Tâches découpées et vérifiables** : chaque tâche possède des critères
  d'acceptation testables (compilation, tests, lint).
- **Gratuité permanente** : routage multi-fournisseurs gratuits, prompts
  minimalistes, cache, reprise sur erreur.
- **Contrôle utilisateur** : chaque grande étape (validation du contrat,
  distribution, livraison) est visible et peut être interrompue.

## 2. Pile technique

| Domaine | Choix |
|---|---|
| Langage | Python 3.11+ |
| Orchestration | `asyncio` |
| CLI | `argparse` / `click` |
| TUI | `textual` (plus tard) |
| Vue web locale | petit serveur `aiohttp`/`http.server` (optionnel) |
| Providers LLM | Groq, OpenRouter, Google AI Studio (Genai), via `openai`-compatible ou SDK natifs |
| Validation contrat | JSON Schema (`jsonschema`) |
| Config | TOML (`pyproject.toml`) + `.env` |

## 3. Structure cible du projet

```
init.sh/
├── ARCHITECTURE.json          # contrat du projet en cours (généré par l'Architecte)
├── ROADMAP.md                 # ce fichier
├── pyproject.toml
├── README.md
├── .env.example               # clés API (aucun secret versionné)
├── studio/
│   ├── __main__.py            # point d'entrée CLI
│   ├── config.py              # config, providers, quotas
│   ├── providers.py           # routeur multi-fournisseurs gratuits
│   ├── contract.py            # chargement/validation d'ARCHITECTURE.json
│   ├── orchestrator.py        # le Boss
│   ├── agents/
│   │   ├── base.py            # Agent (contrat + instructions + tooling)
│   │   ├── architecte.py
│   │   ├── frontend.py
│   │   ├── logic.py           # Logique/JS
│   │   └── qa.py              # Style/QA
│   ├── tasks.py               # découpage, affectation, suivi d'état
│   ├── verifier.py            # compilation, tests, lint, critères d'acceptation
│   ├── workspace.py           # périmètre de fichiers, sandbox
│   └── ui/
│       ├── cli.py
│       ├── tui.py             # plus tard
│       └── web.py             # visualisation locale, optionnelle
└── tests/
```

## 4. Phases et jalons

Chaque jalon est **vérifiable** (critère d'acceptation concret).

### Phase 0 — Fondations (Jalon 0)
- Dépôt initialisé, `pyproject.toml`, README.
- CLI minimale : `studio demande "créer une page web"` (affiche juste la demande).
- Gestion de la configuration et des clés (`.env`, `.env.example`).
- **Critère** : `studio --help` et `studio demande ...` fonctionnent.

### Phase 1 — Fournisseurs gratuits et routeur (Jalon 1) — **priorité critique**
> Au même niveau que le contrat : sans routeur solide, impossible de tester la
> suite de façon fiable et gratuite.

- Abstraction `LLMProvider` (chat completion, streaming non requis).
- Implémentations : Groq, OpenRouter, Google AI Studio.
- Routeur : sélection du provider par priorité, **bascule automatique** sur
  `429/5xx`, suivi de quota minimal, **cache** de réponses identiques.
- **Critère** : un appel simple fonctionne, et une erreur 429 simulée déclenche
  la bascule sans perdre la requête.

### Phase 2 — Le contrat `ARCHITECTURE.json` (Jalon 2) — **priorité critique**
- **Schéma Pydantic strict** : nom, description, version, stack, arborescence,
  conventions, rôles, tâches, critères d'acceptation.
- **Numéro de version** obligatoire ; toute mise à jour incrémente la version.
- **Validation purement mécanique** par le Boss : pas d'interprétation, pas de
  LLM dans la boucle de validation.
- Module `contract.py` : chargement, validation, erreurs explicites.
- **Critère** : un contrat valide est accepté ; un contrat invalide est refusé
  avec un message d'erreur précis.

### Phase 3 — L'Architecte (Jalon 3)
- Agent Architecte : génère/met à jour `ARCHITECTURE.json` à partir de la demande.
- Boss valide le contrat (schéma + checklist cohérence) ; sinon il demande une
  correction (boucle bornée, ex. 3 itérations).
- **Critère** : à partir d'une demande simple, un contrat valide est produit et
  accepté ; une incohérence provoque une correction.

### Phase 4 — Le Boss et le découpage (Jalon 4)
- Découpage du contrat en tâches par agent, avec périmètre de fichiers et
  critères d'acceptation.
- File de tâches `asyncio`, suivi d'état (pending/running/blocked/done/failed).
- **Critère** : une demande multi-fichiers produit un plan de tâches lisible et
  ordonné (dépendances respectées).

### Phase 5 — Les agents exécutants (Jalon 5)
- Agent `base.py` : contexte = extrait du contrat + instructions de rôle +
  périmètre de fichiers (économie de tokens).
- Agents Frontend, Logique/JS, Style/QA.
- Les agents écrivent dans le workspace du projet cible (pas dans le dépôt du
  studio, sauf si la demande le précise).
- **Périmètre renforcé mécaniquement** : le workspace lève une **exception**
  (rejet de la tâche) si un chemin sort de la zone assignée. Aucun contournement
  possible par le prompt.
- **Critère** : chaque agent produit les fichiers de son périmètre, et **uniquement**
  les siens ; une écriture hors zone échoue durement et est journalisée.

### Phase 6 — Vérifications (Jalon 6)
- `verifier.py` : compilation/interprétation, exécution des tests, lint, et
  contrôle des critères d'acceptation du contrat.
- Blocage de la livraison si un critère échoue ; le Boss réaffecte la tâche
  fautive (boucle bornée).
- **Critère** : un code cassé ne peut pas être livré ; une correction est
  réaffectée automatiquement.

### Phase 7 — Pilotage terminal (Jalon 7)
- CLI complète : `demande`, `plan`, `run`, `status`, `logs`, `valider`.
- Sorties claires, reprise de session, arrêt propre (Ctrl+C).
- **Critère** : un utilisateur peut lancer, suivre, arrêter une session complète
  depuis le terminal.

### Phase 8 — Visualisation optionnelle (Jalon 8)
- TUI Textual légère (Boss + agents « au travail »).
- Mini-serveur web local (optionnel) pour une vue navigateur.
- **Critère** : la progression des agents est visible en temps réel.

### Phase 9 — Robustesse et gratuité (Jalon 9)
- Quotas par clé, rotation, cache persistant, prompts compactés.
- Rejouabilité : reprise après interruption sans rappeler inutilement.
- **Critère** : le coût reste nul sur une session typique ; une interruption
  permet une reprise.

## 4bis. MVP

Le MVP (« une demande simple saisie au terminal → contrat validé → exécution →
vérification → livraison, sans frais, avec arrêt et reprise ») est **atteint**
par les jalons 0 à 9.

Un **test de bout en bout** est fourni : `studio selftest` (simulation complète
sans réseau) et `studio selftest --reel` (ajoute un appel LLM réel si une clé
est présente dans `.env`). Il reste à éprouver la boucle avec au moins une clé
gratuite réelle (le sandbox n'a ni accès réseau vers les API LLM ni clé).

## 4ter. Prolongations (après le MVP)

| Prolongation | Statut | Contenu |
|---|---|---|
| Agents Backend/Python et Documentation | ✅ fait | `BackendAgent`, `DocsAgent`, registre étendu |
| Dashboard web enrichi | ✅ fait | tâches en direct, boutons Relancer / Reprendre (`POST /api/action`) |
| TUI enrichie (commandes clavier) | ⬜ possible | valider, reprendre, navigation |
| Projets multiples / file de demandes | ⬜ possible | plusieurs contrats, priorités |

## 5. Ordre de réalisation recommandé

```
J0 → J1 → J2 → J3 → J4 → J5 → J6 → J7 → J8 → J9
```

Les jalons 0 à 3 forment le cœur (contrat + fournisseurs). Les jalons 4 à 6
apportent la valeur (exécution fiable). Les jalons 7 à 9 polissent l'usage.

## 6. Risques et parades

| Risque | Parade |
|---|---|
| Coût / quotas | routage + cache + prompts ciblés ; pas de rappel du contrat entier |
| Hallucinations | schéma Pydantic strict, validation mécanique, critères testables |
| Dépassement de périmètre | périmètre de fichiers par tâche + **exception** si écriture hors zone |
| Agents qui se contredisent | contrat unique + validation centrale |
| Dépendance à un provider | abstraction + bascule automatique |
| Boucles infinies | bornes (itérations, réaffectations) partout |

## 7. Définition de « terminé » (MVP)

Un utilisateur saisit une demande simple (ex. « une page web de présentation »),
le studio produit un contrat validé, découpe le travail, l'exécute, vérifie, et
livre le résultat — le tout depuis le terminal, sans frais, avec possibilité
d'arrêt et de reprise.
