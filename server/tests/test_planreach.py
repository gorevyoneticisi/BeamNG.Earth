"""A bridge chain's graded ground in parts (grading._Planner._part_set, planreach.py) is the whole plans', bit for bit,
and a partial set is never a whole plan, nor complete when something it read was short."""
import os
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import grading
import mapcells
import planreach
import revisit


def bits(z):
    return np.asarray(z, np.float64).tobytes()


def network(rng, size=300.0):
    """(roads [(fid, Plan)], tunnels [(fid, Plan)], tunnel lines as planreach.mapped_tunnels gives them): random roads that
    join, end on and go on into one another, and tunnel plans on part of random lines, some ends on the roads'."""
    ranks = [grading.GRADE_RANK_BUILT + r for r in (2, 4, 6, 8, 10)]
    joints = [rng.uniform(0.0, size, 2) for _ in range(5)]
    roads, lines = [], []

    def line(start, heading, length):
        n = max(2, int(length / rng.uniform(4.0, 25.0)))
        turn = np.cumsum(rng.normal(0.0, 0.05, n))
        step = np.stack([np.cos(heading + turn), np.sin(heading + turn)], axis=1) * (length / n)
        return np.concatenate([[start], start + np.cumsum(step, axis=0)])

    def plan(xy, rank):
        z = 10.0 + 0.3 * np.sin(xy[:, 0] / 40.0) + rng.choice([0.0, 0.0, 0.02, 0.4]) * rng.random(len(xy))
        p = grading.Plan(xy, z, rng.uniform(2.5, 9.0), (rng.random() < 0.08, rng.random() < 0.08))
        p.road_half = max(1.5, p.half - rng.uniform(0.0, 2.0))
        p.rank, p.rid = rank, int(rng.integers(0, 12)) if rng.random() < 0.5 else -1
        return p
    for i in range(int(rng.integers(8, 22))):
        how = rng.random()
        rank = ranks[rng.integers(len(ranks))]
        if how < 0.35 or not roads:
            start, heading = joints[rng.integers(len(joints))], rng.uniform(0.0, 6.283)
        elif how < 0.7:             # (from another road's line: a side road)
            q = roads[rng.integers(len(roads))][1].xy
            start, heading = q[rng.integers(len(q))] + rng.normal(0.0, 0.2, 2), rng.uniform(0.0, 6.283)
        else:                       # (on from another's end, straight: one road in pieces)
            o = roads[rng.integers(len(roads))][1]
            d = o.xy[-1] - o.xy[-2]
            start, heading, rank = o.xy[-1], np.arctan2(d[1], d[0]), o.rank
        roads.append((f"r{i:02d}", plan(line(start, heading, rng.uniform(6.0, 160.0)), rank)))
    tunnels = []
    for i in range(int(rng.integers(1, 3))):
        o = roads[rng.integers(len(roads))][1]
        d = o.xy[-1] - o.xy[-2]
        rank = o.rank if rng.random() < 0.6 else ranks[rng.integers(len(ranks))]
        if rng.random() < 0.7:      # (its portal at a road's end)
            xy = line(o.xy[-1], np.arctan2(d[1], d[0]) + rng.normal(0.0, 0.1), rng.uniform(15.0, 90.0))
        else:
            xy = line(rng.uniform(0.0, size, 2), rng.uniform(0.0, 6.283), rng.uniform(15.0, 90.0))
        half = float(rng.uniform(3.0, 9.0))
        lines.append((xy, half, rank))
        cuts = sorted({0, len(xy) - 1, int(rng.integers(0, len(xy)))})
        for n, (a, b) in enumerate(zip(cuts[:-1], cuts[1:])):
            if b - a < 1 or (n and rng.random() < 0.3):
                continue
            p = grading.Plan(xy[a:b + 1], 10.0 + rng.choice([0.0, 0.03, -3.0]) + 0.3 * np.sin(xy[a:b + 1, 0] / 40.0), half)
            p.rank = rank if rng.random() < 0.8 else grading.GRADE_RANK_NONE
            p.open_tunnel = bool(rng.random() < 0.3) and p.rank >= 0
            tunnels.append((f"r{rng.integers(30):02d}{grading.TUNNEL_TAG}{i}{n}", p))
    how = rng.random()
    if how < 0.35:                  # a ring of one road's pieces closed by the tunnel alone, its two arms crossing
        rank, r, c = ranks[rng.integers(len(ranks))], rng.uniform(60.0, 110.0), rng.uniform(100.0, 200.0, 2)

        def arc(a, b, off):
            t = np.linspace(a, b, max(3, int(abs(b - a) * r / 8.0)))
            rr = r + off * np.abs(t - a)
            return np.stack([c[0] + rr * np.cos(t), c[1] + rr * np.sin(t)], axis=1)
        for name, a, b, off in (("ya", 0.15, 3.5, 3.0), ("yb", -0.15, -3.5, -3.0)):
            xy = arc(a, b, off)
            for n, k in enumerate(range(0, len(xy) - 1, 3)):
                if len(xy[k:k + 4]) >= 2:
                    p = plan(xy[k:k + 4], rank)
                    p.z, p.rid, p.abut = 10.0 + 0.004 * xy[k:k + 4, 0] * (1 if name == "ya" else -1), -1, (False, False)
                    roads.append((f"{name}{n:02d}", p))
        mid = np.stack([c[0] + r * np.cos(np.linspace(-0.15, 0.15, 5)), c[1] + r * np.sin(np.linspace(-0.15, 0.15, 5))],
                       axis=1)
        mid[0], mid[-1] = arc(-0.15, -3.5, -3.0)[0], arc(0.15, 3.5, 3.0)[0]
        p = grading.Plan(mid, 10.0 + 0.004 * mid[:, 0] * np.linspace(-1.0, 1.0, 5), 5.0)
        p.rank = rank
        tunnels.append((f"yt{grading.TUNNEL_TAG}", p))
        lines.append((mid, 5.0, rank))
    elif how < 0.7:                 # a ladder: each road ends on the one before, a class lower, the first on the tunnel
        at, heading = rng.uniform(100.0, 200.0, 2), rng.uniform(0.0, 6.283)
        xy = line(at, heading, 40.0)
        p = grading.Plan(xy, 10.0 + 0.3 * np.sin(xy[:, 0] / 40.0) + 0.03, 6.0)
        p.rank = max(ranks) + 2
        tunnels.append((f"zt{grading.TUNNEL_TAG}", p))
        lines.append((xy, 6.0, p.rank))
        for n, rank in enumerate(sorted(ranks, reverse=True)):
            heading += rng.choice([-1.57, 1.57]) + rng.normal(0.0, 0.2)
            on = xy[min(len(xy) - 1, 1 + int(rng.integers(len(xy))))]
            xy = np.stack([on + s * np.array([np.cos(heading), np.sin(heading)]) for s in np.arange(0.0, 26.0, 3.0)])
            p = plan(xy, rank)
            p.z, p.abut, p.half, p.road_half = 10.0 + 0.3 * np.sin(xy[:, 0] / 40.0), (False, False), 4.0, 3.5
            roads.append((f"z{n}", p))
    return roads, tunnels, lines


