"""Work the server's processes share or do once (the 2026-12-22 load test): far ground squares, route-sign ways, the
footpaths' road clip, and the wait between a block photo's renders for gas station pads."""
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import earthd  # noqa: E402
import genground as gg  # noqa: E402
import geodesy  # noqa: E402
import routerepeaters as rr  # noqa: E402
import walkways  # noqa: E402
from test_genground_far import _Im  # noqa: E402


class _Md:
    def __init__(self, d):
        self.cache_dir = d

    def versions(self, **_k):
        return {}


class SharedWork(unittest.TestCase):
    def test_far_square_made_once_for_all_processes(self):
        frame, made, real, im = geodesy.EnuFrame(40.877, -77.566), [], gg.render, _Im()

        def render(*a, **k):
            made.append(a[2:5])
            return real(*a[:6], None, *a[7:], **k)

        def far(d, shared):
            gg._far_sq.clear()          # (another process: nothing in memory)
            with mock.patch.object(gg, "FAR_SHARED", shared):
                return gg.render_far(im, frame, 768.0, 768.0, 512.0, 256, _Md(d), None, None)
        self.addCleanup(gg._far_sq.clear)
        self.addCleanup(gg._far_runs.clear)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(gg, "ON", True), \
                mock.patch.object(gg, "render", render):
            own = far(d, False)
            first = far(d, True)
            n = len(made)
            again = far(d, True)
            self.assertEqual(len(made), n, "read back, not made again")
            for got in (first, again):
                np.testing.assert_array_equal(got[0], own[0])
                self.assertEqual(got[1], own[1])
            run = gg._far_runs[d]
            for name in os.listdir(run):        # (a broken file: made again)
                with open(os.path.join(run, name), "wb") as f:
                    f.write(b"{}\nx")
            np.testing.assert_array_equal(far(d, True)[0], own[0])
            self.assertGreater(len(made), n)

    def test_route_ways_kept_by_release(self):
        ways = [(5, np.array([[-80.1, 25.8], [-80.123456789012, 25.9]]), {"highway": "primary", "ref": "US 1"})]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(rr, "read_routes", return_value=ways) as read:
            def source():
                s = rr.Source.__new__(rr.Source)
                s.tags, s.ways, s.ways_dir = None, rr.OrderedDict(), rr.Path(d) / "route-ways"
                return s
            area = (0.1, 0.2, 0.3, 0.4)
            source()._ways("v1", None, area, 1, 2)
            got = source()._ways("v1", None, area, 1, 2)
            self.assertEqual(read.call_count, 1)
            self.assertEqual(got[0][0], 5)
            np.testing.assert_array_equal(got[0][1], ways[0][1])
            self.assertEqual(rr.candidates(got), rr.candidates(ways))
            source()._ways("v2", None, area, 1, 2)
            self.assertEqual(read.call_count, 2, "another release of the tags: read again")

    def test_road_clip_is_any_road_within_its_reach(self):
        rng = np.random.default_rng(3)
        drives = [(np.cumsum(rng.normal(0, 25, (12, 2)), 0) + rng.uniform(-300, 300, 2), float(rng.uniform(3, 7)), "")
                  for _ in range(60)]
        pts = rng.uniform(-350, 350, (1500, 2))
        want = np.zeros(len(pts), bool)
        for d in drives:
            want |= walkways._dist_to_lines(pts, [d])[0] < d[1] + walkways.ROAD_CLIP_EXTRA_M
        np.testing.assert_array_equal(walkways._clip_roads(pts, drives), want)
        self.assertTrue(want.any() and not want.all())

    def test_pads_wait_after_a_fresh_photo(self):
        def server(made):
            info = {} if made is None else {"baseMadeAt": made}
            now[0] = 100.0
            return types.SimpleNamespace(
                layout=types.SimpleNamespace(block=512), hm={(1, 0.0, 0.0): info}, hm_stage={}, anchors={1: object()},
                pads_rebuild=set(), near_visual="detail", base_stale=set()), info
        now, key, quiet = [100.0], (1, 0.0, 0.0), earthd.PADS_QUIET_S
        with mock.patch.object(earthd, "_base_clock", lambda: now[0]):
            for made, at in ((None, 100.0 + quiet), (50.0, 100.0 + quiet), (98.0, 98.0 + earthd.BASE_AGAIN_S)):
                s, info = server(made)
                earthd.Server.pads_stale(s)
                self.assertIn(key, s.base_stale, "always marked")
                self.assertEqual(info.get("baseRetryAt"), at)
            s, info = server(None)      # (pads coming one after another: once they stop, PADS_LATE_S at most)
            for t in range(100, 140, 3):
                now[0] = float(t)
                earthd.Server.pads_stale(s)
                self.assertEqual(info["baseRetryAt"], min(t + quiet, 100.0 + earthd.PADS_LATE_S))
            s, info = server(None)      # (stale for another reason, a stand-in's full photo: not held back)
            s.base_stale.add(key)
            earthd.Server.pads_stale(s)
            self.assertNotIn("baseRetryAt", info)
            s, info = server(None)      # (a wait of base_refresh's own stays)
            info["baseRetryAt"] = 500.0
            earthd.Server.pads_stale(s)
            self.assertEqual(info["baseRetryAt"], 500.0)

    def test_fewer_processes_under_a_low_limit(self):
        import budget
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("BNGE_TIGHT_PROCS", None)
            for mb, want in ((0, False), (8192, True), (10240, True), (12288, False)):
                with mock.patch.object(budget, "LIMIT_MB", mb):
                    self.assertEqual(budget.tight(), want, mb)

    def test_walk_patch_has_its_own_material(self):
        import json
        import sidewalks
        self.assertIn("bne_walk_patch", sidewalks.TOWN_MATERIALS)
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "mod", "beamng_earth", "levels",
                         "beamng_earth", "art", "shapes", "beamngEarth", "eu_surfaces", "main.materials.json")
        with open(p, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["bne_walk_patch"]["mapTo"], "bne_walk_patch")

    def test_flat_ground(self):
        import heightmap
        _y, x = np.mgrid[0:1024, 0:1024].astype(np.float64)
        flat = 2.0 + 0.5 * np.sin(x / 90)
        self.assertTrue(heightmap.flat_ground(flat, 1.0))
        self.assertTrue(heightmap.flat_ground(x * 0.1, 1.0))                    # (a long 10 % slope shades nothing)
        bank = flat + np.clip((40 - np.abs(x - 500)) / 2, 0, 8)                 # (an 8 m embankment, 1 in 2 sides)
        self.assertFalse(heightmap.flat_ground(bank, 1.0))
        self.assertFalse(heightmap.flat_ground(60 * np.sin(x / 60), 1.0))


if __name__ == "__main__":
    unittest.main()
