"""Fournisseurs LLM gratuits et routeur avec bascule automatique (Jalon 1).

Couverture :
- Groq          (API compatible OpenAI, gratuite avec clé)
- OpenRouter    (API compatible OpenAI, modèles gratuits)
- Google AI     (Gemini, API gratuite avec clé)

Le routeur choisit le fournisseur selon la priorité configurée, **bascule
automatiquement** sur erreur 429/5xx ou réseau, et met en cache les réponses
identiques pour économiser les tokens et les quotas.

Les appels HTTP passent par ``httpx`` ; le client est injectable, ce qui permet
de tester le routeur sans réseau (``httpx.MockTransport``).
"""

from __future__ import annotations

import hashlib
import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

import httpx

from studio.config import Config


# --------------------------------------------------------------------------- #
# Modèle de messages
# --------------------------------------------------------------------------- #

SYSTEM = "system"
USER = "user"
ASSISTANT = "assistant"


@dataclass(frozen=True)
class ChatMessage:
    role: str
    content: str


@dataclass(frozen=True)
class ChatResult:
    text: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cached: bool = False
    latency_ms: float = 0.0


# --------------------------------------------------------------------------- #
# Erreurs
# --------------------------------------------------------------------------- #


class LLMError(Exception):
    """Erreur de base du module LLM."""


class ProviderError(LLMError):
    """Un fournisseur a échoué.

    ``status`` est le code HTTP (``None`` pour une erreur réseau/timeout).
    Le routeur bascule sur un autre fournisseur quand c'est opportun.
    """

    def __init__(
        self,
        provider: str,
        message: str,
        status: int | None = None,
        *,
        retryable: bool | None = None,
    ) -> None:
        super().__init__(f"[{provider}] {message}")
        self.provider = provider
        self.message = message
        self.status = status
        if retryable is None:
            retryable = status is None or status == 429 or status >= 500
        self.retryable = retryable


class NoProviderAvailable(LLMError):
    """Aucun fournisseur n'a pu répondre."""


# --------------------------------------------------------------------------- #
# Cache de réponses
# --------------------------------------------------------------------------- #


class ResponseCache:
    """Cache en mémoire des réponses identiques (économie de tokens/quotas)."""

    def __init__(self) -> None:
        self._store: dict[str, ChatResult] = {}
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key(
        messages: Sequence[ChatMessage],
        model: str,
        *,
        temperature: float,
        max_tokens: int | None,
    ) -> str:
        payload = json.dumps(
            {
                "model": model,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "messages": [[m.role, m.content] for m in messages],
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def get(self, key: str) -> ChatResult | None:
        result = self._store.get(key)
        if result is None:
            self.misses += 1
            return None
        self.hits += 1
        return ChatResult(
            text=result.text,
            provider=result.provider,
            model=result.model,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cached=True,
            latency_ms=0.0,
        )

    def set(self, key: str, result: ChatResult) -> None:
        self._store[key] = result

    def stats(self) -> dict[str, int]:
        return {"size": len(self._store), "hits": self.hits, "misses": self.misses}


# --------------------------------------------------------------------------- #
# Fournisseurs
# --------------------------------------------------------------------------- #


class LLMProvider(ABC):
    """Fournisseur LLM minimal : une complétion de chat."""

    name: str = "abstract"
    model: str = ""

    @abstractmethod
    async def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> ChatResult:
        """Retourne une réponse texte. Lève ``ProviderError`` en cas d'échec."""


class OpenAICompatibleProvider(LLMProvider):
    """Fournisseur compatible OpenAI (Groq, OpenRouter...)."""

    def __init__(
        self,
        name: str,
        api_key: str,
        model: str,
        base_url: str,
        *,
        client: httpx.AsyncClient | None = None,
        extra_headers: Mapping[str, str] | None = None,
        timeout: float = 60.0,
    ) -> None:
        self.name = name
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.extra_headers = dict(extra_headers or {})
        self.timeout = timeout
        self._client = client

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self.timeout)
        return self._client

    async def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> ChatResult:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
        }
        if max_tokens is not None:
            body["max_tokens"] = max_tokens
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            **self.extra_headers,
        }
        started = time.perf_counter()
        try:
            client = await self._get_client()
            resp = await client.post(
                f"{self.base_url}/chat/completions", json=body, headers=headers
            )
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPStatusError as exc:  # 4xx/5xx
            raise ProviderError(
                self.name, f"HTTP {exc.response.status_code}", exc.response.status_code
            ) from exc
        except httpx.HTTPError as exc:  # réseau / timeout
            raise ProviderError(self.name, f"réseau: {exc}") from exc

        try:
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
            return ChatResult(
                text=text,
                provider=self.name,
                model=self.model,
                input_tokens=int(usage.get("prompt_tokens", 0) or 0),
                output_tokens=int(usage.get("completion_tokens", 0) or 0),
                latency_ms=(time.perf_counter() - started) * 1000.0,
            )
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(self.name, "réponse mal formée") from exc


