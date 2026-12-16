"""Tests of rebuild.py's plain helpers (no Blender): python -m unittest test_rebuild"""
import os
import tempfile
import unittest

import rebuild


class Rebuild(unittest.TestCase):
    def test_matches(self):
        self.assertTrue(rebuild.matches(["case_top"], []))
        self.assertTrue(rebuild.matches(["Case_Top"], ["case"]))
        self.assertTrue(rebuild.matches(["L1", "bumper_L1"], ["bumper", "case"]))
        self.assertFalse(rebuild.matches(["button_A", ""], ["case"]))
        self.assertTrue(rebuild.matches(["cap"], ["=cap"]))
        self.assertTrue(rebuild.matches(["Cap", "cap_file"], ["=CAP"]))
        self.assertFalse(rebuild.matches(["abxy cap up"], ["=cap"]))

    def test_needs_build(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a.stl"), os.path.join(d, "b.stl")
            for p, text in ((a, b"a"), (b, b"b")):
                with open(p, "wb") as f:
                    f.write(text)
            stls = {a: rebuild.file_hash(a), b: rebuild.file_hash(b)}
            rec = {rebuild.key(p): h for p, h in stls.items()}
            self.assertEqual(rebuild.needs_build(stls, rec, True), (False, "unchanged"))
            self.assertTrue(rebuild.needs_build(stls, rec, False)[0])
            self.assertTrue(rebuild.needs_build(stls, None, True)[0])
            with open(b, "wb") as f:
                f.write(b"B")
            stls[b] = rebuild.file_hash(b)
            self.assertEqual(rebuild.needs_build(stls, rec, True), (True, "changed: b.stl"))
            del stls[b]
            self.assertTrue(rebuild.needs_build(stls, rec, True)[0])

    def test_stale_bakes(self):
        before = {"V-a": {"x": "1"}, "V-b": {"x": "2"}}
        after = {"V-a": {"x": "1"}, "V-b": {"x": "3"}, "V-c": {"y": "1"}}
        self.assertEqual(rebuild.stale_bakes(before, after, {}), ["V-b", "V-c"])
        self.assertEqual(rebuild.stale_bakes(before, after, {"V-a": {"x": "0"}, "V-c": {"y": "1"}}),
                         ["V-a", "V-b"])
        self.assertEqual(rebuild.stale_bakes(after, after, {"V-a": {}}), ["V-a"])

    def test_record_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x", rebuild.RECORD)
            self.assertEqual(rebuild.load_record(path), {})
            rebuild.save_record(path, {"P": {"k": "h"}})
            self.assertEqual(rebuild.load_record(path), {"P": {"k": "h"}})


if __name__ == "__main__":
    unittest.main()
