"""Le Boss : orchestre la session (Jalon 3 — élaboration du contrat).

La version actuelle gère la boucle Architecte -> validation mécanique ->
correction, bornée par ``max_rounds``. Les jalons 4 à 6 étendront le Boss au
découpage des tâches, à l'exécution parallèle et à la vérification.
"""

from __future__ import annotations

from typing import Callable

from studio.agents.architecte import Architecte
from studio.contract import CONTRACT_FILENAME, Architecture, ContractError, dump_contract
from studio.providers import Router

Log = Callable[[str], None]


def _default_log(message: str) -> None:
    print(message)


async def elaborer_contrat(
    demande: str,
    router: Router,
    *,
    max_rounds: int = 3,
    log: Log = _default_log,
) -> Architecture:
    """Produit un contrat validé mécaniquement, avec corrections bornées.

    Lève ``ContractError`` si aucune version valide n'est obtenue après
    ``max_rounds`` itérations.
    """
    architecte = Architecte(router)
    existing: Architecture | None = None
    feedback: list[str] | None = None
    derniers: list[str] = []

    for tour in range(1, max_rounds + 1):
        log(f"[Boss] Tour {tour}/{max_rounds} — appel de l'Architecte…")
        arch, problems = await architecte.produce_contract(
            demande, existing=existing, feedback=feedback
        )
        if not problems:
            log(f"[Boss] Contrat validé au tour {tour} (version {arch.version}).")
            return arch
        derniers = problems
        log(f"[Boss] Contrat refusé au tour {tour} :")
        for probleme in problems:
            log(f"         - {probleme}")
        existing, feedback = arch, problems

    raise ContractError(
        [f"échec après {max_rounds} tours"] + derniers
    )


async def planifier(
    demande: str,
    workspace: str,
    router: Router,
    *,
    max_rounds: int = 3,
    log: Log = _default_log,
) -> Architecture:
    """Élabore le contrat et l'écrit dans ``workspace/ARCHITECTURE.json``."""
    arch = await elaborer_contrat(demande, router, max_rounds=max_rounds, log=log)
    chemin = f"{workspace.rstrip('/')}/{CONTRACT_FILENAME}"
    dump_contract(arch, chemin)
    log(f"[Boss] Contrat écrit : {chemin}")
    return arch
