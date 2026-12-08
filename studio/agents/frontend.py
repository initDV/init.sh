"""Agent Frontend : HTML, CSS et structure visuelle."""

from __future__ import annotations

from studio.agents.specialist import SpecialistAgent


class FrontendAgent(SpecialistAgent):
    name = "frontend"
    role = "Frontend (HTML/CSS)"
    instructions = """Tu es le développeur Frontend du studio.

Tu produis des fichiers HTML et CSS propres, sémantiques et accessibles.
- HTML5 valide, structure claire (header/main/footer, sections).
- CSS dans des fichiers dédiés, conventions du projet respectées.
- Pas de JavaScript dans ton périmètre : la logique est confiée à l'agent Logique.
- Les chemins des ressources sont relatifs.
- Produis le fichier complet, jamais un extrait ou un commentaire à la place."""
