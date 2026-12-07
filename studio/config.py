"""Configuration du studio : variables d'environnement et clés des fournisseurs.

Aucune clé n'est requise pour utiliser la CLI hors-ligne (Jalon 0). Les clés
sont lues depuis l'environnement ou un fichier ``.env`` à la racine.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # python-dotenv est une dépendance déclarée, mais on reste robuste.
    from dotenv import load_dotenv
except Exception:  # pragma: no cover - dotenv manquant
    def load_dotenv(*_args, **_kwargs):  # type: ignore[no-redef]
        return False


PROVIDER_ENVS: dict[str, tuple[str, str]] = {
    # provider -> (variable de clé, variable de modèle)
    "groq": ("STUDIO_GROQ_API_KEY", "STUDIO_GROQ_MODEL"),
    "openrouter": ("STUDIO_OPENROUTER_API_KEY", "STUDIO_OPENROUTER_MODEL"),
    "google": ("STUDIO_GOOGLE_API_KEY", "STUDIO_GOOGLE_MODEL"),
}

DEFAULT_MODELS: dict[str, str] = {
    "groq": "llama-3.3-70b-versatile",
    "openrouter": "meta-llama/llama-3.3-70b-instruct",
    "google": "gemini-1.5-flash",
}

DEFAULT_PRIORITY = ("groq", "openrouter", "google")


@dataclass(frozen=True)
class Config:
    """Configuration immuable du studio."""

    provider_priority: tuple[str, ...] = DEFAULT_PRIORITY
    api_keys: dict[str, str] = field(default_factory=dict)
    models: dict[str, str] = field(default_factory=dict)
    log_level: str = "INFO"
    env_loaded: bool = False

    def available_providers(self) -> tuple[str, ...]:
        """Fournisseurs configurés (clé présente), dans l'ordre de priorité."""
        return tuple(
            p for p in self.provider_priority if self.api_keys.get(p)
        )

    def is_configured(self) -> bool:
        return bool(self.available_providers())


def load_config(env_file: str | os.PathLike[str] | None = None) -> Config:
    """Charge la configuration depuis l'environnement (et ``.env``).

    Les variables d'environnement réelles priment sur le fichier ``.env``.
    """
    if env_file is None:
        env_file = Path.cwd() / ".env"
    loaded = load_dotenv(env_file)

    priority_raw = os.getenv("STUDIO_PROVIDER_PRIORITY", "")
    priority = tuple(
        p.strip() for p in priority_raw.split(",") if p.strip()
    ) or DEFAULT_PRIORITY

    api_keys: dict[str, str] = {}
    models: dict[str, str] = {}
    for provider in priority:
        if provider not in PROVIDER_ENVS:
            continue
        key_env, model_env = PROVIDER_ENVS[provider]
        key = os.getenv(key_env, "").strip()
        if key:
            api_keys[provider] = key
        models[provider] = os.getenv(model_env, "").strip() or DEFAULT_MODELS[provider]

    return Config(
        provider_priority=priority,
        api_keys=api_keys,
        models=models,
        log_level=os.getenv("STUDIO_LOG_LEVEL", "INFO").strip() or "INFO",
        env_loaded=loaded,
    )
