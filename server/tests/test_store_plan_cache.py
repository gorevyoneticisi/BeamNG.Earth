"""A process's PlanStore has the run's plan cache from the start (blockworker._State.store, earthd.Server.store).

The 3D solve's blocks are claimed through the plan cache (grade3d.region.block: plancache.block_claim), but the store
got its cache only once a grader was made (_State.anchor, _geo_grader). A process that read the roads layer before it
had an anchor (MapData.plan_store_fn: the map ahead pool of PR #1516) solved every block outside the claim, beside the
road process solving the same block under it: each block twice, ~40 s each (a player's first drive, 2026-12-20).
"""
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import blockworker  # noqa: E402
import geodesy  # noqa: E402
import grading  # noqa: E402
import plancache  # noqa: E402
from grade3d import region  # noqa: E402


class _MD:
    def versions(self):
        return {"roads": "t"}


def _state(cache_dir):
    st = object.__new__(blockworker._State)
    st.md = _MD()
    st.widths = object()
    st.surface = types.SimpleNamespace(urban=lambda la, lo: False)
    st.sea = types.SimpleNamespace(depth=lambda la, lo: 0.0, water=None)
    st.cache_dir = cache_dir
    return st


class StoreCacheTest(unittest.TestCase):
    def test_the_store_has_the_graders_cache_from_the_start(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {plancache.RUN_ENV: "run_1"}):
            st = _state(d)
            store = st.store()
            self.assertIsNotNone(store.shared, "a store made before any anchor has the run's plan cache")
            # (what _State.anchor gives the grader it makes: the same folder, so the same block files and locks)
            g = grading.Grader(geodesy.EnuFrame(45.0, 5.0), st.md, blockworker.plan_elev, st.widths, store=store)
            g.wet = st.sea.depth
            self.assertEqual(blockworker._plan_cache(d, g, st.widths).dir, store.shared.dir)

    def test_no_run_no_cache(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(plancache.RUN_ENV, None)
            self.assertIsNone(_state(d).store().shared, "outside a server run there is no plan cache, as before")


class _Planner:
    def __init__(self, shared):
        self.lock = threading.RLock()
        self.shared = shared
        self.region = (7, 8)


class OneSolveTest(unittest.TestCase):
    def test_two_planners_on_one_cache_solve_a_block_once(self):
        """Two planners (two processes' stores: each its own PlanCache object on the run's folder) asking for one
        block at once: one solves it, the other waits for it and reads it."""
        calls = []

        def slow(planner, bx, by):
            calls.append(threading.get_ident())
            time.sleep(1.0)
            return region.Block(((0.0, 0.0), (1500.0, 1500.0)), {}, 1.0, {"members": 0})

        with tempfile.TemporaryDirectory() as d, mock.patch.object(region, "solve_block", slow):
            a, b = _Planner(plancache.PlanCache(d, "t")), _Planner(plancache.PlanCache(d, "t"))
            got = {}
            ts = [threading.Thread(target=lambda p=p, n=n: got.__setitem__(n, region.block(p, 1, 2)))
                  for n, p in (("a", a), ("b", b))]
            for t in ts:
                t.start()
            for t in ts:
                t.join(60)
            self.assertEqual(len(calls), 1, "the block was solved once")
            self.assertEqual(sorted(got), ["a", "b"])
            self.assertTrue(np.allclose(np.asarray(got["a"].core, float), np.asarray(got["b"].core, float)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
