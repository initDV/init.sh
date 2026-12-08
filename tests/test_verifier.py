"""Tests du Jalon 6 : vérifications et réaffectation bornée."""

from __future__ import annotations

import json

import pytest

from studio.contract import Architecture
from studio.providers import ChatResult, LLMProvider, Router
from studio.runner import executer_et_verifier
from studio.verifier import verifier_contrat


def _contrat() -> Architecture:
    return Architecture.model_validate(
        {
            "version": 1,
            "name": "demo",
            "description": "démo",
            "stack": ["html"],
            "agents": [
                {"name": "frontend", "role": "HTML", "allowed_paths": ["web/**"]}
            ],
            "files": [{"path": "web/index.html", "owner": "frontend"}],
            "tasks": [
                {
                    "id": "t1",
                    "title": "Page",
                    "agent": "frontend",
                    "files": ["web/index.html"],
                    "acceptance": ["test -f web/index.html"],
                }
            ],
        }
    )


@pytest.mark.asyncio
async def test_fichier_present_et_critere_ok(tmp_path):
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "index.html").write_text("<h1>ok</h1>")
    rapport = await verifier_contrat(_contrat(), str(tmp_path))
    assert rapport.ok
    assert all(c.ok for c in rapport.checks)


@pytest.mark.asyncio
async def test_fichier_manquant_detecte(tmp_path):
    rapport = await verifier_contrat(_contrat(), str(tmp_path))
    assert not rapport.ok
    assert any("manquant" in c.sortie for c in rapport.echecs())


@pytest.mark.asyncio
async def test_intrusion_non_declaree_detectee(tmp_path):
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "index.html").write_text("<h1>ok</h1>")
    (tmp_path / "secret.txt").write_text("n'importe quoi")
    rapport = await verifier_contrat(_contrat(), str(tmp_path))
    assert not rapport.ok
    assert any("non déclarés" in c.nom for c in rapport.echecs())


@pytest.mark.asyncio
async def test_json_invalide_detecte(tmp_path):
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "index.html").write_text("<h1>ok</h1>")
    (tmp_path / "data.json").write_text("{ invalide")
    data = _contrat().model_dump()
    data["files"].append({"path": "data.json", "owner": "frontend"})
    data["agents"][0]["allowed_paths"] = ["**"]
    data["tasks"][0]["files"].append("data.json")
    rapport = await verifier_contrat(Architecture.model_validate(data), str(tmp_path))
    assert not rapport.ok
    assert any("json valide : data.json" == c.nom for c in rapport.echecs())


@pytest.mark.asyncio
async def test_critere_echoue(tmp_path):
    # Le fichier n'existe pas -> la commande ``test -f`` échoue.
    rapport = await verifier_contrat(_contrat(), str(tmp_path))
    echecs = [c for c in rapport.echecs() if c.task_id == "t1"]
    assert any("t1 : test -f web/index.html" == c.nom for c in echecs)


@pytest.mark.asyncio
async def test_reaffectation_avec_feedback(tmp_path):
    """Un agent qui se corrige après un échec de vérification."""

    class AgentQuiCorrige(LLMProvider):
        name = "correcteur"
        model = "m"
        appels = 0

        async def complete(self, messages, *, temperature=0.2, max_tokens=None, use_cache=True):
            self.appels += 1
            prompt = "\n".join(m.content for m in messages)
            if "La vérification a échoué" in prompt:
                # Corrige : renvoie un fichier conforme au critère.
                return ChatResult(
                    text=json.dumps(
                        {"files": [{"path": "web/index.html", "content": "<h1>corrigé</h1>"}]}
                    ),
                    provider=self.name,
                    model=self.model,
                )
            # Premier tour : fichier absent (ne crée rien) -> verification echoue.
            return ChatResult(
                text=json.dumps(
                    {"files": [{"path": "web/autre.txt", "content": "pas le bon"}]}
                ),
                provider=self.name,
                model=self.model,
            )

    # Contrat adapté : le fichier attendu est web/autre.txt pour le premier tour,
    # puis la correction porte sur web/index.html.
    contrat = Architecture.model_validate(
        {
            "version": 1,
            "name": "demo",
            "description": "démo",
            "agents": [{"name": "frontend", "role": "HTML", "allowed_paths": ["web/**"]}],
            "files": [{"path": "web/index.html", "owner": "frontend"}],
            "tasks": [
                {
                    "id": "t1",
                    "title": "Page",
                    "agent": "frontend",
                    "files": ["web/index.html"],
                    "acceptance": ["test -f web/index.html"],
                }
            ],
        }
    )
    agent = AgentQuiCorrige()
    logs: list[str] = []
    report, verif = await executer_et_verifier(
        contrat, str(tmp_path), Router([agent]), log=logs.append
    )
    # L'agent a tenté de corriger après l'échec de vérification.
    assert agent.appels >= 2
    assert any("Vérifications en échec" in m for m in logs)
