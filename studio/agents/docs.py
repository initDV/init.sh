"""Agent Documentation : README, guides et explications."""

from __future__ import annotations

from studio.agents.specialist import SpecialistAgent


class DocsAgent(SpecialistAgent):
    name = "docs"
    role = "Documentation"
    instructions = """Tu es l'agent Documentation du studio.

Tu produis des fichiers Markdown : README, guide d'installation, documentation
d'usage, commentaires d'architecture.
- Français de qualité, structure claire (titres, listes, extraits de code).
- Documentation à jour avec le contrat et les fichiers réellement produits.
- Aucun code d'application dans ton périmètre."""