def merged(pairs):
    plans = [p for _f, p in sorted(pairs, key=lambda q: (q[0], float(q[1].xy[0, 0]), float(q[1].xy[0, 1])))]
    out = list(plans)
    return plans, out, grading.merge_plan_set(out)


class ReachTest(unittest.TestCase):
    def test_random_tunnels_change_nothing_out_of_their_reach(self):
        cleared = near_moved = 0
        for seed in range(400):
            rng = np.random.default_rng(seed)
            roads, tunnels, lines = network(rng)
            plans, out, pack = merged(roads)
            reach = planreach.Reach(plans, out, pack)
            self.assertFalse(reach.odd)
            pts = rng.uniform(-60.0, 360.0, (1500, 2))
            ends = np.concatenate([p.xy[[0, -1]] for _f, p in roads + tunnels])
            pts = np.concatenate([pts, ends[rng.integers(len(ends), size=700)] + rng.normal(0.0, 6.0, (700, 2))])
            hit = planreach.near(pts, reach.segments(lines))
            _p, _o, whole = merged(roads + tunnels)
            base = 10.0 + rng.normal(0.0, 1.0, len(pts))
            for clear, some in ((True, np.flatnonzero(~hit)), (False, np.flatnonzero(hit))):
                if not len(some):
                    continue
                x, y = pts[some, 0].copy(), pts[some, 1].copy()
                a = np.asarray(grading.grade_points(x, y, base[some], pack, 0.05))
                b = np.asarray(grading.grade_points(x, y, base[some], whole, 0.05))
                diff = a.view(np.uint64) != b.view(np.uint64)
                if clear:
                    cleared += len(some)
                    self.assertFalse(diff.any(), f"seed {seed}: {int(diff.sum())} of {len(some)} cleared points moved")
                else:
                    near_moved += int(diff.sum())
        self.assertGreater(cleared, 100_000)
        self.assertGreater(near_moved, 10_000, "the tunnels of this test change nothing: it proves nothing")


