"""TUI légère (Textual) — voir le Boss et les agents au travail (Jalon 8).

Dépend de l'extra ``tui`` (``pip install -e ".[tui]"``). Import paresseux :
le reste du studio fonctionne sans Textual.
"""

from __future__ import annotations

from pathlib import Path

from textual.app import App, ComposeResult
from textual.containers import Horizontal
from textual.widgets import Footer, Header, Label, ListItem, ListView, RichLog

from studio.session import SessionStore


class StudioApp(App[None]):
    """Écran de suivi : journal des événements + fichiers du projet."""

    TITLE = "init.sh — studio"
    workspace: Path

    def __init__(self, workspace: str | Path) -> None:
        super().__init__()
        self.workspace = Path(workspace)
        self._depuis = 0.0

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal():
            yield ListView(id="taches")
            yield RichLog(id="journal", wrap=True, highlight=False)
        yield Footer()

    def on_mount(self) -> None:
        self.set_interval(1.0, self.rafraichir)
        self.rafraichir()

    def rafraichir(self) -> None:
        store = SessionStore(self.workspace)
        evenements = store.tail(500, since=self._depuis)
        journal = self.query_one("#journal", RichLog)
        taches = self.query_one("#taches", ListView)
        for e in evenements:
            self._depuis = max(self._depuis, e["timestamp"])
            journal.write(f"[{e['type']}] {e['message']}")
        session = store.load()
        rapport = session.get("dernier_rapport") or {}
        statut = "aucun run" if not rapport else (
            "réussi" if rapport.get("ok") else "en échec"
        )
        self.sub_title = (
            f"{session.get('projet', self.workspace.name)} — dernier run : {statut}"
        )
        if not taches.children:
            from studio.workspace import Workspace

            for f in Workspace(self.workspace, allow_all=True, create=False).list_files():
                taches.append(ListItem(Label(f)))
