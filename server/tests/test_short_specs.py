"""Road specs made while a download failed: made a few times per build, not at every call, their faults said each time they are read, and made
again by the next build (issue #2146: a German cell's plans made them again at every call and never ended)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import revisit  # noqa: E402
import roads  # noqa: E402


class Feats:
    def __init__(self):
        self.ids = ["a"]

    def __len__(self):
        return 1


class ShortSpecsTest(unittest.TestCase):
    def setUp(self):
        self.made = 0
        self.short = True
        self.until = None

        def make(feats, urban_fn, left_hand, towns=None):
            self.made += 1
            if self.short:
                revisit.fault()
            if self.until is not None:
                revisit.expires(self.until)
            return [self.made]

        for name, new in (("_road_specs", make), ("_fact_cell", lambda st: None),
                          ("_facts_load", lambda *a, **k: None), ("_facts_key", lambda *a, **k: None),
                          ("_specs_from", lambda *a, **k: None)):
            p = mock.patch.object(roads, name, new)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(roads.roadsurf, "layer_tags", lambda feats: ())
        p.start()
        self.addCleanup(p.stop)

    def test_a_few_times_per_build_and_each_read_says_its_faults(self):
        f = Feats()
        with revisit.scope() as whole:
            for i in range(20):
                n0 = revisit.thread_faults()
                with revisit.scope() as part:
                    self.assertEqual(roads.road_specs(f), [min(i + 1, roads.SHORT_SPECS_TRIES)])
                self.assertFalse(part.complete)
                self.assertEqual(part.n, 1)
                self.assertEqual(revisit.thread_faults(), n0 + 1)
        self.assertEqual(self.made, roads.SHORT_SPECS_TRIES)
        self.assertEqual(whole.n, 20)

    def test_a_failure_of_a_moment_is_over_in_the_same_build(self):
        f = Feats()
        with revisit.scope():
            roads.road_specs(f)
            self.short = False
            with revisit.scope() as b:
                self.assertEqual(roads.road_specs(f), [2])
            self.assertTrue(b.complete)
            self.assertEqual(roads.road_specs(f), [2])
        self.assertEqual(self.made, 2)

    def test_the_next_build_asks_again_and_keeps_whole_ones(self):
        f = Feats()
        with revisit.scope():
            roads.road_specs(f)
        self.short = False
        with revisit.scope() as b:
            self.assertEqual(roads.road_specs(f), [2])
        self.assertTrue(b.complete)
        self.assertEqual(roads.road_specs(f), [2])
        self.assertEqual(self.made, 2)

    def test_no_build_open_makes_them_each_time(self):
        f = Feats()
        roads.road_specs(f)
        roads.road_specs(f)
        self.assertEqual(self.made, 2)

    def test_an_expiring_answer_keeps_its_time(self):
        self.short, self.until = False, 5e9
        f = Feats()
        with revisit.scope():
            for _ in range(roads.SHORT_SPECS_TRIES):
                roads.road_specs(f)
            with revisit.scope() as b:
                roads.road_specs(f)
            self.assertEqual(b.until, 5e9)
        self.assertEqual(self.made, roads.SHORT_SPECS_TRIES)


if __name__ == "__main__":
    unittest.main()
