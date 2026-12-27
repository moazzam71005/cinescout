"""The job store on its own: what is kept, for how long, and what is deleted. No analysis runs here."""
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from cinescout_api.jobs import JobStore, QueueFull

FILES = [("a.dcm", b"x")]


def quick(files, progress):
    return SimpleNamespace(issues=[])


def finish(store, job, timeout=10):
    end = time.time() + timeout
    while job.stage not in ("done", "failed"):
        assert time.time() < end, "job did not finish"
        time.sleep(0.01)
    return job


def test_a_result_is_kept_for_its_full_time_after_a_long_wait():
    """A series that waited and ran for longer than the limit used to be gone before it could be read."""
    store = JobStore(quick, ttl_s=60)
    job = finish(store, store.submit(FILES))
    job.created -= 1000
    assert store.get(job.id) is job
    job.finished -= 61
    assert store.get(job.id) is None


def test_only_the_newest_results_are_kept():
    store = JobStore(quick, max_results=2)
    ids = [finish(store, store.submit(FILES)).id for _ in range(4)]
    assert [store.get(i) is not None for i in ids] == [False, False, True, True]


def test_an_expired_waiting_upload_is_deleted_and_never_analysed():
    gate, seen = threading.Event(), []

    def runner(files, progress):
        seen.append(files[0][0])
        gate.wait(10)
        return quick(files, progress)
    store = JobStore(runner, max_waiting=2, ttl_s=60)
    first = store.submit([("first", b"x")])
    while first.stage == "queued":
        time.sleep(0.01)
    waiting, last = store.submit([("old", b"x")]), store.submit([("new", b"x")])
    assert [store.position(j.id) for j in (first, waiting, last)] == [0, 1, 2] and store.busy() == 3
    with pytest.raises(QueueFull):
        store.submit(FILES)
    folder = waiting.tmp.name
    waiting.created -= 61
    assert store.get(waiting.id) is None and store.position(last.id) == 1
    gate.set()
    finish(store, last)
    assert seen == ["first", "new"]
    assert not Path(folder).exists()
