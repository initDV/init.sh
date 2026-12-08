"""Workspace du projet cible avec **périmètre durci** (Jalon 5).

Un agent ne peut écrire que dans les chemins de sa zone. Toute tentative
hors zone lève ``OutOfScopeError`` : la tâche est rejetée, aucun fichier n'est
écrit. C'est une garantie mécanique, pas une consigne de prompt.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Sequence

from studio.contract import path_matches


class OutOfScopeError(PermissionError):
    """Chemin hors du périmètre autorisé de l'agent."""

    def __init__(self, path: str, allowed: Sequence[str]) -> None:
        super().__init__(
            f"chemin hors périmètre : {path!r} (autorisés : {', '.join(allowed) or 'aucun'})"
        )
        self.path = path
        self.allowed = list(allowed)


class Workspace:
    """Racine du projet + contrôle d'accès par motifs de chemins."""

    def __init__(
        self,
        root: str | Path,
        allowed_patterns: Sequence[str] = (),
        *,
        allow_all: bool = False,
        create: bool = True,
    ) -> None:
        self.root = Path(root)
        if create:
            self.root.mkdir(parents=True, exist_ok=True)
        self._root_resolved = self.root.resolve()
        self.allowed = list(allowed_patterns)
        # Sans motif et sans autorisation explicite, rien n'est autorisé.
        self.allow_all = allow_all

    # -- contrôle ---------------------------------------------------------- #

    def normalize(self, path: str) -> str:
        """Normalise un chemin relatif (lève ValueError si dangereux)."""
        from studio.contract import normalize_rel_path

        return normalize_rel_path(path)

    def check(self, path: str) -> str:
        """Vérifie qu'un chemin est dans la zone autorisée.

        Retourne le chemin normalisé. Lève ``OutOfScopeError`` sinon.
        """
        rel = self.normalize(path)
        if not self.allow_all and not any(
            path_matches(pat, rel) for pat in self.allowed
        ):
            raise OutOfScopeError(rel, self.allowed)
        return rel

    def resolve(self, path: str) -> Path:
        """Résout un chemin autorisé sous la racine, sans fuite possible."""
        rel = self.check(path)
        candidate = (self.root / rel).resolve()
        try:
            candidate.relative_to(self._root_resolved)
        except ValueError as exc:
            raise OutOfScopeError(rel, self.allowed) from exc
        return candidate

    # -- écriture / lecture ------------------------------------------------ #

    def write_text(self, path: str, content: str) -> Path:
        """Écrit un fichier après contrôle du périmètre."""
        destination = self.resolve(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")
        return destination

    def read_text(self, path: str) -> str:
        return self.resolve(path).read_text(encoding="utf-8")

    def exists(self, path: str) -> bool:
        try:
            return self.resolve(path).exists()
        except OutOfScopeError:
            return False

    def list_files(self, pattern: str = "**/*") -> list[str]:
        if not self.root.exists():
            return []
        return sorted(
            p.relative_to(self.root).as_posix()
            for p in self.root.glob(pattern)
            if p.is_file() and not self._ignore(p.relative_to(self.root))
        )

    @staticmethod
    def _ignore(rel: Path) -> bool:
        # Le dossier de session et les métadonnées ne sont pas des fichiers du projet.
        return rel.parts[0] in (".studio", ".git")

    def tree(self) -> str:
        fichiers = self.list_files()
        if not fichiers:
            return "(vide)"
        return "\n".join(f"  {f}" for f in fichiers)
