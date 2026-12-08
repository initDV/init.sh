"""Tests du Jalon 2 : schéma strict, version, validation mécanique, périmètres."""

from __future__ import annotations

import json

import pytest

from studio.contract import (
    Architecture,
    ContractError,
    dump_contract,
    load_contract,
    normalize_rel_path,
    path_matches,
    validate_architecture,
)


def _valid_contract() -> dict:
    return {
        "version": 1,
        "name": "page-presentation",
        "description": "Une page web de présentation",
        "stack": ["html", "css", "javascript"],
        "root": ".",
        "conventions": {"langue": "fr", "indentation": "2 espaces"},
        "agents": [
            {
                "name": "frontend",
                "role": "HTML et CSS",
                "allowed_paths": ["web/**", "*.css"],
            },
            {
                "name": "logic",
                "role": "Logique JavaScript",
                "allowed_paths": ["src/**"],
            },
        ],
        "files": [
            {"path": "web/index.html", "owner": "frontend", "description": "Page principale"},
            {"path": "web/styles.css", "owner": "frontend", "description": "Styles"},
            {"path": "src/app.js", "owner": "logic", "description": "Interactions"},
        ],
        "tasks": [
            {
                "id": "t1",
                "title": "Structure HTML et styles",
                "agent": "frontend",
                "files": ["web/index.html", "web/styles.css"],
                "depends_on": [],
                "acceptance": ["le HTML se valide"],
            },
            {
                "id": "t2",
                "title": "Interactions",
                "agent": "logic",
                "files": ["src/app.js"],
                "depends_on": ["t1"],
                "acceptance": ["node --check src/app.js"],
            },
        ],
        "acceptance": ["la page s'ouvre sans erreur"],
    }


def test_contrat_valide():
    arch = Architecture.model_validate(_valid_contract())
    assert validate_architecture(arch) == []
    assert arch.version == 1


def test_champ_supplementaire_refuse():
    data = _valid_contract()
    data["inconnu"] = "x"
    with pytest.raises(ContractError):
        load_contract_from_data(data)


def test_version_0_refusee():
    data = _valid_contract()
    data["version"] = 0
    with pytest.raises(ContractError):
        load_contract_from_data(data)


def test_type_strict_refuse():
    data = _valid_contract()
    data["version"] = "1"
    with pytest.raises(ContractError):
        load_contract_from_data(data)


def test_agent_inconnu_dans_tache():
    data = _valid_contract()
    data["tasks"][0]["agent"] = "designer"
    problems = problems_from_data(data)
    assert any("agent inconnu" in p for p in problems)


def test_fichier_hors_perimetre():
    data = _valid_contract()
    data["tasks"][0]["files"] = ["src/app.js"]
    problems = problems_from_data(data)
    assert any("hors du périmètre" in p for p in problems)


def test_fichier_appartient_a_un_autre_agent():
    data = _valid_contract()
    # Le fichier existe et appartient à logic, mais la tâche est frontend.
    data["tasks"][0]["files"] = ["src/app.js"]
    data["agents"][0]["allowed_paths"] = ["**"]
    problems = problems_from_data(data)
    assert any("appartient à" in p for p in problems)


def test_cycle_de_dependances():
    data = _valid_contract()
    data["tasks"][0]["depends_on"] = ["t2"]
    problems = problems_from_data(data)
    assert any("cycle de dépendances" in p for p in problems)


def test_dependance_inconnue():
    data = _valid_contract()
    data["tasks"][1]["depends_on"] = ["t99"]
    problems = problems_from_data(data)
    assert any("dépendance inconnue" in p for p in problems)


def test_chemin_remontant_refuse():
    with pytest.raises(ValueError):
        normalize_rel_path("../secret.txt")


def test_chemin_absolu_refuse():
    with pytest.raises(ValueError):
        normalize_rel_path("/etc/passwd")


def test_path_matches():
    assert path_matches("web/**", "web/index.html")
    assert path_matches("web/**", "web/js/app.js")
    assert path_matches("web/*", "web/index.html")
    assert not path_matches("web/**", "src/app.js")
    assert path_matches("*.css", "src/styles.css")
    assert path_matches("index.html", "index.html")
    assert not path_matches("index.html", "web/index.html")


def test_bump_version():
    arch = Architecture.model_validate(_valid_contract())
    bumped = arch.bump_version()
    assert bumped.version == 2
    assert arch.version == 1  # l'original n'est pas muté


def test_roundtrip_json(tmp_path):
    arch = Architecture.model_validate(_valid_contract())
    path = tmp_path / "ARCHITECTURE.json"
    dump_contract(arch, path)
    loaded = load_contract(path)
    assert loaded == arch


def test_fichier_absent():
    with pytest.raises(ContractError) as excinfo:
        load_contract("/tmp/n-existe-pas.json")
    assert "fichier absent" in str(excinfo.value)


def test_json_illisible(tmp_path):
    path = tmp_path / "ARCHITECTURE.json"
    path.write_text("{ pas du json", encoding="utf-8")
    with pytest.raises(ContractError) as excinfo:
        load_contract(path)
    assert "JSON illisible" in str(excinfo.value)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def load_contract_from_data(data: dict) -> Architecture:
    try:
        arch = Architecture.model_validate(data)
    except Exception as exc:
        raise ContractError([f"schéma invalide : {exc}"])
    problems = validate_architecture(arch)
    if problems:
        raise ContractError(problems)
    return arch


def problems_from_data(data: dict) -> list[str]:
    arch = Architecture.model_validate(data)
    return validate_architecture(arch)
