"""The cheaper ways of the ground photos (2026-12-22) give the bytes of what they replaced: fast.photo_jpeg through
Pillow, genground._cut_squares for the kernel's cut_ground, paintlist.group's wider groups; and a walkway pad of loose
ground, in no photo, asks for none again (earthd.Server.pads_stale)."""
import os
import sys
import types
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import earthd
import fast
import genground
import paintlist
import surface


class PhotoCpu(unittest.TestCase):
    def test_jpeg_bytes(self):
        rng = np.random.default_rng(1)
        y, x = np.mgrid[0:301, 0:417]
        smooth = np.stack([x // 2, y // 2, (x + y) // 3], 2).astype(np.uint8)
        for a in (smooth, smooth[::2, ::-1], rng.integers(0, 256, (37, 21, 3), np.uint8), np.zeros((1, 1, 3), np.uint8)):
            for q, full in ((92, True), (85, False), (100, True)):
                self.assertEqual(bytes(fast.photo_jpeg(a, q, full)),
                                 bytes(fast._ef.photo_jpeg(np.ascontiguousarray(a), q, full)))

    def test_cut_is_the_kernels(self):
        rng = np.random.default_rng(2)
        for k in range(60):
            nx, ny = (int(v) for v in rng.integers(1, 4, 2))
            side, px = int(rng.integers(2, 90)), int(rng.integers(1, 120))
            squares = []
            for _ in range(nx * ny):
                a = rng.integers(0, 256, (side, side, 3), np.uint8)
                b = a.copy()
                if k % 3:
                    b[rng.random((side, side)) < 0.3] = 90
                squares.append((a, b if k % 7 else None))
            args = (squares, nx, ny, side, px, float(rng.uniform(-300, 200)), float(rng.uniform(-300, 300)),
                    float(rng.uniform(1, 500)), -200.0, 250.0, float(rng.choice([1.0, 2.0])))
            want, got = fast._ef.cut_ground(*args), genground._cut_squares(*args)
            np.testing.assert_array_equal(got[0], want[0])
            self.assertEqual(got[1] is None, want[1] is None)
            if want[1] is not None:
                np.testing.assert_array_equal(got[1], want[1])

    def test_group_holds_its_square(self):
        rng = np.random.default_rng(3)
        for _ in range(500):
            x, y, s = rng.uniform(-9000, 9000), rng.uniform(-9000, 9000), rng.uniform(16, 3000)
            w, so, e, n = paintlist.group(x, y, s)
            self.assertTrue(w <= x - 4 and so <= y - 4 and e >= x + s + 4 and n >= y + s + 4)
            self.assertTrue(all(v % 512 == 0 for v in (w, so, e, n)))

    def test_loose_pads_ask_for_no_photo(self):
        def stale(sid):
            s = types.SimpleNamespace(hm={(1, 0.0, 0.0): {}}, hm_stage={}, layout=types.SimpleNamespace(block=1024),
                                      anchors={1: object()}, pads_rebuild=set(), base_stale=set(), near_visual="detail",
                                      _ring_meets=lambda *a: True)
            earthd.Server.pads_stale(s, [(sid, [None])])
            return bool(s.pads_rebuild), bool(s.base_stale)
        self.assertEqual(stale("walk:1"), (True, True))
        self.assertEqual(stale(surface.LOOSE_PADS + "1"), (True, False))
        self.assertEqual(stale(surface.FRONTAGE_PAD_PREFIX + "1"), (True, False))


if __name__ == "__main__":
    unittest.main()
