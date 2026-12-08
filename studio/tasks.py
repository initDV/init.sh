"""Ordonnancement et exécution des tâches (Jalon 4).

Le Boss découpe via le contrat, ordonnance les tâches par dépendances
(tri topologique) et les exécute avec une concurrence bornée, en suivant leur
état. Une tâche dont une dépendance échoue devient ``BLOCKED`` ; un échec ne
cascade que sur les dépendantes.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable, Iterable

from studio.contract import Architecture, TaskSpec


class TaskState(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    BLOCKED = "blocked"


@dataclass
class TaskStatus:
    id: str
    state: TaskState = TaskState.PENDING
    error: str | None = None
    result: Any = None
    started_at: float | None = None
    ended_at: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "state": self.state.value,
            "error": self.error,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
        }


@dataclass
class ExecutionReport:
    statuses: dict[str, TaskStatus] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return all(s.state == TaskState.DONE for s in self.statuses.values())

    def by_state(self, state: TaskState) -> list[str]:
        return [tid for tid, s in self.statuses.items() if s.state == state]

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "tasks": {tid: s.as_dict() for tid, s in self.statuses.items()},
        }


Worker = Callable[[TaskSpec], Awaitable[Any]]
Log = Callable[[str], None]


def topological_order(tasks: list[TaskSpec]) -> list[str]:
    """Retourne les identifiants dans un ordre respectant les dépendances.

    Lève ``ValueError`` en cas de cycle (le contrat est normalement validé).
    """
    deps = {t.id: list(t.depends_on) for t in tasks}
    ids = set(deps)
    for t in tasks:
        for d in t.depends_on:
            if d not in ids:
                raise ValueError(f"tâche {t.id!r} : dépendance inconnue {d!r}")

    ordre: list[str] = []
    visite: set[str] = set()
    en_cours: set[str] = set()

    def visiter(noeud: str) -> None:
        if noeud in en_cours:
            raise ValueError(f"cycle de dépendances autour de {noeud!r}")
        if noeud in visite:
            return
        en_cours.add(noeud)
        for d in deps[noeud]:
            visiter(d)
        en_cours.discard(noeud)
        visite.add(noeud)
        ordre.append(noeud)

    for tid in deps:
        visiter(tid)
    return ordre


class TaskQueue:
    """File de tâches ordonnancée par dépendances, exécutée concurremment."""

    def __init__(
        self,
        tasks: list[TaskSpec],
        *,
        concurrency: int = 2,
        log: Log | None = None,
        on_state: Callable[[str, TaskState], None] | None = None,
        pre_done: Iterable[str] = (),
    ) -> None:
        if concurrency < 1:
            raise ValueError("concurrence >= 1 requise")
        self.tasks = {t.id: t for t in tasks}
        self.order = topological_order(tasks)
        self.concurrency = concurrency
        self.log = log or (lambda _: None)
        self.on_state = on_state
        self._pre_done = set(pre_done)
        maintenant = time.time()
        self.report = ExecutionReport(
            statuses={
                tid: TaskStatus(
                    id=tid,
                    state=TaskState.DONE if tid in self._pre_done else TaskState.PENDING,
                    started_at=maintenant if tid in self._pre_done else None,
                    ended_at=maintenant if tid in self._pre_done else None,
                )
                for tid in self.tasks
            }
        )

    def _set_state(self, tid: str, state: TaskState, *, error: str | None = None) -> None:
        status = self.report.statuses[tid]
        status.state = state
        if error is not None:
            status.error = error
        if state == TaskState.RUNNING:
            status.started_at = time.time()
        if state in (TaskState.DONE, TaskState.FAILED, TaskState.BLOCKED):
            status.ended_at = time.time()
        self.log(f"[tâche {tid}] {state.value}" + (f" — {error}" if error else ""))
        if self.on_state is not None:
            self.on_state(tid, state)

    async def _execute(self, tid: str, worker: Worker) -> None:
        task = self.tasks[tid]
        self._set_state(tid, TaskState.RUNNING)
        try:
            result = await worker(task)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._set_state(tid, TaskState.FAILED, error=f"{type(exc).__name__}: {exc}")
            return
        self.report.statuses[tid].result = result
        self._set_state(tid, TaskState.DONE)

    async def run(self, worker: Worker) -> ExecutionReport:
        """Exécute toutes les tâches. Retourne le rapport (``ok`` = tout DONE)."""
        pending: set[str] = set(self.tasks) - self._pre_done
        running: dict[asyncio.Task, str] = {}
        try:
            return await self._boucle(pending, running, worker)
        except asyncio.CancelledError:
            for task in running:
                task.cancel()
            if running:
                await asyncio.gather(*running.keys(), return_exceptions=True)
            raise

    async def _boucle(
        self, pending: set[str], running: dict[asyncio.Task, str], worker: Worker
    ) -> ExecutionReport:

        async def lancer(tid: str) -> None:
            task = asyncio.create_task(self._execute(tid, worker))
            running[task] = tid

        while pending or running:
            # Marquer les tâches bloquées par un échec de dépendance.
            for tid in list(pending):
                t = self.tasks[tid]
                if any(
                    self.report.statuses[d].state == TaskState.FAILED
                    for d in t.depends_on
                ):
                    pending.discard(tid)
                    self._set_state(tid, TaskState.BLOCKED, error="dépendance en échec")

            # Lancer les tâches prêtes (dépendances DONE), dans l'ordre topo.
            for tid in self.order:
                if tid not in pending or len(running) >= self.concurrency:
                    continue
                if all(
                    self.report.statuses[d].state == TaskState.DONE
                    for d in self.tasks[tid].depends_on
                ):
                    pending.discard(tid)
                    await lancer(tid)

            if not running:
                if pending:
                    # Aucune tâche prête et aucun échec déclaré : cycle résiduel.
                    for tid in list(pending):
                        self._set_state(
                            tid, TaskState.BLOCKED, error="dépendances insolubles"
                        )
                    pending.clear()
                break

            done, _ = await asyncio.wait(
                running.keys(), return_when=asyncio.FIRST_COMPLETED
            )
            for task in done:
                running.pop(task)
                # Propager une annulation ou une erreur de boucle inattendue.
                if task.cancelled():
                    raise asyncio.CancelledError
                exc = task.exception()
                if exc is not None and not isinstance(exc, asyncio.CancelledError):
                    raise exc

        return self.report