def replay(name, short=()):
    """(PlanStore, frame, site) of a drivability replay, its road stages of the cells short said made short."""
    import drivability as dv
    import interchanges
    site = interchanges.load(name, dv.SITES[name][0], keep_m=dv.KEEP_M_SITE.get(name, dv.KEEP_M))
    md = SimpleNamespace(cell=lambda key, **kw: SimpleNamespace(layers={"roads": site.cells.get(str(key))}),
                         dem=SimpleNamespace(sample=site.sample))
    dv._hook_cells(site, md, name)
    store = grading.PlanStore(md, site.sample)
    store.frame_of = lambda region: site.frame
    made = grading._Planner._make_cell_roads

    def stage(self, key):
        if str(key) in short:
            revisit.fault(here=True)
        return made(self, key)
    return store, site, mock.patch.object(grading._Planner, "_make_cell_roads", stage)


class ReplayTest(unittest.TestCase):
    SITES = ("casagranda_portal", "riva_pontera_tunnel", "torbole_adige_tunnel", "vienna_kennedy_1083")

    def queries(self, site, rng):
        """Point sets as a bridge chain's: near the tunnels' ends, along the cells' borders, anywhere on the place."""
        import roads
        pts = []
        for name in sorted(site.cells):
            key, f = mapcells.CellKey(*map(int, name.split("/"))), site.cells[name]
            lo0, la0, lo1, la1 = key.bounds()
            specs = roads.tunnel_specs(f)
            for i in range(len(f)):
                for r in (roads.tunnel_parts(f, i) if specs[i] is not None else ()):
                    r = np.asarray(r)
                    for q in (r[0], r[-1], r[rng.integers(len(r))]):
                        pts += [(q[1] + rng.normal(0.0, s), q[0] + rng.normal(0.0, s)) for s in (1e-5, 1e-4, 8e-4)]
            for i in rng.integers(len(f), size=60):
                q = np.asarray(f.parts(int(i))[0][0])
                q = q[rng.integers(len(q))]
                pts.append((q[1] + rng.normal(0.0, 1e-4), q[0] + rng.normal(0.0, 1e-4)))
                pts.append((np.clip(q[1], la0, la1), lo0 if rng.random() < 0.5 else lo1))
        pts = np.array(pts)[rng.permutation(len(pts))]
        out = []
        while len(pts):
            n = int(rng.integers(1, 9))
            out.append((pts[:n, 0], pts[:n, 1]))
            pts = pts[n:]
        return out[:120]

    def test_the_parts_heights_are_the_whole_plans(self):
        used = wholes = graded = 0
        rng = np.random.default_rng(5)
        with mock.patch.object(revisit, "ON", False):
            for name in self.SITES:
                for some_short in (False, True):
                    names = sorted(replay(name)[1].cells)
                    short = set(names[::2]) if some_short else ()
                    store_a, site, patch = replay(name, short)
                    store_b, _s, patch_b = replay(name, short)
                    for la, lo in self.queries(site, np.random.default_rng(3)):
                        base = np.asarray(site.sample(la, lo), np.float64)
                        for (pl, idx), (ql, _i) in zip(store_a.planners_of(la, lo), store_b.planners_of(la, lo)):
                            idx = slice(None) if idx is None else idx
                            before = set(pl.cells)
                            with patch, revisit.scope() as fa:
                                a = pl.apply(la[idx], lo[idx], base[idx], grading.ROAD_LIFT, parts=True)
                            with patch_b, revisit.scope() as fb:
                                b = ql.apply(la[idx], lo[idx], base[idx], grading.ROAD_LIFT)
                            with self.subTest(name, short=some_short):
                                self.assertEqual(bits(a), bits(b))
                                # (short as soon as a road stage it read is; the whole read may be short of more)
                                self.assertFalse(fa.n and not fb.n)
                                read = pl._keys(la[idx], lo[idx])
                                if any(str(k) in short for k in read):
                                    self.assertTrue(fa.n)
                            used += any(k not in pl.cells for k in read)
                            # the AI graph's far ground (planned_only), wherever: under the same cells on both sides
                            fla, flo = la[idx] + rng.normal(0.0, 5e-3), lo[idx] + rng.normal(0.0, 5e-3)
                            far = np.asarray(site.sample(fla, flo), np.float64)
                            with patch:
                                a = pl.apply(fla, flo, far, grading.ROAD_LIFT, planned_only=True)
                            with patch_b:
                                b = ql.apply(fla, flo, far, grading.ROAD_LIFT, planned_only=True)
                            with self.subTest(name, short=some_short, planned_only=True):
                                self.assertEqual(bits(a), bits(b))
                            graded += int((a != far).sum())
                            wholes += len(set(pl.cells) - before)
        self.assertGreater(used, 0, "every cell was planned whole: nothing in parts was tested")
        self.assertGreater(graded, 0, "no far point was graded")
        self.assertGreater(wholes, 0, "no tunnel reached a point: the whole cells of a part set were not tested")


