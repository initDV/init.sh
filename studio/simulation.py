"""Fournisseur simulé pour les tests de bout en bout sans clé ni réseau.

Il joue à la fois l'Architecte (contrat JSON valide) et les agents
(Frontend / Logique) en inspectant le contexte du message. Aucun appel réseau,
aucun coût : c'est le « mode démo » du studio.
"""

from __future__ import annotations

import json
from typing import Any

from studio.providers import LLMProvider

CONTRAT_SIMULE: dict[str, Any] = {
    "version": 1,
    "name": "demo-selftest",
    "description": "Scénario simulé de bout en bout",
    "stack": ["html", "css", "javascript"],
    "agents": [
        {"name": "frontend", "role": "HTML/CSS", "allowed_paths": ["web/**"]},
        {"name": "logic", "role": "Logique JavaScript", "allowed_paths": ["src/**"]},
    ],
    "files": [
        {"path": "web/index.html", "owner": "frontend", "description": "Accueil"},
        {"path": "web/styles.css", "owner": "frontend", "description": "Styles"},
        {"path": "src/app.js", "owner": "logic", "description": "Interactions"},
    ],
    "tasks": [
        {
            "id": "t1",
            "title": "Page et styles",
            "agent": "frontend",
            "files": ["web/index.html", "web/styles.css"],
            "acceptance": ["test -f web/index.html", "test -f web/styles.css"],
        },
        {
            "id": "t2",
            "title": "Interactions",
            "agent": "logic",
            "files": ["src/app.js"],
            "depends_on": ["t1"],
            "acceptance": ["test -f src/app.js"],
        },
    ],
    "acceptance": ["la page se sert sans erreur"],
}

FICHIERS_SIMULES: dict[str, dict[str, str]] = {
    "frontend": {
        "web/index.html": (
            "<!doctype html>\n"
            "<html lang=\"fr\">\n"
            "<head>\n"
            "  <meta charset=\"utf-8\">\n"
            "  <title>Présentation</title>\n"
            "  <link rel=\"stylesheet\" href=\"styles.css\">\n"
            "</head>\n"
            "<body>\n"
            "  <header><h1>Bonjour</h1></header>\n"
            "  <main><p>Page produite par l'agent Frontend du studio.</p></main>\n"
            "  <script src=\"../src/app.js\"></script>\n"
            "</body>\n"
            "</html>\n"
        ),
        "web/styles.css": (
            "body { font-family: system-ui, sans-serif; margin: 2rem; }\n"
            "h1 { color: #2563eb; }\n"
        ),
    },
    "logic": {
        "src/app.js": (
            "document.addEventListener('DOMContentLoaded', () => {\n"
            "  console.log('studio prêt');\n"
            "});\n"
        ),
    },
}


class SimulatedProvider(LLMProvider):
    """Répond au Architecte et aux agents sans réseau."""

    name = "simulation"
    model = "simule-1"

    def __init__(self) -> None:
        self.appels = 0

    def _reponse(self, texte: str):
        from studio.providers import ChatResult

        return ChatResult(text=texte, provider=self.name, model=self.model)

    async def complete(
        self,
        messages,
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        use_cache: bool = True,
    ):
        self.appels += 1
        tout = "\n".join(m.content for m in messages)

        if "Tu es l'Architecte" in tout:
            return self._reponse(
                "```json\n"
                + json.dumps(CONTRAT_SIMULE, ensure_ascii=False, indent=2)
                + "\n```"
            )

        for agent, fichiers in FICHIERS_SIMULES.items():
            if f'"nom": "{agent}"' in tout:
                return self._reponse(
                    json.dumps(
                        {
                            "files": [
                                {"path": p, "content": c}
                                for p, c in fichiers.items()
                            ]
                        },
                        ensure_ascii=False,
                    )
                )
        return self._reponse(
            json.dumps({"files": []}, ensure_ascii=False)
        )
