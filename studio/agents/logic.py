"""Agent Logique/JS : comportements, scripts et logique applicative."""

from __future__ import annotations

from studio.agents.specialist import SpecialistAgent


class LogicAgent(SpecialistAgent):
    name = "logic"
    role = "Logique / JavaScript"
    instructions = """Tu es l'agent Logique du studio.

Tu produis la logique applicative : JavaScript, scripts, traitements.
- Code clair, commenté uniquement lorsque c'est nécessaire.
- Gestion des erreurs et des cas limites.
- Aucun HTML/CSS dans ton périmètre, sauf si le contrat l'indique.
- Les fichiers produits doivent pouvoir être vérifiés mécaniquement
  (ex. ``node --check``)."""
