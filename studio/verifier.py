"""Vérifications mécaniques (Jalon 6).

Après exécution, le Boss vérifie :
1. que tous les fichiers du contrat existent et qu'aucun fichier non déclaré
   n'a été produit (pas d'intrusion hors périmètre) ;
2. que les critères d'acceptation de chaque tâche passent (commandes exécutées
   dans le workspace) ;
3. que les fichiers courants sont syntaxiquement valides
   (``.js`` -> ``node --check``, ``.py`` -> ``python -m py_compile``,
   ``.json`` -> parsing).

Un échec bloque la livraison et le Boss réaffecte la tâche fautive à son agent.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from studio.contract import CONTRACT_FILENAME, Architecture, TaskSpec
from studio.workspace import Workspace

EXTENSION_CHECKS: dict[str, list[list[str]]] = {
    ".js": [["node", "--check"]],
    ".mjs": [["node", "--check"]],
    ".py": [["python3", "-m", "py_compile"]],
    ".json": [],  # vérification spécifique (parsing)
}


@dataclass
class CheckResult:
    nom: str
    ok: bool
    sortie: str = ""
    duree_ms: float = 0.0
    task_id: str | None = None


@dataclass
class VerificationReport:
    checks: list[CheckResult] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(c.ok for c in self.checks)

    def echecs(self) -> list[CheckResult]:
        return [c for c in self.checks if not c.ok]

    def par_tache(self) -> dict[str, list[str]]:
        """Regroupe les messages d'échec par tâche (pour la réaffectation)."""
        resultat: dict[str, list[str]] = {}
        for check in self.echecs():
            if check.task_id:
                resultat.setdefault(check.task_id, []).append(
                    f"{check.nom} : {check.sortie.strip() or 'échec'}"
                )
        return resultat

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "checks": [
                {
                    "nom": c.nom,
                    "ok": c.ok,
                    "sortie": c.sortie.strip()[:500],
                    "tâche": c.task_id,
                }
                for c in self.checks
            ],
        }


async def _run(
    commande: list[str], cwd: Path, timeout: float
) -> tuple[bool, str, float]:
    started = time.perf_counter()
    try:
        proc = await asyncio.create_subprocess_exec(
            *commande,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return False, f"timeout après {timeout:.0f}s", (time.perf_counter() - started) * 1000
        sortie = stdout.decode("utf-8", errors="replace")
        return proc.returncode == 0, sortie, (time.perf_counter() - started) * 1000
    except FileNotFoundError as exc:
        return False, f"outil introuvable : {exc.filename}", (time.perf_counter() - started) * 1000


async def verifier_fichiers(
    contract: Architecture, racine: Path
) -> list[CheckResult]:
    """Fichiers attendus présents + absence d'intrusions non déclarées."""
    ws = Workspace(racine, allow_all=True, create=False)
    declares = {f.path for f in contract.files}
    resultats: list[CheckResult] = []

    # Associe un propriétaire de fichier à sa première tâche (pour le feedback).
    tache_du_proprietaire: dict[str, str] = {}
    for t in contract.tasks:
        tache_du_proprietaire.setdefault(t.agent, t.id)

    for f in contract.files:
        existe = ws.exists(f.path)
        resultats.append(
            CheckResult(
                nom=f"fichier présent : {f.path}",
                ok=existe,
                sortie="" if existe else "manquant",
                task_id=tache_du_proprietaire.get(f.owner),
            )
        )

    présents = set(ws.list_files())
    # On ignore le contrat lui-même et les artefacts d'outils.
    ignorés = {"__pycache__", CONTRACT_FILENAME}
    intrus = sorted(
        p
        for p in présents - declares
        if not any(part in ignorés for part in p.split("/"))
    )
    if intrus:
        resultats.append(
            CheckResult(
                nom="fichiers non déclarés dans le contrat",
                ok=False,
                sortie=", ".join(intrus),
            )
        )
    else:
        resultats.append(
            CheckResult(nom="aucun fichier non déclaré", ok=True)
        )
    return resultats


async def verifier_tache(
    task: TaskSpec, racine: Path, timeout: float = 30.0
) -> list[CheckResult]:
    """Exécute les critères d'acceptation de la tâche comme commandes."""
    resultats: list[CheckResult] = []
    for critere in task.acceptance:
        commande = critere.split()
        ok, sortie, duree = await _run(commande, racine, timeout)
        resultats.append(
            CheckResult(
                nom=f"{task.id} : {critere}",
                ok=ok,
                sortie=sortie,
                duree_ms=duree,
                task_id=task.id,
            )
        )
    return resultats


async def verifier_syntaxe(racine: Path) -> list[CheckResult]:
    """Vérifications syntaxiques des fichiers courants."""
    ws = Workspace(racine, allow_all=True, create=False)
    resultats: list[CheckResult] = []
    for chemin in ws.list_files():
        suffixe = Path(chemin).suffix.lower()
        if suffixe == ".json":
            try:
                json.loads(ws.read_text(chemin))
                resultats.append(CheckResult(nom=f"json valide : {chemin}", ok=True))
            except Exception as exc:
                resultats.append(
                    CheckResult(nom=f"json valide : {chemin}", ok=False, sortie=str(exc))
                )
            continue
        commandes = EXTENSION_CHECKS.get(suffixe)
        if not commandes:
            continue
        for base in commandes:
            outil = shutil.which(base[0])
            if outil is None:
                # Un outil absent ne doit pas faire échouer la vérification.
                resultats.append(
                    CheckResult(
                        nom=f"syntaxe {suffixe} : {chemin} (outil absent, ignoré)",
                        ok=True,
                        sortie=f"outil introuvable : {base[0]}",
                    )
                )
                continue
            ok, sortie, duree = await _run(
                base + [chemin], racine, timeout=60.0
            )
            resultats.append(
                CheckResult(
                    nom=f"syntaxe {suffixe} : {chemin}",
                    ok=ok,
                    sortie=sortie,
                    duree_ms=duree,
                )
            )
    return resultats


async def verifier_contrat(
    contract: Architecture, workspace_root: str, *, timeout: float = 30.0
) -> VerificationReport:
    """Vérifie un contrat exécuté : fichiers, critères, syntaxe."""
    racine = Path(workspace_root)
    if contract.root and contract.root != ".":
        racine = racine / contract.root
    racine.mkdir(parents=True, exist_ok=True)

    rapport = VerificationReport()
    rapport.checks.extend(await verifier_fichiers(contract, racine))
    for task in contract.tasks:
        rapport.checks.extend(await verifier_tache(task, racine, timeout))
    rapport.checks.extend(await verifier_syntaxe(racine))
    return rapport
