"""Exécution d'un contrat : agents + workspace étanche (Jalon 5).

Le Boss ordonnance les tâches (Jalon 4) ; chaque tâche est confiée à l'agent du
contrat, qui produit des fichiers dans **son seul périmètre**. Le workspace
rejette mécaniquement toute écriture hors zone : la tâche échoue, aucun fichier
n'est écrit.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from studio.agents.registry import agent_for
from studio.contract import Architecture, TaskSpec
from studio.providers import Router
from studio.tasks import ExecutionReport, Log, TaskQueue
from studio.verifier import VerificationReport, verifier_contrat
from studio.workspace import Workspace


def _project_root(workspace_root: str, contract: Architecture) -> Path:
    root = Path(workspace_root)
    if contract.root and contract.root != ".":
        root = root / contract.root
    return root


async def executer_contrat(
    contract: Architecture,
    workspace_root: str,
    router: Router,
    *,
    concurrency: int = 2,
    log: Log | None = None,
    feedback: dict[str, list[str]] | None = None,
    pre_done: set[str] | None = None,
) -> ExecutionReport:
    """Exécute toutes les tâches du contrat et écrit les fichiers produits.

    ``feedback`` associe un identifiant de tâche aux échecs de vérification à
    corriger (réaffectation après vérification).
    """
    racine = _project_root(workspace_root, contract)
    specs = {a.name: a for a in contract.agents}
    retours = feedback or {}

    async def worker(task: TaskSpec) -> dict[str, Any]:
        agent = agent_for(task.agent, router)
        allowed = specs[task.agent].allowed_paths if task.agent in specs else []
        ws = Workspace(racine, allowed)
        produits = await agent.produce(task, contract, feedback=retours.get(task.id))
        ecrits: list[str] = []
        for chemin, contenu in produits.items():
            ws.write_text(chemin, contenu)
            ecrits.append(chemin)
        return {"agent": task.agent, "fichiers": ecrits}

    queue = TaskQueue(
        contract.tasks, concurrency=concurrency, log=log, pre_done=pre_done or set()
    )
    return await queue.run(worker)


async def executer_et_verifier(
    contract: Architecture,
    workspace_root: str,
    router: Router,
    *,
    concurrency: int = 2,
    max_repairs: int = 2,
    timeout: float = 30.0,
    log: Log | None = None,
    pre_done: set[str] | None = None,
) -> tuple[ExecutionReport, Any]:
    """Exécute, vérifie, puis réaffecte les tâches fautives (boucle bornée).

    Retourne ``(rapport d'exécution, rapport de vérification)``. La livraison
    n'est considérée comme prête que si ``verification.ok``.
    """
    feedback: dict[str, list[str]] = {}
    rapport = None
    verification: VerificationReport | None = None

    for tour in range(max_repairs + 1):
        if log:
            suffixe = f" (réparation {tour}/{max_repairs})" if tour else ""
            log(f"[Boss] Exécution{suffixe}…")
        rapport = await executer_contrat(
            contract,
            workspace_root,
            router,
            concurrency=concurrency,
            log=log,
            feedback=feedback,
            pre_done=pre_done or set(),
        )
        verification = await verifier_contrat(
            contract, workspace_root, timeout=timeout
        )
        if verification.ok:
            if log:
                log(f"[Boss] Vérifications réussies au tour {tour}.")
            return rapport, verification

        feedback = verification.par_tache()
        if log:
            log(f"[Boss] Vérifications en échec au tour {tour} :")
            for message in feedback.values():
                for ligne in message:
                    log(f"         - {ligne}")
        if tour >= max_repairs:
            break
        if not rapport.ok and not feedback:
            # Échec d'exécution sans retour exploitable : inutile de boucler.
            break

    return rapport, verification
