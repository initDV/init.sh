"""Contrat ``ARCHITECTURE.json`` — modèle formel et validation mécanique (Jalon 2).

Principes :
- **Schéma Pydantic strict** : aucun champ supplémentaire toléré, types stricts.
- **Numéro de version** obligatoire (``version >= 1``), incrémenté à chaque mise à jour.
- **Validation purement mécanique** : aucune interprétation, aucune LLM dans la
  boucle. ``validate_architecture`` retourne la liste exhaustive des problèmes.
- **Périmètre étanche** : un fichier n'appartient qu'à un seul agent, et une
  tâche ne peut toucher que des fichiers de son agent.
"""

from __future__ import annotations

import fnmatch
import json
from pathlib import Path
from typing import Any, Iterable

from pydantic import BaseModel, ConfigDict, Field

CONTRACT_FILENAME = "ARCHITECTURE.json"


class ContractError(Exception):
    """Le contrat est invalide ou illisible."""

    def __init__(self, problems: Iterable[str]) -> None:
        self.problems = list(problems)
        super().__init__(
            "contrat invalide :\n" + "\n".join(f"  - {p}" for p in self.problems)
        )


# --------------------------------------------------------------------------- #
# Schéma Pydantic strict
# --------------------------------------------------------------------------- #


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AgentSpec(StrictModel):
    """Un agent spécialisé et son périmètre de fichiers."""

    name: str = Field(min_length=1)
    role: str = Field(min_length=1)
    allowed_paths: list[str] = Field(default_factory=list)
    instructions: str = ""


class FileSpec(StrictModel):
    """Un fichier du projet et l'agent qui en est propriétaire."""

    path: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    description: str = ""


class TaskSpec(StrictModel):
    """Une tâche unitaire affectée à un agent."""

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    agent: str = Field(min_length=1)
    description: str = ""
    files: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)
    acceptance: list[str] = Field(default_factory=list)


class Architecture(StrictModel):
    """Le contrat complet : ce qu'il faut construire et comment."""

    version: int = Field(ge=1)
    name: str = Field(min_length=1)
    description: str = ""
    stack: list[str] = Field(default_factory=list)
    root: str = "."
    conventions: dict[str, str] = Field(default_factory=dict)
    agents: list[AgentSpec] = Field(default_factory=list)
    files: list[FileSpec] = Field(default_factory=list)
    tasks: list[TaskSpec] = Field(default_factory=list)
    acceptance: list[str] = Field(default_factory=list)

    def bump_version(self) -> "Architecture":
        """Retourne une copie du contrat avec ``version + 1``."""
        data = self.model_dump()
        data["version"] = self.version + 1
        return Architecture.model_validate(data)


# --------------------------------------------------------------------------- #
# Utilitaires de chemins
# --------------------------------------------------------------------------- #


def normalize_rel_path(path: str) -> str:
    """Normalise un chemin relatif POSIX. Lève ``ValueError`` si dangereux."""
    p = path.replace("\\", "/").strip()
    if not p:
        raise ValueError("chemin vide")
    if p.startswith("/") or (len(p) > 1 and p[1] == ":"):
        raise ValueError(f"chemin absolu interdit : {path!r}")
    while p.startswith("./"):
        p = p[2:]
    parts: list[str] = []
    for part in p.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise ValueError(f"chemin remontant interdit : {path!r}")
        parts.append(part)
    if not parts:
        raise ValueError(f"chemin vide : {path!r}")
    return "/".join(parts)


def path_matches(pattern: str, path: str) -> bool:
    """Correspondance d'un chemin à un motif de périmètre (style glob simple).

    - ``web/**`` ou ``web/*`` : tout sous l'arborescence ``web/`` ;
    - ``*.css`` : n'importe quel fichier à ce suffixe ;
    - ``index.html`` : correspondance exacte.
    """
    pattern = pattern.replace("\\", "/").strip()
    path = normalize_rel_path(path)
    if pattern.endswith("/**") or pattern.endswith("/*"):
        base = pattern.rstrip("/*")
        return path == base or path.startswith(base + "/")
    return fnmatch.fnmatchcase(path, pattern)


# --------------------------------------------------------------------------- #
# Validation croisée (mécanique, exhaustive)
# --------------------------------------------------------------------------- #


