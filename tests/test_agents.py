"""Tests des agents supplémentaires (backend, documentation) et du registre."""

from __future__ import annotations

import pytest

from studio.agents import (
    BackendAgent,
    DocsAgent,
    FrontendAgent,
    LogicAgent,
    QAAgent,
    agent_for,
)
from studio.contract import Architecture
from studio.providers import ChatResult, LLMProvider, Router
from studio.runner import executer_contrat
from studio.tasks import TaskState


class FakeSpecialist(LLMProvider):
    name = "fake"
    model = "m"

    async def complete(self, messages, *, temperature=0.2, max_tokens=None, use_cache=True):
        tout = "\n".join(m.content for m in messages)
        if '"nom": "backend"' in tout:
            fichiers = {"app.py": "def main():\n    return 0\n"}
        elif '"nom": "docs"' in tout:
            fichiers = {"README.md": "# Projet\n"}
        else:
            fichiers = {"web/index.html": "<h1>x</h1>"}
        import json

        return ChatResult(
            text=json.dumps(
                {"files": [{"path": p, "content": c} for p, c in fichiers.items()]}
            ),
            provider=self.name,
            model=self.model,
        )


def _router() -> Router:
    return Router([FakeSpecialist()])


def test_registre():
    assert isinstance(agent_for("frontend", _router()), FrontendAgent)
    assert isinstance(agent_for("logic", _router()), LogicAgent)
    assert isinstance(agent_for("backend", _router()), BackendAgent)
    assert isinstance(agent_for("python", _router()), BackendAgent)
    assert isinstance(agent_for("docs", _router()), DocsAgent)
    assert isinstance(agent_for("qa", _router()), QAAgent)
    # Agent inconnu -> agent générique portant le nom du contrat.
    agent = agent_for("devops", _router())
    assert agent.name == "devops"


@pytest.mark.asyncio
async def test_execution_backend_et_docs(tmp_path):
    contrat = Architecture.model_validate(
        {
            "version": 1,
            "name": "api",
            "agents": [
                {"name": "backend", "role": "Python", "allowed_paths": ["*.py"]},
                {"name": "docs", "role": "Documentation", "allowed_paths": ["*.md"]},
            ],
            "files": [
                {"path": "app.py", "owner": "backend"},
                {"path": "README.md", "owner": "docs"},
            ],
            "tasks": [
                {"id": "t1", "title": "Code", "agent": "backend", "files": ["app.py"]},
                {"id": "t2", "title": "Doc", "agent": "docs", "files": ["README.md"]},
            ],
        }
    )
    report = await executer_contrat(contrat, str(tmp_path), _router())
    assert report.ok
    assert (tmp_path / "app.py").exists()
    assert (tmp_path / "README.md").exists()
    assert report.statuses["t1"].state == TaskState.DONE
