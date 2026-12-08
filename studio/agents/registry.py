"""Registre des agents : associe un nom du contrat à une classe d'agent."""

from __future__ import annotations

from studio.agents.backend import BackendAgent
from studio.agents.base import Agent
from studio.agents.docs import DocsAgent
from studio.agents.frontend import FrontendAgent
from studio.agents.logic import LogicAgent
from studio.agents.qa import QAAgent
from studio.agents.specialist import SpecialistAgent
from studio.providers import Router

_SPECIALISTS = {
    "frontend": FrontendAgent,
    "front": FrontendAgent,
    "html": FrontendAgent,
    "css": FrontendAgent,
    "logic": LogicAgent,
    "logique": LogicAgent,
    "logique/js": LogicAgent,
    "js": LogicAgent,
    "script": LogicAgent,
    "backend": BackendAgent,
    "python": BackendAgent,
    "api": BackendAgent,
    "docs": DocsAgent,
    "documentation": DocsAgent,
    "readme": DocsAgent,
    "qa": QAAgent,
    "style": QAAgent,
    "test": QAAgent,
    "tests": QAAgent,
}


def agent_for(name: str, router: Router) -> Agent:
    """Retourne l'agent adapté au nom du contrat (agent générique sinon)."""
    key = name.strip().lower()
    cls = _SPECIALISTS.get(key, SpecialistAgent)
    agent = cls(router)
    if cls is SpecialistAgent:
        agent.name = name
        agent.role = name
    return agent
