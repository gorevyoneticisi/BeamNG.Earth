"""The searches that measure only what is near give what measuring everything gave: a building against the rails
(buildings.on_rail_bed), the ground against the corrected bridge decks (grading._decks_reaching)."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import buildings  # noqa: E402
import fast  # noqa: E402
import grading  # noqa: E402
import railways  # noqa: E402


def every_segment(ring, rails_xy, step=1.0):
    """on_rail_bed as it was: every outline sample against every segment."""
    pts = [ring.mean(0)[None]]
    for a, b in zip(ring, np.roll(ring, -1, axis=0)):
        n = max(1, int(np.ceil(float(np.sqrt(((b - a) ** 2).sum())) / step)))
        pts.append(a + (b - a) * (np.arange(n) / n)[:, None])
    allp = np.vstack(pts)
    for ln in rails_xy:
        a, d = ln[:-1], ln[1:] - ln[:-1]
        t = np.clip(((allp[:, None] - a[None]) * d[None]).sum(2) / np.maximum((d * d).sum(1), 1e-12)[None], 0.0, 1.0)
        q = a[None] + t[:, :, None] * d[None]
        if float(np.sqrt(((q - allp[:, None]) ** 2).sum(2)).min()) <= buildings.RAIL_BED_CLEAR_M:
            return True
    return False


class NearOnly(unittest.TestCase):
    def test_buildings_against_the_rails(self):
        r = np.random.default_rng(3)
        rails = [np.cumsum(np.vstack([r.uniform(0, 600, 2), r.uniform(-25, 25, (int(n), 2))]), 0)
                 for n in r.integers(1, 40, 12)] + [np.array([[5.0, 5.0], [5.0, 5.0]])]
        table = buildings.RailSegments(rails)
        hits = 0
        for _ in range(600):
            c, (w, h), t = r.uniform(-50, 650, 2), r.uniform(1, 30, 2), r.uniform(0, np.pi)
            rot = np.array([[np.cos(t), np.sin(t)], [-np.sin(t), np.cos(t)]])
            ring = np.array([[-w, -h], [w, -h], [w, h], [-w, h]]) @ rot + c
            want = every_segment(ring, rails)
            self.assertEqual(buildings.on_rail_bed(ring, table), want)
            self.assertEqual(buildings.on_rail_bed(ring, rails), want)
            hits += want
        self.assertTrue(50 < hits < 550, hits)
        self.assertFalse(buildings.on_rail_bed(ring, []))

    def test_at_the_very_distance(self):
        rail = [np.array([[0.0, 0.0], [100.0, 0.0]])]
        c = buildings.RAIL_BED_CLEAR_M
        for d, on in ((c - 1e-9, True), (c, True), (c + 1e-6, False), (c + 0.02, False)):
            ring = np.array([[10.0, d], [20.0, d], [20.0, d + 5], [10.0, d + 5]])
            self.assertEqual(buildings.on_rail_bed(ring, rail), on, d)

    def test_height_limits_by_point(self):
        r = np.random.default_rng(9)
        limits = [(np.cumsum(np.vstack([r.uniform(0, 300, 2), r.uniform(-20, 20, (int(n), 2))]), 0), float(k))
                  for k, n in enumerate(r.integers(0, 9, 60))]
        pts = r.uniform(-20, 320, (400, 2))
        want = [[h for xy, h in limits if railways.limit_near([(xy, h)], p)] for p in pts]
        self.assertEqual(railways.limits_by_point(limits, pts), want)
        self.assertTrue(20 < sum(map(bool, want)) < 390)
        self.assertEqual(railways.limits_by_point([], pts[:2]), [[], []])

    def test_boxes_holding_a_point(self):
        r = np.random.default_rng(3)
        for n in (1, 40, 64, 65, 900):
            lo = r.uniform(0, 1000, (200, 2))
            boxes = np.concatenate([lo, lo + r.uniform(0, 60, (200, 2))], axis=1)
            e, m = r.uniform(0, 1000, (2, n))
            want = [bool(((e >= b[0] - 9.0) & (e <= b[2] + 9.0) & (m >= b[1] - 9.0) & (m <= b[3] + 9.0)).any())
                    for b in boxes]
            self.assertEqual(grading._boxes_hold(boxes, e, m, 9.0).tolist(), want, n)

    def test_the_reach_of_a_deck_corrected_in_part(self):
        """A long deck with a weight at a few stations changes no ground past _deck_reach, bends and repeated points or
        not, and most of its box is past it."""
        r = np.random.default_rng(1)
        some = past = 0
        for t in range(600):
            k, turn = int(r.integers(2, 25)), (0.05, 0.6, 1.0, 2.5)[t % 4]
            h, step = np.cumsum(r.uniform(-turn, turn, k)) + r.uniform(0, 6), r.uniform(1, 40, k)
            step[r.random(k) < 0.02] = 0.0
            line = np.ascontiguousarray(np.cumsum(np.c_[step * np.cos(h), step * np.sin(h)], 0) + r.uniform(-9e3, 9e3, 2))
            m, a = int(r.integers(1, 14)), int(r.integers(0, 14))
            rows = np.zeros((m, 6))
            rows[:, 0] = np.linspace(0, np.hypot(*np.diff(line, axis=0).T).sum(), m)
            rows[:, 1:3] = 1.0
            rows[:, 3:5] = r.uniform(5, 30, (m, 2))
            rows[a:a + 3, 5] = r.uniform(0.1, 1)
            p = r.uniform(line.min(0) - 45, line.max(0) + 45, (400, 2))
            e, n, z = p[:, 0].copy(), p[:, 1].copy(), np.full(400, 50.0)
            got = fast.deck_ground_apply(e, n, z, np.array([0, k], np.int64), line, np.array([5.0]),
                                         np.array([0, m], np.int64), rows, grading.DECK_GROUND_BLEND_M,
                                         grading.DECK_GROUND_END_M)
            b = grading._deck_reach(line, 5.0, rows)
            far = (e < b[0]) | (e > b[2]) | (n < b[1]) | (n > b[3])
            past += int(far.sum())
            if got is not None:
                some += int((got != z).sum())
                self.assertTrue((got == z)[far].all(), t)
        self.assertTrue(some > 5000 and past > 20000, (some, past))

    def test_ground_against_the_decks(self):
        r = np.random.default_rng(5)
        act = []
        for n in r.integers(2, 12, 40):
            line = np.cumsum(np.vstack([r.uniform(0, 2000, 2), r.uniform(-30, 30, (int(n), 2))]), 0)
            m = int(r.integers(1, 9))
            rows = np.column_stack([np.sort(r.uniform(0, 200, m)), r.uniform(0, 4, (m, 2)), r.uniform(5, 40, (m, 2)),
                                    r.uniform(0, 1, m)])
            act.append((line, float(r.uniform(2, 9)), rows))
        off, xy, half = fast._lines_flat([(p[0], p[1]) for p in act])
        soff = np.r_[0, np.cumsum([len(p[2]) for p in act])].astype(np.int64)
        pack = grading._DeckPack((None, off, xy, half, soff, np.ascontiguousarray(np.concatenate([p[2] for p in act]))))
        ends = (grading.DECK_GROUND_BLEND_M, grading.DECK_GROUND_END_M)
        changed = passed = 0
        for i, k in enumerate([1] * 900 + [5, 40, 400, 3000]):
            c = r.uniform(-200, 2200, 2) if i % 3 == 0 else xy[r.integers(len(xy))] + r.uniform(-15, 15, 2)
            e, n = c[0] + r.uniform(-1, 1, k) * k, c[1] + r.uniform(-1, 1, k) * k
            base = r.uniform(0, 12, k)
            whole = fast.deck_ground_apply(e, n, base, *pack[1:], *ends)
            parts = grading._decks_reaching(pack, e, n)
            got = None if parts is None else fast.deck_ground_apply(e, n, base, *parts, *ends)
            passed += parts is None
            if whole is None:
                self.assertIsNone(got)
            else:
                changed += 1
                self.assertEqual(whole.tobytes(), got.tobytes())
        self.assertTrue(changed > 20 and passed > 20, (changed, passed))
        self.assertIs(grading._decks_reaching(pack, np.array([np.nan]), np.array([0.0]))[0], off)


if __name__ == "__main__":
    unittest.main()
