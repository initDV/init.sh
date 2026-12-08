"""Agent spécialiste : produit des fichiers pour une tâche de son périmètre.

Format de sortie imposé (JSON)::

    {"files": [{"path": "web/index.html", "content": "..."}, ...]}

Tout fichier hors du périmètre de l'agent sera rejeté mécaniquement par le
workspace (``OutOfScopeError``) : la tâche échoue.
"""

from __future__ import annotations

import json
from typing import Any

from studio.agents.architecte import extract_json_object
from studio.agents.base import Agent
from studio.agents.context import contract_context
from studio.contract import Architecture, TaskSpec
from studio.providers import SYSTEM, USER, ChatMessage


class FileProductionError(Exception):
    """La réponse de l'agent n'est pas une production de fichiers exploitable."""


def extract_files(text: str) -> dict[str, str]:
    """Extrait ``{"files": [...]}`` et retourne ``{chemin: contenu}``."""
    try:
        data = extract_json_object(text)
    except Exception as exc:
        raise FileProductionError(str(exc)) from exc

    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, list) or not files:
        raise FileProductionError("format attendu : {\"files\": [{\"path\", \"content\"}]}")

    produits: dict[str, str] = {}
    for item in files:
        if not isinstance(item, dict):
            raise FileProductionError("chaque fichier doit être un objet")
        path = item.get("path")
        content = item.get("content")
        if not isinstance(path, str) or not path:
            raise FileProductionError("chemin de fichier manquant ou invalide")
        if not isinstance(content, str):
            raise FileProductionError(f"contenu invalide pour {path!r}")
        produits[path] = content
    if not produits:
        raise FileProductionError("aucun fichier produit")
    return produits


class SpecialistAgent(Agent):
    """Agent d'exécution (Frontend, Logique/JS, Style/QA...)."""

    name = "specialiste"
    role = "exécution"
    instructions = ""
    format_sortie = (
        'Réponds UNIQUEMENT par un objet JSON :\n'
        '{"files": [{"path": "chemin/relatif", "content": "contenu complet"}]}\n'
        "Aucun commentaire, aucun bloc de code hors JSON."
    )

    def prompt_system(self) -> str:
        return f"{self.instructions}\n\n{self.format_sortie}"

    async def produce(
        self,
        task: TaskSpec,
        contract: Architecture,
        *,
        feedback: list[str] | None = None,
    ) -> dict[str, str]:
        """Appelle le LLM et retourne les fichiers produits (non écrits).

        ``feedback`` contient les échecs de vérification à corriger.
        """
        contexte = contract_context(contract, task)
        agent = contexte["agent"]
        consignes = [
            f"Tu es l'agent {agent['nom']} ({agent['role']}).",
            f"Périmètre STRICT : tu ne peux écrire QUE dans : "
            f"{', '.join(agent['chemins_autorises']) or 'aucun'}.",
            "Chaque fichier produit doit être dans ton périmètre.",
        ]
        messages = [
            ChatMessage(SYSTEM, self.prompt_system()),
            ChatMessage(USER, json.dumps(contexte, ensure_ascii=False, indent=2)),
            ChatMessage(USER, "\n".join(consignes)),
        ]
        if feedback:
            messages.append(
                ChatMessage(
                    USER,
                    "La vérification a échoué. Corrige les problèmes suivants :\n"
                    + "\n".join(f"- {p}" for p in feedback)
                    + "\nRenvoie les fichiers corrigés au même format JSON.",
                )
            )
        text = await self.complete(
            messages, temperature=0.1, max_tokens=8000, use_cache=not feedback
        )
        return extract_files(text)
