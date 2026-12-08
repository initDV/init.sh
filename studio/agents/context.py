"""Contexte ciblé envoyé aux agents (économie de tokens).

Un agent reçoit uniquement : l'extrait de contrat le concernant + sa tâche.
Jamais la conversation entière, jamais les fichiers des autres agents.
"""

from __future__ import annotations

from typing import Any

from studio.contract import Architecture, TaskSpec


def contract_context(contract: Architecture, task: TaskSpec) -> dict[str, Any]:
    agent = next((a for a in contract.agents if a.name == task.agent), None)
    return {
        "projet": {
            "nom": contract.name,
            "description": contract.description,
            "stack": contract.stack,
        },
        "conventions": contract.conventions,
        "agent": {
            "nom": task.agent,
            "role": agent.role if agent else "",
            "instructions": agent.instructions if agent else "",
            "chemins_autorises": agent.allowed_paths if agent else [],
        },
        "tache": {
            "id": task.id,
            "titre": task.title,
            "description": task.description,
            "fichiers": task.files,
            "critères": task.acceptance,
            "dépendances": task.depends_on,
        },
        "critères_généraux": contract.acceptance,
    }