class GoogleProvider(LLMProvider):
    """Google AI Studio (Gemini), API REST native."""

    def __init__(
        self,
        name: str,
        api_key: str,
        model: str,
        *,
        client: httpx.AsyncClient | None = None,
        timeout: float = 60.0,
    ) -> None:
        self.name = name
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self._client = client

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self.timeout)
        return self._client

    async def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> ChatResult:
        system_parts = [
            {"text": m.content} for m in messages if m.role == SYSTEM
        ]
        contents = [
            {
                "role": "model" if m.role == ASSISTANT else "user",
                "parts": [{"text": m.content}],
            }
            for m in messages
            if m.role != SYSTEM
        ]
        body: dict[str, Any] = {"contents": contents}
        if system_parts:
            body["systemInstruction"] = {"parts": system_parts}
        gen: dict[str, Any] = {"temperature": temperature}
        if max_tokens is not None:
            gen["maxOutputTokens"] = max_tokens
        body["generationConfig"] = gen

        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}"
        )
        started = time.perf_counter()
        try:
            client = await self._get_client()
            resp = await client.post(url, json=body)
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPStatusError as exc:
            raise ProviderError(
                self.name, f"HTTP {exc.response.status_code}", exc.response.status_code
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(self.name, f"réseau: {exc}") from exc

        try:
            candidate = data["candidates"][0]
            text = "".join(
                p.get("text", "") for p in candidate["content"]["parts"]
            )
            usage = data.get("usageMetadata", {})
            return ChatResult(
                text=text,
                provider=self.name,
                model=self.model,
                input_tokens=int(usage.get("promptTokenCount", 0) or 0),
                output_tokens=int(usage.get("candidatesTokenCount", 0) or 0),
                latency_ms=(time.perf_counter() - started) * 1000.0,
            )
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(self.name, "réponse mal formée") from exc


class GroqProvider(OpenAICompatibleProvider):
    name = "groq"

    def __init__(self, api_key: str, model: str, **kwargs: Any) -> None:
        super().__init__(
            "groq", api_key, model, "https://api.groq.com/openai/v1", **kwargs
        )


class OpenRouterProvider(OpenAICompatibleProvider):
    name = "openrouter"

    def __init__(self, api_key: str, model: str, **kwargs: Any) -> None:
        super().__init__(
            "openrouter",
            api_key,
            model,
            "https://openrouter.ai/api/v1",
            extra_headers={"HTTP-Referer": "https://localhost", "X-Title": "init-studio"},
            **kwargs,
        )


# --------------------------------------------------------------------------- #
# Routeur
# --------------------------------------------------------------------------- #


class Router:
    """Ordonnance les fournisseurs et bascule automatiquement en cas d'échec."""

    def __init__(
        self,
        providers: Iterable[LLMProvider],
        *,
        cache: ResponseCache | None = None,
        max_attempts: int | None = None,
    ) -> None:
        self.providers = list(providers)
        if not self.providers:
            raise ValueError("au moins un fournisseur est requis")
        self.cache = cache or ResponseCache()
        self.max_attempts = max_attempts or len(self.providers)
        self.calls: dict[str, int] = {}
        self.failures: dict[str, int] = {}

    async def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        use_cache: bool = True,
    ) -> ChatResult:
        errors: list[str] = []
        attempts = 0
        for provider in self.providers:
            if attempts >= self.max_attempts:
                break
            attempts += 1
            self.calls[provider.name] = self.calls.get(provider.name, 0) + 1
            key = ResponseCache.key(
                messages, provider.model, temperature=temperature, max_tokens=max_tokens
            )
            if use_cache:
                cached = self.cache.get(key)
                if cached is not None:
                    return cached
            try:
                result = await provider.complete(
                    messages, temperature=temperature, max_tokens=max_tokens
                )
            except ProviderError as exc:
                self.failures[provider.name] = self.failures.get(provider.name, 0) + 1
                if not exc.retryable:
                    raise
                errors.append(str(exc))
                continue
            self.cache.set(key, result)
            return result
        raise NoProviderAvailable(
            "aucun fournisseur n'a pu répondre : " + "; ".join(errors)
        )

    def stats(self) -> dict[str, Any]:
        return {
            "providers": [p.name for p in self.providers],
            "calls": dict(self.calls),
            "failures": dict(self.failures),
            "cache": self.cache.stats(),
        }


# --------------------------------------------------------------------------- #
# Fabrique
# --------------------------------------------------------------------------- #


def build_router(config: Config) -> Router:
    """Construit le routeur à partir de la configuration (fournisseurs configurés)."""
    providers: list[LLMProvider] = []
    for name in config.available_providers():
        key = config.api_keys[name]
        model = config.models.get(name, "")
        if name == "groq":
            providers.append(GroqProvider(api_key=key, model=model))
        elif name == "openrouter":
            providers.append(OpenRouterProvider(api_key=key, model=model))
        elif name == "google":
            providers.append(GoogleProvider(name="google", api_key=key, model=model))
    if not providers:
        raise NoProviderAvailable(
            "aucun fournisseur n'est configuré : renseignez une clé dans .env "
            "(STUDIO_GROQ_API_KEY, STUDIO_OPENROUTER_API_KEY ou STUDIO_GOOGLE_API_KEY)"
        )
    return Router(providers)
