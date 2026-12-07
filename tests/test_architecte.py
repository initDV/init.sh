"""Tests du Jalon 3 : Architecte, boucle de validation du Boss, parsing JSON."""

from __future__ import annotations

import json

import pytest

from studio.agents.architecte import Architecte, ContractParseError, extract_json_object
from studio.contract import ContractError, load_contract
from studio.orchestrator import elaborer_contrat, planifier
from studio.providers import ChatMessage, ChatResult, LLMProvider, Router


class FakeProvider(LLMProvider):
    """Fournisseur de test : renvoie des réponses prédéfinies, capture les appels."""

    def __init__(self, responses: list) -> None:
        self.name = "fake"
        self.model = "fake-1"
        self.responses = list(responses)
        self.calls: list[list[ChatMessage]] = []

    async def complete(self, messages, *, temperature=0.2, max_tokens=None) -> ChatResult:
        self.calls.append(list(messages))
        if not self.responses:
            raise AssertionError("FakeProvider : plus de réponses prévues")
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return ChatResult(text=r, provider=self.name, model=self.model)


def _json_contrat() -> str:
    return json.dumps(
        {
            "version": 1,
            "name": "page",
            "description": "page de présentation",
            "stack": ["html", "css"],
            "agents": [
                {
                    "name": "frontend",
                    "role": "HTML/CSS",
                    "allowed_paths": ["web/**"],
                }
            ],
            "files": [
                {"path": "web/index.html", "owner": "frontend"},
            ],
            "tasks": [
                {
                    "id": "t1",
                    "title": "Page",
                    "agent": "frontend",
                    "files": ["web/index.html"],
                    "acceptance": ["python -m http.server"],
                }
            ],
        },
        ensure_ascii=False,
    )


def _router(*responses) -> tuple[Router, FakeProvider]:
    fake = FakeProvider(list(responses))
    return Router([fake]), fake


@pytest.mark.asyncio
async def test_architecte_produit_un_contrat_valide():
    router, fake = _router(f"```json\n{_json_contrat()}\n```")
    arch, problems = await Architecte(router).produce_contract("une page web")
    assert problems == []
    assert arch is not None
    assert arch.name == "page"
    assert arch.version == 1
    assert len(fake.calls) == 1


@pytest.mark.asyncio
async def test_architecte_json_illisible():
    router, _ = _router("voici ma réponse en texte libre")
    arch, problems = await Architecte(router).produce_contract("une page web")
    assert arch is None
    assert problems and "JSON" in problems[0]


@pytest.mark.asyncio
async def test_architecte_schema_invalide():
    data = json.loads(_json_contrat())
    del data["version"]
    router, _ = _router(json.dumps(data))
    arch, problems = await Architecte(router).produce_contract("une page web")
    assert arch is None
    assert problems and "schéma invalide" in problems[0]


@pytest.mark.asyncio
async def test_architecte_problemes_metier():
    data = json.loads(_json_contrat())
    data["tasks"][0]["files"] = ["src/app.js"]  # hors périmètre frontend
    router, _ = _router(json.dumps(data))
    arch, problems = await Architecte(router).produce_contract("une page web")
    assert arch is not None
    assert any("hors du périmètre" in p for p in problems)


@pytest.mark.asyncio
async def test_boss_corrige_jusqu_a_validation():
    # Tour 1 : périmètre invalide. Tour 2 : contrat valide.
    invalide = json.loads(_json_contrat())
    invalide["tasks"][0]["files"] = ["src/app.js"]
    router, fake = _router(json.dumps(invalide), _json_contrat())

    logs: list[str] = []
    arch = await elaborer_contrat("une page web", router, log=logs.append)

    assert arch is not None and arch.version == 1
    assert len(fake.calls) == 2
    # Le second appel contient le feedback de correction.
    second_user = fake.calls[1][-1].content
    assert "hors du périmètre" in second_user
    assert any("refusé" in m for m in logs)


@pytest.mark.asyncio
async def test_boss_echec_apres_max_rounds():
    router, fake = _router("pas de json", "toujours pas")
    with pytest.raises(ContractError) as excinfo:
        await elaborer_contrat("une page web", router, max_rounds=2)
    assert "échec après 2 tours" in str(excinfo.value)
    assert len(fake.calls) == 2


@pytest.mark.asyncio
async def test_planifier_ecrit_le_contrat(tmp_path):
    router, _ = _router(_json_contrat())
    arch = await planifier("une page web", str(tmp_path), router, log=lambda _: None)
    chemin = tmp_path / "ARCHITECTURE.json"
    assert chemin.exists()
    loaded = load_contract(chemin)
    assert loaded == arch


def test_extract_json_object_variants():
    assert extract_json_object('{"a": 1}') == {"a": 1}
    assert extract_json_object('```json\n{"a": 2}\n```') == {"a": 2}
    assert extract_json_object('Voici :\n```\n{"a": 3}\n```\nfin') == {"a": 3}
    with pytest.raises(ContractParseError):
        extract_json_object("aucun objet ici")
