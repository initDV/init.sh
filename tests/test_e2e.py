"""Test de bout en bout simulé : demande → contrat → exécution → vérification → reprise."""

from __future__ import annotations

import pytest

from studio.cli import main
from studio.contract import load_contract
from studio.orchestrator import elaborer_contrat
from studio.providers import Router
from studio.runner import executer_et_verifier
from studio.simulation import SimulatedProvider
from studio.tasks import TaskState


@pytest.mark.asyncio
async def test_bout_en_bout_simule(tmp_path):
    provider = SimulatedProvider()
    router = Router([provider])

    # 1. L'Architecte produit un contrat valide.
    arch = await elaborer_contrat("une page web de présentation", router)
    assert arch.name == "demo-selftest"
    assert arch.version == 1

    # 2. Exécution + vérifications.
    report, verification = await executer_et_verifier(
        arch, str(tmp_path), router
    )
    assert report.ok
    assert verification.ok
    assert (tmp_path / "web" / "index.html").exists()
    assert (tmp_path / "web" / "styles.css").exists()
    assert (tmp_path / "src" / "app.js").exists()

    # 3. Reprise : aucune tâche relancée, donc aucun appel LLM supplémentaire.
    pre_done = {
        tid for tid, s in report.statuses.items() if s.state == TaskState.DONE
    }
    assert pre_done == {"t1", "t2"}
    appels_avant = provider.appels
    report2, verification2 = await executer_et_verifier(
        arch, str(tmp_path), router, pre_done=pre_done
    )
    assert report2.ok and verification2.ok
    assert provider.appels == appels_avant


def test_commande_selftest(capsys, tmp_path):
    code = main(["selftest", "--workspace", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 0
    assert "Simulation : OK" in out
    assert "Reprise    : OK" in out
    assert (tmp_path / "ARCHITECTURE.json").exists()
    assert load_contract(tmp_path / "ARCHITECTURE.json").name == "demo-selftest"
    assert (tmp_path / "web" / "index.html").exists()
    assert (tmp_path / ".studio" / "events.jsonl").exists()


def test_selftest_reel_sans_cle(capsys, tmp_path):
    code = main(["selftest", "--workspace", str(tmp_path), "--reel"])
    capture = capsys.readouterr()
    assert code == 2
    assert "Ajoutez une clé gratuite" in capture.err
    assert "Simulation : OK" in capture.out
