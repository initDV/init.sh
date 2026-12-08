"""Architecte : produit le contrat ``ARCHITECTURE.json`` à partir de la demande.

L'Architecte ne renvoie que du JSON conforme au schéma. La validation réelle
est effectuée mécaniquement par ``studio.contract`` (et non par le LLM).
"""

from __future__ import annotations

import json
import re
from typing import Any

from studio.agents.base import Agent
from studio.contract import Architecture, validate_architecture
from studio.providers import SYSTEM, USER, ChatMessage

ARCHITECT_SYSTEM = """Tu es l'Architecte d'un studio de développement piloté par des agents IA.

Ta mission : transformer la demande de l'utilisateur en un contrat JSON strict,
conforme EXACTEMENT au schéma suivant. Tu ne réponds QUE par ce JSON (aucun
commentaire, aucune explication around).

Schéma du contrat (objet JSON racine) :
- version : entier >= 1 (obligatoire, incrémenté à chaque révision)
- name : chaîne, nom court du projet (kebab-case)
- description : chaîne, une phrase
- stack : liste de chaînes (technologies)
- root : chaîne, racine du projet (défaut ".")
- conventions : objet {clé: valeur}, conventions de nommage et de style
- agents : liste d'objets {name, role, allowed_paths: [motifs], instructions}
- files : liste d'objets {path, owner, description}
- tasks : liste d'objets {id, title, agent, description, files: [chemins],
          depends_on: [ids de tâches], acceptance: [critères testables]}
- acceptance : liste de chaînes (critères globaux)

Règles strictes (non négociables) :
1. Chaque fichier a UN SEUL propriétaire (``owner``).
2. Chaque tâche ne peut toucher que des fichiers de son agent, et chaque chemin
   doit correspondre à un motif de ``allowed_paths`` de cet agent.
3. Chaque chemin de tâche doit apparaître dans la liste ``files``.
4. Les dépendances ``depends_on`` référencent des ``id`` de tâches existants,
   sans cycle, et respectent un ordre de réalisation logique.
5. Les chemins sont relatifs, sans ``..``, sans absolu.
6. Les agents doivent couvrir l'ensemble des fichiers : pas de fichier orphelin.
7. Les critères d'acceptation doivent être testables mécaniquement
   (ex. ``node --check src/app.js``, ``python -m py_compile app.py``).
8. Découpage par spécialité : Frontend (HTML/CSS), Logique/JS, Style/QA, etc.
   Adapte les agents au besoin, mais chacun reste propriétaire exclusif de ses
   fichiers.
9. Contrat minimal et réaliste : ne crée pas de fichiers inutiles.
"""


class ContractParseError(Exception):
    """La réponse de l'Architecte n'est pas un JSON exploitable."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def extract_json_object(text: str) -> dict[str, Any]:
    """Extrait le premier objet JSON d'un texte (bloc ```json ou accolades)."""
    text = text.strip()

    blocks = re.findall(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL)
    candidates = [b.strip() for b in blocks] + [text]

    for candidate in candidates:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start == -1 or end == -1 or end < start:
            continue
        fragment = candidate[start : end + 1]
        try:
            data = json.loads(fragment)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data
    extrait = text[:200].replace("\n", " ")
    raise ContractParseError(f"aucun objet JSON exploitable dans : {extrait!r}")


class Architecte(Agent):
    name = "architecte"
    role = "Conception et contrat d'architecture"

    def prompt_system(self) -> str:
        return ARCHITECT_SYSTEM

    async def produce_contract(
        self,
        demande: str,
        *,
        existing: Architecture | None = None,
        feedback: list[str] | None = None,
    ) -> tuple[Architecture | None, list[str]]:
        """Produit (ou corrige) un contrat. Retourne ``(contrat, problèmes)``.

        ``contrat`` est ``None`` si le LLM n'a pas fourni de JSON exploitable ;
        ``problèmes`` décrit les erreurs à corriger.
        """
        messages: list[ChatMessage] = [
            ChatMessage(SYSTEM, self.prompt_system())
        ]

        if feedback:
            entete = f"Demande initiale : {demande}\n\n"
            si_existant = (
                f"Voici le contrat actuel (version {existing.version}) :\n"
                f"{existing.model_dump_json(indent=2, ensure_ascii=False)}\n\n"
                if existing is not None
                else ""
            )
            user = (
                entete
                + si_existant
                + "La réponse précédente a été refusée. Problèmes à corriger "
                "(obligatoires) :\n"
                + "\n".join(f"- {p}" for p in feedback)
                + "\n\nRenvoie le contrat corrigé complet, avec la version "
                "incrémentée. JSON uniquement."
            )
        else:
            user = (
                f"Demande : {demande}\n\n"
                "Produis le contrat JSON. JSON uniquement."
            )
        messages.append(ChatMessage(USER, user))

        text = await self.complete(
            messages, temperature=0.0, max_tokens=4000, use_cache=not feedback
        )

        try:
            data = extract_json_object(text)
        except ContractParseError as exc:
            return None, [exc.message]

        try:
            arch = Architecture.model_validate(data)
        except Exception as exc:
            return None, [f"schéma invalide : {exc}"]

        problems = validate_architecture(arch)
        return arch, problems
