"""Tests du Jalon 0 (CLI) et du Jalon 3 (commande ``demande``)."""

from __future__ import annotations

import json

from studio import __version__
from studio.cli import build_parser, main
from studio.providers import ChatResult, LLMProvider, Router
from studio.session import SessionStore


class _FakeProvider(LLMProvider):
    name = "fake"
    model = "fake-1"

    def __init__(self, text: str) -> None:
        self.text = text

    async def complete(self, messages, *, temperature=0.2, max_tokens=None, use_cache=True):
        return ChatResult(text=self.text, provider=self.name, model=self.model)


def _contrat_json() -> str:
    return json.dumps(
        {
            "version": 1,
            "name": "page",
            "description": "page de présentation",
            "stack": ["html", "css"],
            "agents": [
                {"name": "frontend", "role": "HTML/CSS", "allowed_paths": ["web/**"]}
            ],
            "files": [{"path": "web/index.html", "owner": "frontend"}],
            "tasks": [
                {
                    "id": "t1",
                    "title": "Page",
                    "agent": "frontend",
                    "files": ["web/index.html"],
                    "acceptance": ["python -m http.server"],
                }
            ],
        }
    )


def test_version():
    parser = build_parser()
    assert parser.prog == "studio"


def test_demande_sans_fournisseur(capsys):
    code = main(["demande", "créer une page web de présentation"])
    out = capsys.readouterr()
    assert code == 2
    assert "aucun fournisseur" in out.err


def test_demande_planifie_et_ecrit_le_contrat(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "studio.cli.build_router",
        lambda cfg, **kw: Router([_FakeProvider(_contrat_json())]),
    )
    code = main(
        [
            "demande",
            "une page web de présentation",
            "--workspace",
            str(tmp_path / "projet"),
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "Contrat : page (version 1)" in out
    assert "[frontend] t1 — Page" in out
    assert (tmp_path / "projet" / "ARCHITECTURE.json").exists()


def test_info_sans_configuration(capsys):
    code = main(["info"])
    out = capsys.readouterr().out
    assert code == 0
    assert __version__ in out


def _contrat_deux_taches() -> str:
    return json.dumps(
        {
            "version": 2,
            "name": "deux",
            "description": "deux tâches",
            "stack": ["html"],
            "agents": [{"name": "frontend", "role": "HTML", "allowed_paths": ["web/**"]}],
            "files": [
                {"path": "web/index.html", "owner": "frontend"},
                {"path": "web/autre.html", "owner": "frontend"},
            ],
            "tasks": [
                {
                    "id": "t1",
                    "title": "Accueil",
                    "agent": "frontend",
                    "files": ["web/index.html"],
                    "acceptance": ["test -f web/index.html"],
                },
                {
                    "id": "t2",
                    "title": "Autre",
                    "agent": "frontend",
                    "files": ["web/autre.html"],
                    "depends_on": ["t1"],
                    "acceptance": ["test -f web/autre.html"],
                },
            ],
        }
    )


def test_plan_affiche_ordonnancement(capsys, tmp_path):
    (tmp_path / "ARCHITECTURE.json").write_text(_contrat_deux_taches())
    code = main(["plan", "--workspace", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 0
    assert "Projet : deux (version 2)" in out
    assert "1. [frontend] t1 : Accueil" in out
    assert "2. [frontend] t2 : Autre" in out
    assert "après t1" in out


def test_valider_ok(capsys, tmp_path):
    (tmp_path / "ARCHITECTURE.json").write_text(_contrat_deux_taches())
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "index.html").write_text("<h1>a</h1>")
    (tmp_path / "web" / "autre.html").write_text("<h1>b</h1>")
    code = main(["valider", "--workspace", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 0
    assert "Vérifications : OK" in out


def test_valider_ko(capsys, tmp_path):
    (tmp_path / "ARCHITECTURE.json").write_text(_contrat_deux_taches())
    code = main(["valider", "--workspace", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 1
    assert "en échec" in out


def test_status_affiche_l_etat(capsys, tmp_path):
    (tmp_path / "ARCHITECTURE.json").write_text(_contrat_deux_taches())
    store = SessionStore(tmp_path)
    store.update(projet="deux")
    store.append("boss", "Exécution de deux")
    code = main(["status", "--workspace", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 0
    assert "Projet   : deux (version 2)" in out
    assert "Derniers événements" in out
    assert "Exécution de deux" in out


def test_logs_affiche_le_journal(capsys, tmp_path):
    store = SessionStore(tmp_path)
    store.append("info", "ligne 1")
    store.append("info", "ligne 2")
    code = main(["logs", "--workspace", str(tmp_path), "-n", "5"])
    out = capsys.readouterr().out
    assert code == 0
    assert "ligne 1" in out and "ligne 2" in out