def validate_architecture(arch: Architecture) -> list[str]:
    """Retourne la liste exhaustive des problèmes du contrat (vide si valide)."""
    problems: list[str] = []

    agent_names = [a.name for a in arch.agents]
    if not agent_names:
        problems.append("aucun agent défini")
    dup_agents = sorted({n for n in agent_names if agent_names.count(n) > 1})
    if dup_agents:
        problems.append(f"agents en double : {', '.join(dup_agents)}")

    task_ids = [t.id for t in arch.tasks]
    if not task_ids:
        problems.append("aucune tâche définie")
    dup_tasks = sorted({i for i in task_ids if task_ids.count(i) > 1})
    if dup_tasks:
        problems.append(f"identifiants de tâche en double : {', '.join(dup_tasks)}")

    file_paths = [f.path for f in arch.files]
    dup_files = sorted({p for p in file_paths if file_paths.count(p) > 1})
    if dup_files:
        problems.append(f"fichiers en double : {', '.join(dup_files)}")

    # Normalisation des chemins de fichiers
    for f in arch.files:
        try:
            normalize_rel_path(f.path)
        except ValueError as exc:
            problems.append(str(exc))
        if f.owner not in agent_names:
            problems.append(f"fichier {f.path!r} : propriétaire inconnu {f.owner!r}")

    allowed_by_agent = {a.name: a.allowed_paths for a in arch.agents}

    # Tâches
    for t in arch.tasks:
        if t.agent not in agent_names:
            problems.append(f"tâche {t.id!r} : agent inconnu {t.agent!r}")
            continue
        allowed = allowed_by_agent[t.agent]
        for path in t.files:
            if not allowed:
                problems.append(
                    f"tâche {t.id!r} : l'agent {t.agent!r} n'a aucun chemin autorisé"
                )
                break
            if not any(path_matches(pat, path) for pat in allowed):
                problems.append(
                    f"tâche {t.id!r} : {path!r} hors du périmètre de {t.agent!r} "
                    f"({', '.join(allowed)})"
                )
        # Cohérence avec la propriété déclarée des fichiers
        for path in t.files:
            owners = {f.owner for f in arch.files if f.path == path}
            if owners and t.agent not in owners:
                problems.append(
                    f"tâche {t.id!r} : {path!r} appartient à {sorted(owners)}, "
                    f"pas à {t.agent!r}"
                )

    # Dépendances
    for t in arch.tasks:
        for dep in t.depends_on:
            if dep not in task_ids:
                problems.append(f"tâche {t.id!r} : dépendance inconnue {dep!r}")
            elif dep == t.id:
                problems.append(f"tâche {t.id!r} : dépendance cyclique sur elle-même")

    # Cycles entre dépendances
    problems.extend(_dependency_cycles(arch))

    # Tous les chemins de fichiers d'une tâche doivent exister dans ``files``
    known = set(file_paths)
    for t in arch.tasks:
        for path in t.files:
            if known and path not in known:
                problems.append(
                    f"tâche {t.id!r} : fichier {path!r} absent de la liste files"
                )

    return problems


def _dependency_cycles(arch: Architecture) -> list[str]:
    deps = {t.id: [d for d in t.depends_on if d != t.id] for t in arch.tasks}
    problems: list[str] = []
    visited: set[str] = set()
    stack: list[str] = []

    def visit(node: str) -> None:
        if node in stack:
            cycle = " -> ".join(stack[stack.index(node):] + [node])
            problems.append(f"cycle de dépendances : {cycle}")
            return
        if node in visited:
            return
        visited.add(node)
        stack.append(node)
        for nxt in deps.get(node, []):
            if nxt in deps:
                visit(nxt)
        stack.pop()

    for tid in deps:
        visit(tid)
    return problems


# --------------------------------------------------------------------------- #
# Chargement / écriture
# --------------------------------------------------------------------------- #


def load_contract(path: str | Path) -> Architecture:
    """Charge et valide un contrat. Lève ``ContractError`` si invalide."""
    path = Path(path)
    if not path.exists():
        raise ContractError([f"fichier absent : {path}"])
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ContractError([f"JSON illisible : {exc}"]) from exc
    if not isinstance(data, dict):
        raise ContractError(["le contrat doit être un objet JSON"])
    try:
        arch = Architecture.model_validate(data)
    except Exception as exc:
        raise ContractError([f"schéma invalide : {exc}"]) from exc
    problems = validate_architecture(arch)
    if problems:
        raise ContractError(problems)
    return arch


def dump_contract(arch: Architecture, path: str | Path) -> None:
    """Écrit le contrat en JSON (sans validation, l'Architecte produit un contrat valide)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        arch.model_dump_json(indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
