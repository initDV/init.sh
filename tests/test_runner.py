"""Tests du Jalon 5 : agents spécialistes, production, exécution du contrat."""

from __future__ import annotations

import json

import pytest

from studio.agents.specialist import FileProductionError, extract_files
from studio.contract import Architecture
from studio.providers import ChatResult, LLMProvider, Router
from studio.runner import executer_contrat
from studio.tasks import TaskState
from studio.workspace import Workspace


class FakeSpecialist(LLMProvider):
    """Répond selon la tâche détectée dans le message (t1 -> web, t2 -> src)."""

    name = "fake"
    model = "fake"

    def __init__(self, fichiers_par_tache: dict[str, dict[str, str]] | None = None) -> None:
        self.fichiers = fichiers_par_tache or {}
        self.calls = 0

    async def complete(self, messages, *, temperature=0.2, max_tokens=None, use_cache=True):
        self.calls += 1
        prompt = "\n".join(m.content for m in messages)
        for tache, fichiers in self.fichiers.items():
            if f'"id": "{tache}"' in prompt:
                payload = {
                    "files": [{"path": p, "content": c} for p, c in fichiers.items()]
                }
                return ChatResult(text=json.dumps(payload), provider=self.name, model=self.model)
        return ChatResult(
            text=json.dumps({"files": [{"path": "web/index.html", "content": "<p>x</p>"}]}),
            provider=self.name,
            model=self.model,
        )


def _contrat() -> Architecture:
    data = {
        "version": 1,
        "name": "demo",
        "description": "démo",
        "stack": ["html", "css"],
        "agents": [
            {"name": "frontend", "role": "HTML/CSS", "allowed_paths": ["web/**"]},
            {"name": "logic", "role": "JS", "allowed_paths": ["src/**"]},
        ],
        "files": [
            {"path": "web/index.html", "owner": "frontend"},
            {"path": "src/app.js", "owner": "logic"},
        ],
        "tasks": [
            {
                "id": "t1",
                "title": "Page",
                "agent": "frontend",
                "files": ["web/index.html"],
                "acceptance": ["non vide"],
            },
            {
                "id": "t2",
                "title": "Script",
                "agent": "logic",
                "files": ["src/app.js"],
                "depends_on": ["t1"],
                "acceptance": ["node --check src/app.js"],
            },
        ],
    }
    return Architecture.model_validate(data)


@pytest.mark.asyncio
async def test_execution_ecrit_les_fichiers(tmp_path):
    fake = FakeSpecialist(
        {
            "t1": {"web/index.html": "<h1>Bonjour</h1>"},
            "t2": {"src/app.js": "console.log('ok')"},
        }
    )
    report = await executer_contrat(_contrat(), str(tmp_path), Router([fake]))
    assert report.ok
    assert (tmp_path / "web" / "index.html").read_text() == "<h1>Bonjour</h1>"
    assert (tmp_path / "src" / "app.js").read_text() == "console.log('ok')"


@pytest.mark.asyncio
async def test_fichier_hors_perimetre_rejete(tmp_path):
    # L'agent frontend tente d'écrire dans src/ (périmètre de logic).
    fake = FakeSpecialist({"t1": {"src/intrus.js": "console.log(1)"}})
    report = await executer_contrat(_contrat(), str(tmp_path), Router([fake]))
    assert not report.ok
    assert report.statuses["t1"].state == TaskState.FAILED
    assert "hors périmètre" in (report.statuses["t1"].error or "")
    assert not (tmp_path / "src" / "intrus.js").exists()
    # t2 dépend de t1 : bloquée.
    assert report.statuses["t2"].state == TaskState.BLOCKED


@pytest.mark.asyncio
async def test_reponse_non_json_fait_echouer_la_tache(tmp_path):
    class Mauvais(LLMProvider):
        name = "mauvais"
        model = "m"

        async def complete(self, messages, *, temperature=0.2, max_tokens=None, use_cache=True):
            return ChatResult(text="voici du texte libre", provider="mauvais", model="m")

    report = await executer_contrat(_contrat(), str(tmp_path), Router([Mauvais()]))
    assert not report.ok
    assert report.statuses["t1"].state == TaskState.FAILED
    assert "FileProductionError" in (report.statuses["t1"].error or "")


def test_extract_files_ok():
    data = {"files": [{"path": "a.txt", "content": "A"}, {"path": "b.txt", "content": "B"}]}
    assert extract_files(json.dumps(data)) == {"a.txt": "A", "b.txt": "B"}


def test_extract_files_invalide():
    with pytest.raises(FileProductionError):
        extract_files('{"fichiers": []}')
    with pytest.raises(FileProductionError):
        extract_files('{"files": [{"path": "a.txt"}]}')
    with pytest.raises(FileProductionError):
        extract_files("pas du json")
