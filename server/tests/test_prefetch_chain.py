"""A fast player's chain of predicted blocks (earthd.predict_chain): the next requests in order, each one predict_request
from the last, along the path; none standing; no repeats."""
import os
import sys
import unittest
import unittest.mock  # (RushTest's unittest.mock.patch: not imported by another test first)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import earthd  # noqa: E402


class PrefetchChainTest(unittest.TestCase):
    def test_chain(self):
        rule = earthd.FOLLOW_RULES[1024.0]                 # the 1 km block (by its width in metres)
        v = 223.0                                   # 500 mph, west
        first = earthd.predict_request(0.0, 0.0, -v, 0.0, 0.0, 0.0, rule)
        chain = earthd.predict_chain(0.0, 0.0, -v, 0.0, 0.0, 0.0, rule, 4)
        self.assertGreaterEqual(len(chain), 3, chain)
        self.assertEqual(chain[0], first, "the first: the mod's next request")
        xs = [c[0] for c in chain]
        self.assertEqual(xs, sorted(xs, reverse=True), "westward, in order")
        self.assertEqual(len(set(chain)), len(chain), "no repeats")
        self.assertTrue(all(abs(c[1]) < 1e-6 for c in chain), "on the path")
        self.assertEqual(earthd.predict_chain(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, rule, 4), [], "standing: none")


    def test_along_the_route(self):
        """On the GPS route the chain follows it round a corner (predict_route_chain); off it, or heading the other
        way, none (the straight chain then)."""
        import numpy as np
        rule = earthd.FOLLOW_RULES[1024.0]
        v = 67.0                                    # 150 mph, east, then the route turns north at x = 600
        route = np.array([[-200.0, 0.0], [600.0, 0.0], [600.0, 2500.0]])
        chain = earthd.predict_route_chain(route, 0.0, 0.0, v, 0.0, 0.0, 0.0, rule, 5)
        self.assertGreaterEqual(len(chain), 3, chain)
        self.assertEqual(chain[0], earthd.predict_request(0.0, 0.0, v, 0.0, 0.0, 0.0, rule), "the first as before")
        self.assertGreater(max(c[1] for c in chain), 500.0, "round the corner, north")
        self.assertEqual(len(set(chain)), len(chain), "no repeats")
        straight = earthd.predict_chain(0.0, 0.0, v, 0.0, 0.0, 0.0, rule, 5)
        self.assertTrue(all(abs(c[1]) < 1e-6 for c in straight), "the straight chain stays east")
        self.assertIsNone(earthd.predict_route_chain(route, 0.0, 300.0, v, 0.0, 0.0, 0.0, rule, 5), "off it")
        self.assertIsNone(earthd.predict_route_chain(route, 0.0, 0.0, -v, 0.0, 0.0, 0.0, rule, 5), "the other way")
        self.assertIsNone(earthd.predict_route_chain(None, 0.0, 0.0, v, 0.0, 0.0, 0.0, rule, 5), "no route")


class RushTest(unittest.TestCase):
    """What the car reaches within moments is built before the server's other work (budget.rush): the moments from
    which a road geotile and a block are (Server.geo_rush_at, Server.block_rush_at)."""

    def server(self, v=(96.0, 0.0), at=(0.0, 0.0), **conn):
        import types
        import geodesy
        lat, lon = 52.2, 8.9
        a = earthd.Anchor(2, lat, lon, geodesy.EnuFrame(lat, lon))
        c = types.SimpleNamespace(active=2, focus=at, vel=v, rebase_to=None, **conn)
        return types.SimpleNamespace(anchors={2: a}, connections=[c], follow=earthd.FOLLOW_RULES[1024.0]), a, c

    def tile_at(self, a, x, y):
        import geotiles
        la, lo, _ = a.frame.enu_to_geodetic(x, y, 0.0)
        return geotiles.tile_of(float(la), float(lo))

    def test_a_road_tile_by_the_time_to_reach_it(self):
        import budget
        import geotiles
        srv, a, c = self.server()
        with unittest.mock.patch.object(earthd.time, "time", lambda: 1000.0):
            gx, gy = self.tile_at(a, 3000.0, 0.0)
            d = geotiles.quad_dist(geotiles.quad(a.frame, gx, gy), 0.0, 0.0)
            self.assertAlmostEqual(earthd.Server.geo_rush_at(srv, gx, gy), 1000.0 + d / 96.0 - budget.RUSH_S, places=6)
            self.assertGreater(earthd.Server.geo_rush_at(srv, gx, gy), 1000.0, "30 s ahead: not yet")
            near = self.tile_at(a, 600.0, 0.0)
            self.assertLess(earthd.Server.geo_rush_at(srv, *near), 1000.0, "6 s ahead: by now")
            under = self.tile_at(a, 0.0, 0.0)
            self.assertEqual(earthd.Server.geo_rush_at(srv, *under), 1000.0 - budget.RUSH_S, "the car is in it")
            self.assertIsNone(earthd.Server.geo_rush_at(srv, *self.tile_at(a, -600.0, 0.0)), "passed")
            c.vel = (0.0, 0.0)
            self.assertIsNone(earthd.Server.geo_rush_at(srv, *near), "nobody on the way")
            c.vel = (5.0, 0.0)
            self.assertGreater(earthd.Server.geo_rush_at(srv, *near), 1000.0, "a slow car: only the tiles right ahead")

    def test_a_block(self):
        import budget
        srv, a, c = self.server()
        reach = earthd.FOLLOW_RULES[1024.0].fast_reach
        with unittest.mock.patch.object(earthd.time, "time", lambda: 1000.0):
            f = earthd.Server.block_rush_at
            self.assertEqual(f(srv, 2, 3072.0, 0.0, earthd.LANE_REQUEST), 1000.0, "the mod waits for it")
            self.assertAlmostEqual(f(srv, 2, 768.0, 128.0, earthd.LANE_PREFETCH),
                                   1000.0 + (768.0 - reach) / 96.0 - budget.RUSH_S)
            self.assertLess(f(srv, 2, 1152.0, 0.0, earthd.LANE_PREFETCH), 1000.0, "the mod asks for it within moments")
            self.assertGreater(f(srv, 2, 3072.0, 0.0, earthd.LANE_PREFETCH), 1000.0, "the chain's far end: not yet")
            self.assertIsNone(f(srv, 2, -768.0, 0.0, earthd.LANE_PREFETCH), "behind the car")
            self.assertIsNone(f(srv, 5, 768.0, 0.0, earthd.LANE_PREFETCH), "nobody on that anchor")
            c.rebase_to = (earthd.Anchor(5, 52.3, 8.9, a.frame), 0.0, 0.0)
            self.assertEqual(f(srv, 5, 768.0, 0.0, earthd.LANE_PREFETCH), 1000.0, "past a rebase moments away")
            c.rebase_to, c.vel = None, (0.0, 0.0)
            self.assertIsNone(f(srv, 2, 768.0, 0.0, earthd.LANE_PREFETCH), "standing")


if __name__ == "__main__":
    unittest.main()
