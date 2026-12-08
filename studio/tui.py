"""TUI légère (Textual) — voir le Boss et les agents au travail (Jalon 8).

Dépend de l'extra ``tui`` (``pip install -e ".[tui]"``). Import paresseux :
le reste du studio fonctionne sans Textual.

Raccourcis :
    r  Relancer l'exécution du contrat
    p  Reprendre (tâches déjà réussies non relancées)
    v  Valider le projet sans exécuter
    q  Quitter
"""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, Header, Label, ListItem, ListView, RichLog

from studio.config import load_config
from studio.contract import CONTRACT_FILENAME, ContractError, load_contract
from studio.providers import LLMError, build_router
from studio.session import SessionStore
from studio.tasks import TaskState
from studio.verifier import verifier_contrat
from studio.workspace import Workspace

_LABELS = {
    TaskState.DONE: "[green]●[/green]",
    TaskState.FAILED: "[red]●[/red]",
    TaskState.BLOCKED: "[yellow]●[/yellow]",
    TaskState.RUNNING: "[blue]●[/blue]",
    TaskState.PENDING: "[gray]●[/gray]",
}


class StudioApp(App[None]):
    """Écran de suivi : tâches, journal, actions."""

    TITLE = "init.sh — studio"
    BINDINGS = [
        Binding("r", "relancer", "Relancer", show=True),
        Binding("p", "reprendre", "Reprendre", show=True),
        Binding("v", "valider", "Valider", show=True),
        Binding("q", "quitter", "Quitter", show=True),
    ]

    def __init__(self, workspace: str | Path) -> None:
        super().__init__()
        self.workspace = Path(workspace)
        self.store = SessionStore(self.workspace)
        self.en_cours = False
        self.message = ""
        self._taches: list[tuple[str, str, str]] = []  # (id, agent, titre)

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal():
            yield ListView(id="taches")
            yield RichLog(id="journal", wrap=True, highlight=False)
        with Vertical():
            yield Label("", id="statut")
        yield Footer()

    def on_mount(self) -> None:
        try:
            arch = load_contract(self.workspace / CONTRACT_FILENAME)
            self._taches = [(t.id, t.agent, t.title) for t in arch.tasks]
        except (ContractError, OSError):
            self._taches = []
        self.set_interval(1.0, self.rafraichir)
        self.rafraichir()

    # -- affichage --------------------------------------------------------- #

    def rafraichir(self) -> None:
        evenements = self.store.tail(2000)
        journal = self.query_one("#journal", RichLog)
        # Écriture incrémentale : on compare au nombre de lignes déjà écrites.
        deja = getattr(self, "_journal_lignes", 0)
        for e in evenements[deja:]:
            journal.write(f"[{e['type']}] {e['message']}")
        self._journal_lignes = len(evenements)

        session = self.store.load()
        rapport = session.get("dernier_rapport") or {}
        etats = (rapport.get("tasks") or {}) if isinstance(rapport, dict) else {}
        statut = self.query_one("#statut", Label)
        texte = f"projet : {session.get('projet', self.workspace.name)}"
        if self.en_cours:
            texte += "  —  [blue]exécution en cours…[/blue]"
        elif self.message:
            texte += f"  —  {self.message}"
        statut.update(texte)

        liste = self.query_one("#taches", ListView)
        liste.clear()
        for tid, agent, titre in self._taches:
            etat = (etats.get(tid) or {}).get("state", TaskState.PENDING.value)
            pastille = _LABELS.get(TaskState(etat), _LABELS[TaskState.PENDING])
            liste.append(ListItem(Label(f"{pastille} {tid} [{agent}] {titre}")))
        if not self._taches:
            liste.append(ListItem(Label("(aucune tâche)")))

    # -- actions ----------------------------------------------------------- #

    def _demarrer_travail(self, fonction) -> None:
        if self.en_cours:
            self.message = "une exécution est déjà en cours"
            self.rafraichir()
            return
        self.en_cours = True
        self.message = ""
        threading.Thread(target=fonction, daemon=True).start()
        self.rafraichir()

    def action_relancer(self) -> None:
        self._demarrer_travail(lambda: self._travail(False))

    def action_reprendre(self) -> None:
        self._demarrer_travail(lambda: self._travail(True))

    def action_valider(self) -> None:
        self._demarrer_travail(self._valider)

    def _valider(self) -> None:
        try:
            arch = load_contract(self.workspace / CONTRACT_FILENAME)
            rapport = asyncio.run(
                verifier_contrat(arch, str(self.workspace))
            )
            self.message = "vérifications : OK" if rapport.ok else "vérifications : en échec"
            self.store.append("boss", "Vérifications (TUI) : " + ("OK" if rapport.ok else "en échec"))
        except Exception as exc:
            self.message = f"vérification impossible : {exc}"
        finally:
            self.en_cours = False

    def _travail(self, reprendre: bool) -> None:
        try:
            arch = load_contract(self.workspace / CONTRACT_FILENAME)
            cfg = load_config()
            router = build_router(cfg, cache_dir=str(cfg.resolved_cache_dir()))
            pre_done: set[str] = set()
            if reprendre:
                rapport = self.store.load().get("dernier_rapport") or {}
                pre_done = {
                    tid
                    for tid, s in (rapport.get("tasks") or {}).items()
                    if s.get("state") == TaskState.DONE.value
                }
            from studio.runner import executer_et_verifier

            report, verification = asyncio.run(
                executer_et_verifier(
                    arch,
                    str(self.workspace),
                    router,
                    pre_done=pre_done,
                )
            )
            self.message = (
                "exécution terminée : "
                + ("OK" if (report.ok and verification.ok) else "en échec")
            )
        except (ContractError, LLMError, OSError) as exc:
            self.message = f"échec : {exc}"
        except Exception as exc:  # sécurité
            self.message = f"échec : {type(exc).__name__}: {exc}"
        finally:
            self.en_cours = False

    def action_quitter(self) -> None:
        self.exit()
