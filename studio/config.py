"""Configuration du studio : variables d'environnement et clés des fournisseurs.

Aucune clé n'est requise pour utiliser la CLI hors-ligne (Jalon 0). Les clés
sont lues depuis l'environnement ou un fichier ``.env`` à la racine.
"""

from __future__ import annotations

import os
import re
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


def split_keys(raw: str) -> list[str]:
    """Découpe plusieurs clés séparées par des virgules, espaces ou points-virgules."""
    return [k for k in re.split(r"[,;\s]+", raw.strip()) if k]


@dataclass(frozen=True)
class Config:
    """Configuration immuable du studio.

    ``api_keys`` associe un fournisseur à une **liste** de clés : le routeur
    utilise la première, puis en cas d'échec (429/401) bascule sur la suivante
    (rotation gratuite).
    """

    provider_priority: tuple[str, ...] = DEFAULT_PRIORITY
    api_keys: dict[str, list[str]] = field(default_factory=dict)
    models: dict[str, str] = field(default_factory=dict)
    log_level: str = "INFO"
    cache_dir: str = ""
    state_dir: str = ""
    max_calls: int | None = None
    env_loaded: bool = False

    def resolved_state_dir(self) -> Path:
        if self.state_dir:
            return Path(self.state_dir)
        return Path.home() / ".cache" / "init-studio"

    def resolved_cache_dir(self) -> Path:
        if self.cache_dir:
            return Path(self.cache_dir)
        return self.resolved_state_dir()

    def available_providers(self) -> tuple[str, ...]:
        """Fournisseurs configurés (au moins une clé), dans l'ordre de priorité."""
        return tuple(p for p in self.provider_priority if self.api_keys.get(p))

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

    api_keys: dict[str, list[str]] = {}
    models: dict[str, str] = {}
    for provider in priority:
        if provider not in PROVIDER_ENVS:
            continue
        key_env, model_env = PROVIDER_ENVS[provider]
        cles = split_keys(os.getenv(key_env, ""))
        if cles:
            api_keys[provider] = cles
        models[provider] = os.getenv(model_env, "").strip() or DEFAULT_MODELS[provider]

    max_calls: int | None = None
    brut = os.getenv("STUDIO_MAX_CALLS", "").strip()
    if brut.isdigit():
        max_calls = int(brut)

    return Config(
        provider_priority=priority,
        api_keys=api_keys,
        models=models,
        log_level=os.getenv("STUDIO_LOG_LEVEL", "INFO").strip() or "INFO",
        cache_dir=os.getenv("STUDIO_CACHE_DIR", "").strip(),
        state_dir=os.getenv("STUDIO_STATE_DIR", "").strip(),
        max_calls=max_calls,
        env_loaded=loaded,
    )
