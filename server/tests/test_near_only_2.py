"""Work left out because it is out of reach changes nothing: loops crossed by a road, points over tunnels, gores,
regions, a viaduct's piers and ties (2026-12-23)."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import buildings  # noqa: E402
import fast  # noqa: E402
import grading  # noqa: E402
import islands  # noqa: E402
import markings  # noqa: E402
import roadmesh  # noqa: E402
import roads  # noqa: E402


class NearOnly2(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(7)

    def walk(self, k, step, at):
        return np.cumsum(self.rng.uniform(-step, step, (k, 2)), 0) + self.rng.uniform(-at, at, 2)

    def test_crossed_by_any_is_each_near_edge_asked(self):
        some = 0
        for _ in range(300):
            t = np.sort(self.rng.uniform(0, 2 * np.pi, 9))
            poly = np.c_[np.cos(t), np.sin(t)] * self.rng.uniform(5, 40) + self.rng.uniform(-60, 60, 2)
            edges = [(str(k), None, np.pad(self.walk(int(self.rng.integers(2, 7)), 25, 90), ((0, 0), (0, 1))), 0, 1, 1.0)
                     for k in range(8)]
            members = set(self.rng.integers(0, 8, 2).tolist())
            boxes = islands._edge_boxes(edges)
            want = any(islands._crosses(poly, edges[j][2]) for j in islands._near_edges(boxes, poly) if j not in members)
            some += want
            self.assertEqual(islands._crossed_by_any(boxes, edges, poly, members, []), want)
        self.assertTrue(20 < some < 280, some)

    def test_over_tunnels_is_each_tunnel_asked(self):
        some = 0
        for keep in (0.0, 8.0):
            for _ in range(40):
                e, n = self.rng.uniform(-200, 200, (2, 3000))
                e[5], n[9] = np.nan, np.inf
                zones = [(self.walk(int(self.rng.integers(1, 12)), 60, 500), float(self.rng.uniform(3, 15)))
                         for _k in range(9)]
                want = np.zeros(len(e), bool)
                for xy, hw in zones:
                    if len(xy) < 2:
                        continue
                    seg = np.hypot(*np.diff(xy, axis=0).T)
                    s = np.r_[0.0, np.cumsum(seg)]
                    for j in range(len(seg)):
                        a, ab = xy[j], xy[j + 1] - xy[j]
                        with np.errstate(invalid="ignore"):
                            t = ((e - a[0]) * ab[0] + (n - a[1]) * ab[1]) / seg[j] ** 2
                            d = np.abs((e - a[0]) * ab[1] - (n - a[1]) * ab[0]) / seg[j]
                            at = s[j] + t * seg[j]
                            want |= (t > 0) & (t < 1) & (at > keep) & (at < s[-1] - keep) & (d <= hw)
                one = np.zeros(len(e), bool)
                for xy, hw in zones:
                    fast._ef.over_tunnel(one, e, n, np.ascontiguousarray(xy), hw, keep)
                got = grading._over_lines(e, n, zones, keep)
                got = np.zeros(len(e), bool) if got is None else got
                np.testing.assert_array_equal(got, want)
                np.testing.assert_array_equal(one, want)
                some += int(want.sum())
        self.assertGreater(some, 1000)

    def test_a_gore_is_found_where_the_ramp_lies_on_the_motorway(self):
        main = roads.Spec(11.0, "paved", True, "motorway", True, 3.5, 1)
        ramp = roads.Spec(5.0, "paved", True, "motorway", True, 3.5, 1)._replace(link=True)
        x = np.arange(0.0, 401.0, 20.0)
        road = np.c_[x, np.zeros(len(x)), np.zeros(len(x))]
        off = np.c_[x[5:], -((x[5:] - 100.0) / 300.0) ** 1.2 * 40.0, np.zeros(len(x) - 5)]
        far = road + np.r_[5000.0, 5000.0, 0.0]
        rows = [("m", main, road, 0.0), ("r", ramp, off, 0.0)]
        got = markings.gores(rows)
        self.assertTrue(got)
        more = markings.gores([("f", main, far, 0.0)] + rows)
        self.assertEqual(len(got), len(more))
        for a, b in zip(got, more):
            np.testing.assert_array_equal(a[2], b[2])
        self.assertEqual(markings.gores([("f", main, far, 0.0), rows[1]]), [])

    def test_the_region_of_many_points(self):
        store = grading.PlanStore.__new__(grading.PlanStore)
        store.planner = lambda region: region
        for la, lo, spread in ((35.44, 139.63, 1e-3), (-33.9, 151.2, 0.4), (41.0, 29.0, 0.2)):
            lat, lon = la + self.rng.uniform(-spread, spread, 500), lo + self.rng.uniform(-spread, spread, 500)
            each = {}
            for i in range(500):
                each.setdefault(store.planners_of(lat[i:i + 1], lon[i:i + 1])[0][0], []).append(i)
            got = store.planners_of(lat, lon)
            self.assertEqual({r: (list(range(500)) if idx is None else idx.tolist()) for r, idx in got}, each)

    def test_places_looked_up_are_each_compared(self):
        places = self.rng.integers(0, 30, (60, 2)).astype(float)
        xy = self.rng.integers(0, 30, (200, 2)).astype(float) + self.rng.choice([0.0, 5e-7, 2e-6], (200, 2))
        want = [(i, k) for k in range(60) for i in range(200)
                if abs(xy[i, 0] - places[k, 0]) < 1e-6 and abs(xy[i, 1] - places[k, 1]) < 1e-6]
        self.assertEqual(sorted(roads._points_at(places)(xy)), sorted(want))
        ks = [k for _i, k in roads._points_at(places)(xy)]
        self.assertEqual(ks, sorted(ks), "in the places' order: a later one's word stands")

    def test_a_pier_reads_only_the_roads_near_its_deck(self):
        prof = roads.BridgeProfiles(None, None, None)
        some = 0
        for _ in range(12):
            x = np.linspace(0.0, 320.0, 17)
            deck = np.c_[x, 20.0 * np.sin(x / 90.0)]
            z = np.full(len(x), 14.0)
            ground = {(str(k), "g" if k % 3 else "r"): [self.walk(6, 40, 500)] for k in range(250)}
            hw = {k: float(self.rng.uniform(2, 9)) for k in list(ground)[::2]}
            rows = [(ln, hw.get(k)) for k, v in ground.items() for ln in v]
            width = float(self.rng.uniform(6, 34))
            near = prof._under_near(ground, hw, deck, width)
            some += len(near)
            self.assertLess(len(near), len(rows))
            level = lambda p: np.zeros(len(p))
            args = lambda r: (deck, z, width, level, [a for a, _h in r], None, None, [h for _a, h in r])
            self.assertEqual(roads.pier_sites(*args(near)), roads.pier_sites(*args(rows)))
        self.assertGreater(some, 100)

    def test_rail_segments_with_long_ones(self):
        rails = [self.walk(8, 30, 800) for _ in range(60)] + [np.array([[-900.0, y], [900.0, y + 40]]) for y in (0, 300)]
        table = buildings.RailSegments(rails)
        for _ in range(200):
            ring = self.walk(5, 12, 800)
            a, b = table.near(ring, 6.0)
            lo, hi = ring.min(0) - 6.0, ring.max(0) + 6.0
            want = {(*p, *q) for ln in rails for p, q in zip(ln[:-1], ln[1:])
                    if (np.maximum(p, q) >= lo).all() and (np.minimum(p, q) <= hi).all()}
            self.assertEqual({(*p, *q) for p, q in zip(a, b)}, want)

    def test_frontage_weights_read_at_once(self):
        for _ in range(20):
            val = (np.kron(self.rng.uniform(0, 1.6, (8, 8)), np.ones((12, 12))).clip(0, 1)).astype(np.float32)
            mask = np.array([-3.0, -3.0]), val
            tris = self.rng.uniform(-2, 18, (200, 1, 2)) + self.rng.uniform(-3, 3, (200, 3, 2))
            tris[3, 1] = tris[3, 0]
            tris[4] = tris[4, :1] + self.rng.uniform(0, 0.2, (3, 2))
            fan, kept = np.array([[0, 1, 2]]), 0
            for p, w in zip(tris, roadmesh._frontage_edges(tris, mask)):
                want = roadmesh._frontage_mesh(p, fan, mask)
                kept += w is None
                self.assertEqual(w is None, want[0] is p)
                if w is not None:
                    got = roadmesh._frontage_mesh(p, fan, mask, w)
                    np.testing.assert_array_equal(got[0], want[0])
                    np.testing.assert_array_equal(got[1], want[1])
            self.assertTrue(0 < kept < 200)


if __name__ == "__main__":
    unittest.main()
