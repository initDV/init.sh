"""Tests du diagnostic (sans afficher ni utiliser de clé)."""

from __future__ import annotations

import socket

from studio.config import Config
from studio.health import ProviderHealth, diagnostic
from studio.health import tester_tcp as _tester_tcp
from studio.health import tester_tls as _tester_tls


def test_tester_tcp_ouverte():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    port = s.getsockname()[1]
    try:
        ok, detail = _tester_tcp("127.0.0.1", port, timeout=2.0)
        assert ok and detail == ""
    finally:
        s.close()


def test_tester_tcp_bloquee():
    ok, detail = _tester_tcp("127.0.0.1", 1, timeout=2.0)
    assert ok is False
    assert detail


def test_tester_tls_bloquee():
    # Un serveur TCP qui ne parle pas TLS doit échouer au handshake.
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    port = s.getsockname()[1]
    try:
        ok, detail = _tester_tls("127.0.0.1", port, timeout=2.0)
        assert ok is False
        assert detail
    finally:
        s.close()


def test_diagnostic_structure_sans_reseau():
    cfg = Config(
        api_keys={"groq": ["x" * 20]},
        models={"groq": "mod"},
        provider_priority=("groq", "openrouter"),
    )
    res = diagnostic(cfg, timeout=0.2)
    groq = next(r for r in res if r.name == "groq")
    assert groq.cle_presente and groq.cle_longueur == 20
    assert groq.modele == "mod"
    assert groq.hote == "api.groq.com"
    openrouter = next(r for r in res if r.name == "openrouter")
    assert openrouter.cle_presente is False
    assert openrouter.cle_longueur == 0


def test_diagnostic_cli_sans_cle(capsys, monkeypatch):
    from studio.cli import main

    monkeypatch.setattr(
        "studio.cli.load_config",
        lambda *a, **k: Config(api_keys={}, models={}, provider_priority=("groq", "google")),
    )
    monkeypatch.setattr(
        "studio.health.diagnostic",
        lambda cfg, timeout=5.0: [
            ProviderHealth("groq", False, 0, "m", "api.groq.com", None),
        ],
    )
    code = main(["diagnostic"])
    out = capsys.readouterr().out
    assert code == 1
    assert "absente" in out
    assert "Aucune clé" in out
