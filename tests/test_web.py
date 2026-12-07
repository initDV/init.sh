"""Tests du Jalon 8 : visualisation web et TUI."""

from __future__ import annotations

import json
import socket
import threading
import urllib.request

import pytest

from studio.session import SessionStore
from studio.web import creer_serveur


def _port_libre() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _demarrer(workspace, port):
    serveur = creer_serveur(workspace, port)
    thread = threading.Thread(target=serveur.serve_forever, daemon=True)
    thread.start()
    return serveur, thread


def test_page_html(tmp_path):
    port = _port_libre()
    serveur, thread = _demarrer(tmp_path, port)
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r:
            assert r.status == 200
            html = r.read().decode("utf-8")
        assert "init.sh" in html
        assert "/api/events" in html
    finally:
        serveur.shutdown()
        thread.join(timeout=2)


def test_api_state(tmp_path):
    store = SessionStore(tmp_path)
    store.update(projet="mon-projet", version_contrat=3)
    (tmp_path / "f.txt").write_text("x")
    port = _port_libre()
    serveur, thread = _demarrer(tmp_path, port)
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/state", timeout=5
        ) as r:
            data = json.loads(r.read().decode("utf-8"))
        assert data["projet"] == "mon-projet"
        assert data["version_contrat"] == 3
        assert "f.txt" in data["fichiers"]
        assert data["dernier_run"] is None
    finally:
        serveur.shutdown()
        thread.join(timeout=2)


def test_api_events_depuis(tmp_path):
    store = SessionStore(tmp_path)
    store.append("boss", "un")
    store.append("tache", "deux")
    port = _port_libre()
    serveur, thread = _demarrer(tmp_path, port)
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/events", timeout=5
        ) as r:
            evs = json.loads(r.read().decode("utf-8"))
        assert [e["message"] for e in evs] == ["un", "deux"]
        since = evs[-1]["timestamp"]
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/events?since={since + 1}", timeout=5
        ) as r:
            assert json.loads(r.read().decode("utf-8")) == []
    finally:
        serveur.shutdown()
        thread.join(timeout=2)


def test_route_inconnue(tmp_path):
    port = _port_libre()
    serveur, thread = _demarrer(tmp_path, port)
    try:
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/nope", timeout=5)
        assert excinfo.value.code == 404
    finally:
        serveur.shutdown()
        thread.join(timeout=2)


def test_tui_se_construit(tmp_path):
    pytest.importorskip("textual")
    store = SessionStore(tmp_path)
    store.update(projet="p")
    store.append("boss", "bonjour")

    import asyncio

    from studio.tui import StudioApp

    async def scenario():
        app = StudioApp(tmp_path)
        async with app.run_test() as pilot:
            await pilot.pause()
            return app.sub_title

    titre = asyncio.run(scenario())
    assert "p" in titre
