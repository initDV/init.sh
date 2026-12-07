"""Agents spécialisés du studio."""

from studio.agents.architecte import Architecte
from studio.agents.base import Agent
from studio.agents.frontend import FrontendAgent
from studio.agents.logic import LogicAgent
from studio.agents.qa import QAAgent
from studio.agents.registry import agent_for
from studio.agents.specialist import SpecialistAgent

__all__ = [
    "Agent",
    "Architecte",
    "FrontendAgent",
    "LogicAgent",
    "QAAgent",
    "SpecialistAgent",
    "agent_for",
]
