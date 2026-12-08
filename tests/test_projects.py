"""Tests du registre de projets et de la commande ``studio projets``."""

from __future__ import annotations

import json

from studio.config import Config
from studio.projects import PROJECTS_FILE, ProjectRegistry


def _registry(tmp_path) -> ProjectRegistry:
    return ProjectRegistry(tmp_path / "etat" / PROJECTS_FILE)


def test_enregistrer_et_lister(tmp_path):
    r = _registry(tmp_path)
    r.enregistrer("alpha", "/tmp/alpha", version=1)
    r.enregistrer("beta", "/tmp/beta", version=2, dernier_run="réussi")
    noms = [p.name for p in r.lister()]
    assert set(noms) == {"alpha", "beta"}
    beta = r.rechercher("beta")
    assert beta.version == 2
    assert beta.dernier_run == "réussi"


def test_persistance(tmp_path):
    r = _registry(tmp_path)
    r.enregistrer("alpha", "/tmp/alpha", version=3)
    r2 = _registry(tmp_path)
    assert r2.rechercher("alpha").version == 3


def test_mise_a_jour_conserve_le_run(tmp_path):
    r = _registry(tmp_path)
    r.enregistrer("alpha", "/tmp/alpha", version=1, dernier_run="échec")
    r.enregistrer("alpha", "/tmp/alpha", version=2)
    projet = r.rechercher("alpha")
    assert projet.version == 2
    assert projet.dernier_run == "échec"


def test_retirer(tmp_path):
    r = _registry(tmp_path)
    r.enregistrer("alpha", "/tmp/alpha")
    assert r.retirer("alpha") is True
    assert r.retirer("alpha") is False
    assert len(r) == 0


def test_commande_projets(capsys, tmp_path):
    from studio.cli import main

    r = ProjectRegistry(tmp_path / "etat" / PROJECTS_FILE)
    r.enregistrer("demo", "/tmp/demo", version=1, dernier_run="réussi")

    code = main(["projets", "--state-dir", str(tmp_path / "etat")])
    out = capsys.readouterr().out
    assert code == 0
    assert "demo" in out
    assert "/tmp/demo" in out
    assert "réussi" in out


def test_commande_projets_retirer(capsys, tmp_path):
    from studio.cli import main

    r = ProjectRegistry(tmp_path / "etat" / PROJECTS_FILE)
    r.enregistrer("demo", "/tmp/demo", version=1)
    code = main(["projets", "--state-dir", str(tmp_path / "etat"), "--retirer", "demo"])
    out = capsys.readouterr().out
    assert code == 0
    assert "retiré" in out
    # Recharge depuis le disque (la CLI a sa propre instance de registre).
    assert _registry(tmp_path).rechercher("demo") is None


def test_demande_enregistre_le_projet(capsys, tmp_path, monkeypatch):
    import json as _json

    from studio.cli import main
    from studio.providers import ChatResult, LLMProvider, Router

    class Fake(LLMProvider):
        name = "fake"
        model = "m"

        async def complete(self, messages, *, temperature=0.2, max_tokens=None, use_cache=True):
            return ChatResult(text=_json.dumps({"ok": True}), provider="fake", model="m")

    # Le registre doit être isolé dans tmp_path.
    monkeypatch.setattr("studio.cli.build_router", lambda cfg, **kw: Router([Fake()]))

    # Un contrat minimal est requis pour l'élaboration ; on utilise le simulé.
    from studio.simulation import CONTRAT_SIMULE

    class Sim(LLMProvider):
        name = "sim"
        model = "m"

        async def complete(self, messages, *, temperature=0.2, max_tokens=None, use_cache=True):
            return ChatResult(
                text="```json\n" + _json.dumps(CONTRAT_SIMULE) + "\n```",
                provider="sim",
                model="m",
            )

    monkeypatch.setattr("studio.cli.build_router", lambda cfg, **kw: Router([Sim()]))
    code = main(
        [
            "demande",
            "page web",
            "--workspace",
            str(tmp_path / "projet"),
            "--state-dir",
            str(tmp_path / "etat"),
        ]
    )
    assert code == 0
    registre = ProjectRegistry(tmp_path / "etat" / PROJECTS_FILE)
    projet = registre.rechercher("demo-selftest")
    assert projet is not None
    assert projet.version == 1
