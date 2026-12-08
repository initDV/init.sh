"""Tests du Jalon 9 : cache persistant, quotas, rotation de clés, reprise."""

from __future__ import annotations

from studio.cache import FileResponseCache
from studio.config import Config, load_config, split_keys
from studio.providers import ChatMessage, ChatResult, ResponseCache


def _result(text: str = "réponse") -> ChatResult:
    return ChatResult(text=text, provider="p", model="m")


def test_cache_persistent_roundtrip(tmp_path):
    chemin = tmp_path / "cache" / "llm.json"
    cache = FileResponseCache(chemin)
    cle = ResponseCache.key([ChatMessage("user", "salut")], "m", temperature=0.2, max_tokens=None)
    cache.set(cle, _result())

    # Une nouvelle instance recharge depuis le disque.
    cache2 = FileResponseCache(chemin)
    recharge = cache2.get(cle)
    assert recharge is not None
    assert recharge.text == "réponse"
    assert recharge.cached is True


def test_cache_persistent_stats(tmp_path):
    cache = FileResponseCache(tmp_path / "llm.json")
    cle = ResponseCache.key([ChatMessage("user", "a")], "m", temperature=0.2, max_tokens=None)
    cache.set(cle, _result())
    assert cache.stats()["size"] == 1
    cache.get(cle)
    assert cache.stats()["hits"] == 1


def test_cache_reinitialiser(tmp_path):
    chemin = tmp_path / "llm.json"
    cache = FileResponseCache(chemin)
    cle = ResponseCache.key([ChatMessage("user", "a")], "m", temperature=0.2, max_tokens=None)
    cache.set(cle, _result())
    cache.reinitialiser()
    assert not chemin.exists()
    assert FileResponseCache(chemin).stats()["size"] == 0


def test_split_keys():
    assert split_keys("a") == ["a"]
    assert split_keys("a,b") == ["a", "b"]
    assert split_keys("a, b ; c") == ["a", "b", "c"]
    assert split_keys("  ") == []


def test_config_max_calls_et_cache_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("STUDIO_GROQ_API_KEY", "k1,k2")
    monkeypatch.setenv("STUDIO_MAX_CALLS", "5")
    monkeypatch.setenv("STUDIO_CACHE_DIR", str(tmp_path))
    cfg = load_config(env_file=tmp_path / "absent.env")
    assert cfg.api_keys["groq"] == ["k1", "k2"]
    assert cfg.max_calls == 5
    assert cfg.resolved_cache_dir() == tmp_path
