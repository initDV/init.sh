"""Registre de projets (Jalon « projets multiples »).

Le studio peut gérer plusieurs workspaces. Le registre, persisté dans
``<state_dir>/projects.json``, répertorie chaque projet : nom, workspace,
version du contrat, dernier état d'exécution et date de mise à jour.

C'est ce qui permet de ``liste`` ses projets, de retrouver un projet et de le
reprendre plus tard.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from studio.config import Config, load_config

PROJECTS_FILE = "projects.json"


@dataclass
class Project:
    name: str
    workspace: str
    version: int | None = None
    dernier_run: str | None = None
    maj: float = field(default_factory=time.time)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class ProjectRegistry:
    """Registre persisté des projets, indexé par nom."""

    def __init__(self, path: str | Path | None = None, *, config: Config | None = None) -> None:
        cfg = config or load_config()
        self.path = Path(path) if path else cfg.resolved_state_dir() / PROJECTS_FILE
        self._projets: dict[str, Project] = {}
        self._charger()

    def _charger(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return
        for brut in data.get("projets", []):
            try:
                projet = Project(**brut)
            except Exception:
                continue
            self._projets[projet.name] = projet

    def _sauver(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"projets": [p.as_dict() for p in self._projets.values()]}
        self.path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def enregistrer(
        self,
        nom: str,
        workspace: str,
        *,
        version: int | None = None,
        dernier_run: str | None = None,
    ) -> Project:
        existant = self._projets.get(nom)
        projet = Project(
            name=nom,
            workspace=str(Path(workspace).resolve()),
            version=version if version is not None else (existant.version if existant else None),
            dernier_run=dernier_run if dernier_run is not None else (existant.dernier_run if existant else None),
            maj=time.time(),
        )
        self._projets[nom] = projet
        self._sauver()
        return projet

    def lister(self) -> list[Project]:
        return sorted(self._projets.values(), key=lambda p: p.maj, reverse=True)

    def rechercher(self, nom: str) -> Project | None:
        return self._projets.get(nom)

    def retirer(self, nom: str) -> bool:
        if nom in self._projets:
            del self._projets[nom]
            self._sauver()
            return True
        return False

    def __len__(self) -> int:
        return len(self._projets)
