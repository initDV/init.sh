"""Tests du Jalon 7 : session persistée, journaux, status/logs."""

from __future__ import annotations

import json

from studio.session import (
    SessionStore,
    enregistrer_rapport,
    logger_vers_store,
    resumer_rapport,
)


def test_append_et_tail(tmp_path):
    store = SessionStore(tmp_path)
    store.append("boss", "bonjour")
    store.append("tache", "t1 faite", tache="t1")
    evenements = store.tail(10)
    assert [e["message"] for e in evenements] == ["bonjour", "t1 faite"]
    assert evenements[1]["tache"] == "t1"


def test_tail_limite_et_since(tmp_path):
    store = SessionStore(tmp_path)
    for i in range(10):
        store.append("info", f"e{i}")
    assert len(store.tail(3)) == 3
    assert store.tail(3)[-1]["message"] == "e9"
    futur = store.tail(10, since=store.tail(10)[-1]["timestamp"] + 1)
    assert futur == []


def test_update_et_load(tmp_path):
    store = SessionStore(tmp_path)
    store.update(projet="p", version_contrat=2)
    data = store.load()
    assert data["projet"] == "p"
    assert data["version_contrat"] == 2
    assert "derniere_activite" in data


def test_reset(tmp_path):
    store = SessionStore(tmp_path)
    store.append("info", "x")
    store.update(projet="p")
    store.reset()
    assert store.load() == {}
    assert store.tail(10) == []


def test_rapport_reprise(tmp_path):
    rapport = {"ok": True, "tasks": {"t1": {"state": "done"}}}
    enregistrer_rapport(tmp_path, rapport)
    assert resumer_rapport(tmp_path) == rapport


def test_logger_vers_store(capsys, tmp_path):
    store = SessionStore(tmp_path)
    logger = logger_vers_store(store, "boss")
    logger("message important")
    assert "message important" in capsys.readouterr().out
    assert store.tail(1)[0]["message"] == "message important"
    assert store.tail(1)[0]["type"] == "boss"


def test_fichiers_cible(tmp_path):
    store = SessionStore(tmp_path)
    assert store.session_path == tmp_path / ".studio" / "session.json"
    assert store.events_path == tmp_path / ".studio" / "events.jsonl"
