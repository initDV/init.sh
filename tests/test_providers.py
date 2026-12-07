"""Tests du Jalon 1 : fournisseurs et routeur (sans réseau, via MockTransport)."""

from __future__ import annotations

import httpx
import pytest

from studio.config import Config
from studio.providers import (
    ChatMessage,
    ChatResult,
    GoogleProvider,
    GroqProvider,
    LLMProvider,
    NoProviderAvailable,
    OpenRouterProvider,
    ProviderError,
    QuotaTracker,
    ResponseCache,
    Router,
    build_router,
)


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _openai_response(text: str, prompt: int = 10, completion: int = 5) -> dict:
    return {
        "choices": [{"message": {"role": "assistant", "content": text}}],
        "usage": {"prompt_tokens": prompt, "completion_tokens": completion},
    }


async def test_groq_ok():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json=_openai_response("bonjour"))

    client = _client(handler)
    provider = GroqProvider(api_key="k", model="m", client=client)
    result = await provider.complete([ChatMessage("user", "salut")])
    assert result.text == "bonjour"
    assert result.provider == "groq"
    assert result.input_tokens == 10
    assert seen["auth"] == "Bearer k"
    assert seen["url"].startswith("https://api.groq.com/openai/v1/chat/completions")
    await client.aclose()


async def test_openrouter_envoie_headers():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["referer"] = request.headers.get("http-referer")
        return httpx.Response(200, json=_openai_response("ok"))

    client = _client(handler)
    provider = OpenRouterProvider(api_key="k", model="m", client=client)
    await provider.complete([ChatMessage("user", "hi")])
    assert seen["referer"] == "https://localhost"
    await client.aclose()


async def test_http_error_devient_provider_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate limited"})

    client = _client(handler)
    provider = GroqProvider(api_key="k", model="m", client=client)
    with pytest.raises(ProviderError) as excinfo:
        await provider.complete([ChatMessage("user", "hi")])
    assert excinfo.value.status == 429
    assert excinfo.value.retryable is True
    await client.aclose()


async def test_routeur_bascule_sur_429():
    """Un 429 sur le premier provider déclenche la bascule vers le second."""

    async def run() -> tuple[Router, object]:
        def handler_groq(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, json={"error": "rate limited"})

        def handler_or(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=_openai_response("depuis openrouter"))

        groq = GroqProvider(api_key="k", model="m", client=_client(handler_groq))
        orouter = OpenRouterProvider(
            api_key="k", model="m", client=_client(handler_or)
        )
        router = Router([groq, orouter])
        return router, await router.complete([ChatMessage("user", "hi")])

    router, result = await run()
    assert result.text == "depuis openrouter"
    assert result.provider == "openrouter"
    assert router.stats()["failures"].get("groq") == 1


async def test_routeur_tous_en_429():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate limited"})

    providers = [
        GroqProvider(api_key="k", model="m", client=_client(handler)),
        OpenRouterProvider(api_key="k", model="m", client=_client(handler)),
    ]
    router = Router(providers)
    with pytest.raises(NoProviderAvailable):
        await router.complete([ChatMessage("user", "hi")])


async def test_cache_evite_le_double_appel():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_openai_response("réponse"))

    client = _client(handler)
    provider = GroqProvider(api_key="k", model="m", client=client)
    router = Router([provider])
    msg = [ChatMessage("user", "hi")]
    first = await router.complete(msg)
    second = await router.complete(msg)
    assert calls == 1
    assert first.cached is False
    assert second.cached is True
    assert second.text == "réponse"
    await client.aclose()


async def test_google_parsing():
    def handler(request: httpx.Request) -> httpx.Response:
        assert "generateContent" in str(request.url)
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": "bonjour "}, {"text": "le monde"}]}}
                ],
                "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 2},
            },
        )

    client = _client(handler)
    provider = GoogleProvider(name="google", api_key="k", model="gemini-1.5-flash", client=client)
    result = await provider.complete(
        [
            ChatMessage("system", "sois concis"),
            ChatMessage("user", "dis bonjour"),
        ]
    )
    assert result.text == "bonjour le monde"
    assert result.provider == "google"
    assert result.input_tokens == 7
    await client.aclose()


def test_build_router_sans_config_leve_erreur():
    config = Config(provider_priority=("groq",), api_keys={}, models={"groq": "m"})
    with pytest.raises(NoProviderAvailable):
        build_router(config)


def test_build_router_avec_config():
    config = Config(
        provider_priority=("groq", "google"),
        api_keys={"groq": ["k1"], "google": ["k2"]},
        models={"groq": "g", "google": "gem"},
    )
    router = build_router(config)
    assert [p.name for p in router.providers] == ["groq", "google"]


def test_rotation_de_cles():
    config = Config(
        provider_priority=("groq",),
        api_keys={"groq": ["k1", "k2", "k3"]},
        models={"groq": "g"},
    )
    router = build_router(config)
    assert [p.name for p in router.providers] == ["groq#1", "groq#2", "groq#3"]


async def test_quota_bloque_au_dela_du_plafond():
    class Fake(LLMProvider):
        name = "fake"
        model = "m"

        async def complete(self, messages, *, temperature=0.2, max_tokens=None, use_cache=True):
            return ChatResult(text="ok", provider=self.name, model=self.model)

    router = Router([Fake()], quota=QuotaTracker(max_calls=2))
    messages = [ChatMessage("user", "compte")]
    await router.complete(messages)
    await router.complete(messages)
    with pytest.raises(NoProviderAvailable):
        await router.complete(messages)
    assert router.quota.stats()["total"] == 2


def test_response_cache_key_stable():
    m = [ChatMessage("user", "salut")]
    k1 = ResponseCache.key(m, "model", temperature=0.2, max_tokens=100)
    k2 = ResponseCache.key([ChatMessage("user", "salut")], "model", temperature=0.2, max_tokens=100)
    assert k1 == k2
    k3 = ResponseCache.key(m, "autre", temperature=0.2, max_tokens=100)
    assert k1 != k3
