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
        assert data["en_cours"] is False
        assert data["taches"] == []
    finally:
        serveur.shutdown()
        thread.join(timeout=2)


def test_api_state_avec_contrat(tmp_path):
    (tmp_path / "ARCHITECTURE.json").write_text(
        json.dumps(
            {
                "version": 1,
                "name": "p",
                "agents": [{"name": "frontend", "role": "HTML", "allowed_paths": ["web/**"]}],
                "files": [{"path": "web/index.html", "owner": "frontend"}],
                "tasks": [
                    {"id": "t1", "title": "Page", "agent": "frontend", "files": ["web/index.html"]}
                ],
            }
        )
    )
    port = _port_libre()
    serveur, thread = _demarrer(tmp_path, port)
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/state", timeout=5
        ) as r:
            data = json.loads(r.read().decode("utf-8"))
        assert [t["id"] for t in data["taches"]] == ["t1"]
        assert data["taches"][0]["agent"] == "frontend"
    finally:
        serveur.shutdown()
        thread.join(timeout=2)


def _post(port: int, action: str):
    requete = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/action",
        data=json.dumps({"action": action}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(requete, timeout=5) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_post_action_invalide(tmp_path):
    port = _port_libre()
    serveur, thread = _demarrer(tmp_path, port)
    try:
        code, data = _post(port, "inconnue")
        assert code == 400
        assert "action inconnue" in data["erreur"]
    finally:
        serveur.shutdown()
        thread.join(timeout=2)


def test_post_run_sans_cle(tmp_path, monkeypatch):
    from studio.config import Config

    # Isolation : jamais de clé, même si un .env existe dans le dépôt.
    monkeypatch.setattr(
        "studio.web.load_config",
        lambda: Config(api_keys={}, models={}, provider_priority=("groq",)),
    )
    (tmp_path / "ARCHITECTURE.json").write_text(
        json.dumps(
            {
                "version": 1,
                "name": "p",
                "agents": [{"name": "frontend", "role": "HTML", "allowed_paths": ["web/**"]}],
                "files": [{"path": "web/index.html", "owner": "frontend"}],
                "tasks": [
                    {"id": "t1", "title": "Page", "agent": "frontend", "files": ["web/index.html"]}
                ],
            }
        )
    )
    port = _port_libre()
    serveur, thread = _demarrer(tmp_path, port)
    try:
        code, data = _post(port, "run")
        assert code == 202
        # Le thread échoue rapidement (aucune clé) et enregistre l'erreur.
        import time

        for _ in range(50):
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/api/state", timeout=5
            ) as r:
                etat = json.loads(r.read().decode("utf-8"))
            if etat["en_cours"] is False:
                break
            time.sleep(0.1)
        assert etat["en_cours"] is False
        assert etat["dernier_erreur"] and "aucun fournisseur" in etat["dernier_erreur"]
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

    from textual.widgets import Label

    from studio.tui import StudioApp

    async def scenario():
        app = StudioApp(tmp_path)
        async with app.run_test() as pilot:
            await pilot.pause()
            label = app.query_one("#statut", Label)
            touches = {b.key for b in app.BINDINGS}
            return str(label.content), touches

    statut, touches = asyncio.run(scenario())
    assert "p" in statut
    assert {"r", "p", "v", "q"} <= touches


def test_tui_validation_sans_contrat(tmp_path):
    pytest.importorskip("textual")

    import asyncio

    from studio.tui import StudioApp

    async def scenario():
        app = StudioApp(tmp_path)
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.press("v")
            for _ in range(50):
                await pilot.pause()
                if not app.en_cours:
                    break
            return app.message

    message = asyncio.run(scenario())
    assert "vérification impossible" in message
    assert "introuvable" in message or "invalide" in message or "absent" in message

