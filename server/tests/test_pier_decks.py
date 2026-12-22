"""Piers keep clear of the other decks under their bridge (roads.pier_hits_deck): pier_sites moves a pier off a lower
deck or leaves it out, BridgeProfiles._precommit hands it the chain's decks (its own parts at their solved heights, the
pool's other parts by map level), and roadmesh._piers_clear drops any pier still standing through a deck when the tile
is drawn, the decks the road system draws (rs_hide) included (the Yokohama expressway's stacked ramps, 2026-12-20)."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import roadmesh  # noqa: E402
import roads  # noqa: E402


def flat(q):
    return np.zeros(len(q))


def upper():
    """A 200 m deck along x at 20 m."""
    xy = np.c_[np.arange(0.0, 200.1, 4.0), np.zeros(51)]
    return xy, np.full(51, 20.0)


MID = 80.0      # (a pier site of upper()'s: its span 44 m under a 20 m deck, piers at 40, 80, 120, 160 m)


def lower(x=MID, z=8.0, half=6.0):
    """A deck across the upper one at x, its top at z (a straight line of two points: a shaped deck's long row)."""
    return (np.array([[x, -80.0], [x, 80.0]]), half, np.array([z, z]), False)


def drawn(**kw):
    """lower() as pier_sites takes a solved deck: (xy, top z, half width)."""
    xy, half, z, _ = lower(**kw)
    return xy, z, half


class PierHitsDeckTest(unittest.TestCase):
    def test_a_lower_deck_across_the_footprint(self):
        foot = np.c_[np.full(5, MID), np.linspace(-3.0, 3.0, 5)]
        self.assertTrue(roads.pier_hits_deck(foot, 1.2, 17.0, -1.0, [lower()]))

    def test_a_deck_above_the_pier_top_or_under_its_foot(self):
        foot = np.c_[np.full(5, MID), np.linspace(-3.0, 3.0, 5)]
        self.assertFalse(roads.pier_hits_deck(foot, 1.2, 17.0, -1.0, [lower(z=20.0)]))     # (its own level)
        self.assertFalse(roads.pier_hits_deck(foot, 1.2, 17.0, -1.0, [lower(z=-3.0)]))     # (under the footing)

    def test_a_deck_beside_the_pier(self):
        foot = np.c_[np.full(5, MID), np.linspace(-3.0, 3.0, 5)]
        self.assertFalse(roads.pier_hits_deck(foot, 1.2, 17.0, -1.0, [lower(x=MID + 20.0)]))

    def test_an_unsolved_deck_by_its_level(self):
        foot = np.c_[np.full(5, MID), np.linspace(-3.0, 3.0, 5)]
        xy, half, _z, _ = lower()
        self.assertTrue(roads.pier_hits_deck(foot, 1.2, 17.0, -1.0, [(xy, half, None, True)]))
        self.assertFalse(roads.pier_hits_deck(foot, 1.2, 17.0, -1.0, [(xy, half, None, False)]))


class PierSitesDecksTest(unittest.TestCase):
    def test_no_pier_through_a_lower_deck(self):
        xy, z = upper()
        free = roads.pier_sites(xy, z, 10.0, flat)
        self.assertTrue(any(abs(p[0] - MID) < 1.0 for p in free), "a pier there without the lower deck")
        ps = roads.pier_sites(xy, z, 10.0, flat, decks=[drawn()])
        self.assertEqual(len(ps), len(free), "moved along, not left out")
        for p in ps:
            self.assertGreater(abs(p[0] - MID), 6.0 + roadmesh.PIER_T / 2, "no pier on the lower deck")

    def test_a_higher_deck_changes_nothing(self):
        xy, z = upper()
        self.assertEqual(roads.pier_sites(xy, z, 10.0, flat, decks=[drawn(z=30.0)]),
                         roads.pier_sites(xy, z, 10.0, flat))


class _Store(roads.BridgeProfiles):
    """A BridgeProfiles with flat dry ground and no frame (only _precommit is used)."""

    def __init__(self):
        self.depth = {}

    def _ground(self, xy):
        return np.zeros(len(xy))

    def _wet_at(self, xy):
        return np.zeros(len(xy), bool)


class _Spec:
    def __init__(self, width):
        self.width = width


class PrecommitDecksTest(unittest.TestCase):
    def pool(self, level_low):
        xy, _z = upper()
        low = np.array([[MID, -80.0], [MID, 80.0]])
        return {("up", 0): (_Spec(10.0), xy, 0.0, 2.0, len(xy)),
                ("low", 0): (_Spec(10.0), low, 0.0, level_low, 2)}

    def piers(self, pool, comp, shaped):
        st = _Store()
        k = ("up", 0)
        decks = [(v[1], v[2], v[0].width / 2) for c, v in shaped.items() if c != k] + st._lower_decks(k, comp, pool)
        return st._precommit(k, shaped[k], {}, decks)

    def test_another_chains_lower_deck_by_its_level(self):
        xy, z = upper()
        shaped = {("up", 0): (_Spec(10.0), xy, z, 0.0)}
        ps = self.piers(self.pool(1.0), [("up", 0)], shaped)
        self.assertTrue(ps and all(abs(p[0] - MID) > 6.0 for p in ps))
        ps = self.piers(self.pool(3.0), [("up", 0)], shaped)      # (a higher level: not in the way)
        self.assertTrue(any(abs(p[0] - MID) < 1.0 for p in ps))

    def test_the_chains_own_part_by_its_heights(self):
        xy, z = upper()
        low = np.array([[MID, -80.0], [MID, 80.0]])
        shaped = {("up", 0): (_Spec(10.0), xy, z, 0.0), ("low", 0): (_Spec(10.0), low, np.array([8.0, 8.0]), 0.0)}
        ps = self.piers(self.pool(3.0), [("up", 0), ("low", 0)], shaped)    # (its level says higher, its heights not)
        self.assertTrue(ps and all(abs(p[0] - MID) > 6.0 for p in ps))

    def test_the_switch(self):
        xy, z = upper()
        shaped = {("up", 0): (_Spec(10.0), xy, z, 0.0)}
        was = roads.BridgeProfiles.PIER_DECKS_ON
        roads.BridgeProfiles.PIER_DECKS_ON = False
        try:
            ps = self.piers(self.pool(1.0), [("up", 0)], shaped)
        finally:
            roads.BridgeProfiles.PIER_DECKS_ON = was
        self.assertTrue(any(abs(p[0] - MID) < 1.0 for p in ps))


class PiersClearTest(unittest.TestCase):
    def chunk(self, **kw):
        c = {"deck": True, "fixed": True, "w": 10.0, "m": "asphalt",
             "n": [[MID, -80.0, 8.0], [MID, 80.0, 8.0]]}
        c.update(kw)
        return c

    def pier(self):
        return (MID, 0.0, 1.0, 0.0, 17.0, -1.0, 10.0)

    def test_a_pier_through_a_lower_deck_is_left_out(self):
        decks = roadmesh._pier_decks([self.chunk()])
        self.assertEqual(roadmesh._piers_clear([self.pier()], decks), [])

    def test_the_road_systems_hidden_decks_count(self):
        self.assertEqual(len(roadmesh._pier_decks([self.chunk(rs_hide=True)])), 1)
        self.assertEqual(roadmesh._pier_decks([self.chunk(tunnel=True)]), [])
        self.assertEqual(roadmesh._pier_decks([self.chunk(fixed=False)]), [])

    def test_a_deck_away_from_the_pier(self):
        decks = roadmesh._pier_decks([self.chunk(n=[[MID + 40.0, -80.0, 8.0], [MID + 40.0, 80.0, 8.0]])])
        self.assertEqual(roadmesh._piers_clear([self.pier()], decks), [self.pier()])

    def test_deck_mesh_drops_it_with_the_deck_hidden(self):
        hidden = self.chunk(rs_hide=True)
        with_deck = roadmesh.deck([hidden], (0.0, 0.0, 0.0), [self.pier()])
        alone = roadmesh.deck([], (0.0, 0.0, 0.0), [self.pier()])
        self.assertIsNotNone(alone)
        self.assertTrue(with_deck is None or len(with_deck[0]) < len(alone[0]))


if __name__ == "__main__":
    unittest.main()
