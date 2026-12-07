"""Socle commun des agents : rôle, instructions et accès au routeur LLM.

Un agent ne reçoit que **le contrat + des instructions ciblées** (jamais la
conversation entière) : c'est le principe d'économie de tokens.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from studio.providers import ChatMessage, Router


class Agent(ABC):
    """Agent spécialisé piloté par un routeur LLM."""

    name: str = "agent"
    role: str = ""
    instructions: str = ""

    def __init__(self, router: Router) -> None:
        self.router = router

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        use_cache: bool = True,
    ) -> str:
        """Appelle le routeur et retourne le texte brut de la réponse.

        ``use_cache=False`` force un nouvel appel (utile pour une correction).
        """
        result = await self.router.complete(
            messages, temperature=temperature, max_tokens=max_tokens, use_cache=use_cache
        )
        return result.text

    @abstractmethod
    def prompt_system(self) -> str:
        """Instructions de rôle, dérivées du contrat partagé."""
