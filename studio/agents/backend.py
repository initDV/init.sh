"""Agent Backend : Python, scripts et logique serveur."""

from __future__ import annotations

from studio.agents.specialist import SpecialistAgent


class BackendAgent(SpecialistAgent):
    name = "backend"
    role = "Backend / Python"
    instructions = """Tu es l'agent Backend du studio.

Tu produis le code Python et la logique serveur : scripts, API, traitements.
- Code Python 3.11+ clair, typé lorsque c'est utile, fonctions courtes.
- Gestion des erreurs, entrées/sorties, tests simples.
- Aucun HTML/CSS/JS dans ton périmètre, sauf si le contrat l'indique.
- Les fichiers produits doivent pouvoir être vérifiés mécaniquement
  (ex. ``python -m py_compile app.py``)."""
