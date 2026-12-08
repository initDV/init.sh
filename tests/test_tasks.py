"""Tests du Jalon 4 : ordonnancement, concurrence, états, blocage en cascade."""

from __future__ import annotations

import asyncio

import pytest

from studio.contract import TaskSpec
from studio.tasks import TaskQueue, TaskState, topological_order


def _tache(tid: str, deps: list[str] | None = None) -> TaskSpec:
    return TaskSpec(
        id=tid,
        title=tid,
        agent="a",
        files=["web/index.html"],
        depends_on=deps or [],
    )


def test_ordre_topologique_simple():
    tasks = [_tache("a"), _tache("b", ["a"]), _tache("c", ["b"])]
    assert topological_order(tasks) == ["a", "b", "c"]


def test_ordre_topologique_partiel():
    tasks = [_tache("a"), _tache("b", ["a"]), _tache("c")]
    ordre = topological_order(tasks)
    assert ordre.index("a") < ordre.index("b")
    assert set(ordre) == {"a", "b", "c"}


def test_ordre_topologique_cycle():
    tasks = [_tache("a", ["b"]), _tache("b", ["a"])]
    with pytest.raises(ValueError):
        topological_order(tasks)


@pytest.mark.asyncio
async def test_file_execute_dans_l_ordre():
    tasks = [_tache("a"), _tache("b", ["a"]), _tache("c", ["a"]), _tache("d", ["b", "c"])]
    parcours: list[str] = []

    async def worker(t: TaskSpec):
        parcours.append(t.id)
        await asyncio.sleep(0.01)
        return t.id

    queue = TaskQueue(tasks, concurrency=2)
    report = await queue.run(worker)
    assert report.ok
    assert parcours[0] == "a"
    assert parcours[-1] == "d"
    assert parcours.index("a") < parcours.index("b")
    assert parcours.index("a") < parcours.index("c")


@pytest.mark.asyncio
async def test_echec_bloque_les_dependantes():
    tasks = [_tache("a"), _tache("b", ["a"]), _tache("c")]

    async def worker(t: TaskSpec):
        if t.id == "a":
            raise RuntimeError("boom")
        return t.id

    queue = TaskQueue(tasks, concurrency=2)
    report = await queue.run(worker)
    assert not report.ok
    assert report.statuses["a"].state == TaskState.FAILED
    assert "boom" in (report.statuses["a"].error or "")
    assert report.statuses["b"].state == TaskState.BLOCKED
    assert report.statuses["c"].state == TaskState.DONE


@pytest.mark.asyncio
async def test_etats_suivis_par_callback():
    vu: list[tuple[str, TaskState]] = []
    queue = TaskQueue([_tache("a")], concurrency=1, on_state=lambda tid, s: vu.append((tid, s)))

    async def worker(t: TaskSpec):
        return None

    await queue.run(worker)
    etats = [s for tid, s in vu if tid == "a"]
    assert etats[0] == TaskState.RUNNING
    assert etats[-1] == TaskState.DONE


@pytest.mark.asyncio
async def test_pre_done_saute_les_taches():
    tasks = [_tache("a"), _tache("b", ["a"])]
    parcours: list[str] = []

    async def worker(t: TaskSpec):
        parcours.append(t.id)
        return t.id

    queue = TaskQueue(tasks, concurrency=1, pre_done={"a"})
    report = await queue.run(worker)
    assert report.ok
    assert report.statuses["a"].state == TaskState.DONE
    assert parcours == ["b"]


@pytest.mark.asyncio
async def test_annulation_propagee():
    queue = TaskQueue([_tache("a")], concurrency=1)

    async def worker(t: TaskSpec):
        await asyncio.sleep(10)

    t = asyncio.create_task(queue.run(worker))
    await asyncio.sleep(0.05)
    t.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t
