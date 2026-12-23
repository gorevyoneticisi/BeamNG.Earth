"""A shop whose name the console cannot print (Japanese on a Windows code page) is made like any other."""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamedstores  # noqa: E402


class Names(unittest.TestCase):
    def test_names_outside_the_console_s_code_page(self):
        ring = np.array([[139.6380, 35.4437], [139.6382, 35.4437], [139.6382, 35.4439], [139.6380, 35.4439]])
        for name in ("Corner Shop", "横浜中華街", "Şişli Köfte", "Кафе"):
            with tempfile.TemporaryDirectory() as d, \
                    redirect_stdout(io.TextIOWrapper(io.BytesIO(), encoding="cp1252", write_through=True)):
                entry = streamedstores.cached_entry(Path(d), name, ring, 90.0, None, mapped_name=True,
                                                    category="shop")
                self.assertTrue(entry["file"].endswith(".glb"), name)
                self.assertTrue((Path(d) / entry["file"]).stat().st_size > 1000)


if __name__ == "__main__":
    unittest.main()
