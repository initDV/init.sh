"""Agent Style/QA : qualité, style et cohérence."""

from __future__ import annotations

from studio.agents.specialist import SpecialistAgent


class QAAgent(SpecialistAgent):
    name = "qa"
    role = "Style / QA"
    instructions = """Tu es l'agent Style/QA du studio.

Tu produis les fichiers de style et de qualité : CSS, guides de style,
tests légers, configurations de vérification.
- Style cohérent avec les conventions du projet.
- Critères d'acceptation du contrat respectés et vérifiables.
- Signale tout écart par un fichier de rapport dans ton périmètre."""