class PartSetTest(unittest.TestCase):
    """_part_set over made up cells: what is kept, and what is said."""
    KEYS = [mapcells.CellKey(14, 100, 200), mapcells.CellKey(14, 101, 200)]

    def planner(self, tunnels=(), short=False, failed=()):
        g = grading._Planner.__new__(grading._Planner)
        g.lock, g.store, g.shared, g.frame = threading.Lock(), None, None, None
        g.cells, g.dgcells, g.short, g.stage_short, g.parted = {}, {}, set(), set(), set()
        g.log = []

        def plan(x):
            p = grading.Plan(np.array([[x, 0.0], [x + 20.0, 0.0]]), np.array([5.0, 5.0]), 4.0)
            p.rank = grading.GRADE_RANK_BUILT + 5
            return p

        def part(key):
            g.log.append(("part", key))
            if key in failed:
                return None
            if short:
                revisit.fault(here=True)
            return [("r%d" % key.x, plan(100.0 * (key.x - 100)))], []

        def whole(key):
            g.log.append(("whole", key))
            g.dgcells[key] = []
            g.cells[key] = [("r%d" % key.x, plan(100.0 * (key.x - 100)))]
            return g.cells[key]
        g._part_cell, g._cell_plans = part, whole
        g._plan_missing = lambda keys, stages=False: None
        g._tunnel_lines = lambda key: list(tunnels) if key == self.KEYS[0] else []
        g._foreign = lambda key: None
        return g

    def test_a_part_set_is_kept_apart_from_the_whole_plans(self):
        g = self.planner()
        got = g._part_set(self.KEYS, np.array([[5.0, 1.0]]))
        self.assertEqual(got[0].whole, [])
        self.assertEqual((g.cells, g.dgcells), ({}, {}))
        self.assertEqual([k[1] for k in g._plan_sets], ["part"])
        self.assertIs(g._part_set(self.KEYS, np.array([[7.0, 1.0]]))[0], got[0])
        self.assertEqual(len(g.log), 2)
        g._plan_set(self.KEYS, False)       # (the whole set is made from the whole plans)
        self.assertEqual([a for a, _k in g.log[2:]], ["whole", "whole"])

    def test_the_cell_whose_tunnel_reaches_a_point_is_planned_whole(self):
        g = self.planner([(np.array([[0.0, 50.0], [40.0, 50.0]]), 4.0, grading.GRADE_RANK_BUILT + 5)])
        self.assertEqual(g._part_set(self.KEYS, np.array([[5.0, -30.0]]))[0].whole, [])
        self.assertEqual(g._part_set(self.KEYS, np.array([[5.0, 40.0]]))[0].whole, self.KEYS[:1])
        self.assertEqual(list(g.cells), self.KEYS[:1])
        self.assertEqual(g._part_set(self.KEYS, np.array([[5.0, -30.0]]))[0].whole, self.KEYS[:1])

    def test_the_cells_of_a_part_set_count_as_planned_for_the_graph_alone(self):
        """apply(planned_only) grades under the cells the whole plans would have been made of; the other readers of
        the cells planned already read whole plans only."""
        g = self.planner()
        self.assertEqual(g._planned_keys(self.KEYS, parted=True), [])
        g._part_set(self.KEYS, np.array([[5.0, 1.0]]))
        self.assertEqual(g._planned_keys(self.KEYS, parted=True), self.KEYS)
        self.assertEqual(g._planned_keys(self.KEYS), [])
        # (a cell of a neighbouring region: noted with its own planner, as its whole plans would be kept there)
        a, b = self.planner(), self.planner()
        a._foreign = lambda key: b if key == self.KEYS[1] else None
        b._foreign = lambda key: a if key == self.KEYS[0] else None
        a._asked_parted(self.KEYS)
        self.assertEqual((a.parted, b.parted), ({self.KEYS[0]}, {self.KEYS[1]}))
        self.assertEqual(b._planned_keys(self.KEYS, parted=True), self.KEYS)

    def test_a_short_part_is_said_at_every_read(self):
        g = self.planner(short=True)
        for _ in range(3):
            with revisit.scope() as b:
                self.assertIsNotNone(g._part_set(self.KEYS, np.array([[5.0, 1.0]])))
            self.assertGreater(b.n, 0)
        self.assertEqual(len(g.log), 2)

    def test_what_is_not_known_is_planned_whole(self):
        g = self.planner(failed=self.KEYS[1:])
        self.assertIsNone(g._part_set(self.KEYS, np.array([[5.0, 1.0]])))
        self.assertFalse(g._plan_sets)
        g = self.planner()
        g._tunnel_lines = lambda key: None if key == self.KEYS[0] else []
        self.assertEqual(g._part_set(self.KEYS, np.array([[5.0, 1.0]]))[0].whole, self.KEYS[:1])

    def test_shared_road_stages_are_made_one_after_another(self):
        """Where the run's processes share their road stages, a process makes them singly, so each is claimed
        (_road_stage claims only the one stage its process is making) and none is made twice."""
        class Shared:
            wanted = ()

            def stages_shared(self):
                return True

            def stage_busy(self, key):
                return False

            def stage_want(self, keys):
                self.wanted = tuple(keys)

        for shared, most in ((Shared(), 1), (None, 2)):
            g = self.planner()
            del g._plan_missing         # (the planner's own)
            g.shared, now, seen, lock = shared, [0], [], threading.Lock()

            def part(key):
                with lock:
                    now[0] += 1
                    seen.append(now[0])
                time.sleep(0.05)
                with lock:
                    now[0] -= 1
            g._part_cell = part
            g._foreign = lambda key: None
            keys = [mapcells.CellKey(14, 100 + i, 200) for i in range(4)]
            g._plan_missing(keys, stages=True)
            with self.subTest(shared=shared is not None):
                self.assertEqual(len(seen), 4)
                (self.assertEqual if most == 1 else self.assertGreaterEqual)(max(seen), most)
                self.assertEqual(grading._STAGE_CROWD[0], 0)
            if shared is not None:
                self.assertEqual(shared.wanted, tuple(keys))

    def test_modes_whose_tunnels_change_the_roads_ask_for_whole_plans(self):
        for where, name in ((grading.racedig, "ON"), (grading, "BATTER_ON"), (grading, "PROFILE_PINS"),
                            (grading.roadsmod, "UNDERWATER_BOX"), (grading.roadsmod, "TUNNEL_CANON")):
            with self.subTest(name), mock.patch.object(where, name, True):
                self.assertIsNone(self.planner()._part_set(self.KEYS, np.array([[5.0, 1.0]])))


if __name__ == "__main__":
    unittest.main()
