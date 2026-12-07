"""Session de travail persistée (Jalon 7).

Le studio écrit, dans ``<workspace>/.studio/`` :
- ``session.json`` : état de la session (projet, version du contrat,
  statistiques du routeur, dernier rapport d'exécution) ;
- ``events.jsonl`` : journal horodaté des événements (Boss, agents, tâches,
  vérifications), qui alimente ``studio logs`` et la visualisation (J8).

C'est aussi la base de la reprise après interruption (J9).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Iterable

SESSION_DIR = ".studio"
SESSION_FILE = "session.json"
EVENTS_FILE = "events.jsonl"


class SessionStore:
    """Stockage de session et journal d'événements."""

    def __init__(self, workspace: str | Path) -> None:
        self.workspace = Path(workspace)
        self.dir = self.workspace / SESSION_DIR
        self.dir.mkdir(parents=True, exist_ok=True)
        self.session_path = self.dir / SESSION_FILE
        self.events_path = self.dir / EVENTS_FILE

    # -- session ----------------------------------------------------------- #

    def load(self) -> dict[str, Any]:
        if not self.session_path.exists():
            return {}
        try:
            return json.loads(self.session_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def update(self, **champs: Any) -> dict[str, Any]:
        data = self.load()
        data.update(champs)
        data["derniere_activite"] = time.time()
        self.session_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return data

    def reset(self) -> None:
        for path in (self.session_path, self.events_path):
            if path.exists():
                path.unlink()

    # -- journal ----------------------------------------------------------- #

    def append(self, type_: str, message: str, **extra: Any) -> dict[str, Any]:
        evenement = {
            "timestamp": time.time(),
            "type": type_,
            "message": message,
            **extra,
        }
        with self.events_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(evenement, ensure_ascii=False) + "\n")
        return evenement

    def tail(self, n: int = 50, *, since: float | None = None) -> list[dict[str, Any]]:
        if not self.events_path.exists():
            return []
        lignes: list[dict[str, Any]] = []
        for ligne in self.events_path.read_text(encoding="utf-8").splitlines():
            ligne = ligne.strip()
            if not ligne:
                continue
            try:
                evenement = json.loads(ligne)
            except json.JSONDecodeError:
                continue
            if since is not None and evenement.get("timestamp", 0) < since:
                continue
            lignes.append(evenement)
        return lignes[-n:]

    def __len__(self) -> int:
        return len(self.tail(10**9))


def logger_vers_store(store: SessionStore, type_: str = "info"):
    """Retourne un ``Log`` qui écrit à la fois sur stdout et dans le journal."""

    def logger(message: str) -> None:
        print(message)
        store.append(type_, message)

    return logger


def resumer_rapport(workspace: str | Path) -> dict[str, Any] | None:
    """Recharge le dernier rapport d'exécution (pour ``run --reprendre``)."""
    store = SessionStore(workspace)
    data = store.load()
    return data.get("dernier_rapport")


def enregistrer_rapport(workspace: str | Path, rapport: Any) -> None:
    store = SessionStore(workspace)
    store.update(dernier_rapport=rapport.as_dict() if hasattr(rapport, "as_dict") else rapport)
