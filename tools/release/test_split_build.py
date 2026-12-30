"""Tests of split_build.py's plain helpers (no Blender): python -m unittest test_split_build"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import pipeline
import rebuild
import split_build

STLS = {"GripV": ["orca_slicer/GripV/a.stl", "orca_slicer/GripV/b.stl"], "GripX": ["orca_slicer/GripD/c.stl"]}


class Split(unittest.TestCase):
    def test_seconds_of_new_files_come_from_their_size(self):
        sizes = {"a": 10, "b": 30, "new": 20, "nowhere": None}
        self.assertEqual(split_build.expected(sizes, {"a": 5, "b": 15, "gone": 99}), {"a": 5, "b": 15, "new": 10, "nowhere": 10})
        self.assertEqual(split_build.expected({"a": 10, "b": 30}, {}), {"a": 10, "b": 30})

    def test_every_file_goes_to_one_machine_and_the_loads_are_even(self):
        seconds = {"case%02d" % n: 40 + n for n in range(48)} | {"button%02d" % n: 0.3 for n in range(60)}
        cases, buttons = [f for f in seconds if f[0] == "c"], [f for f in seconds if f[0] == "b"]
        shares = split_build.split([cases, buttons], seconds, 20)
        self.assertEqual(sorted(f for share in shares for f in share), sorted(seconds))
        loads = [sum(seconds[f] for f in share) for share in shares]
        self.assertLess(max(loads), 1.4 * sum(loads) / 20)
        self.assertEqual(sum(any(f in share for f in buttons) for share in shares), 1)   # they stay together
        self.assertEqual(shares, split_build.split([cases, buttons], dict(reversed(seconds.items())), 20))

    def test_more_machines_than_files(self):
        self.assertEqual(split_build.split([["a"], ["b"]], {"a": 1, "b": 2}, 3), [["b"], ["a"], []])


class Join(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        self.write("blender/Grip.blend", "blend")
        git = ["git", "-C", temp.name, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "first"]):
            subprocess.run(git + args, check=True)

    def write(self, rel, text):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def share(self, step, number, every, files, **more):
        """What one of two machines does, and the copy of its folder over the repo."""
        for rel in files:
            self.write(rel, "made")
        split_build.save_share(self.repo, step, number, {"machines": 2, "every": every, "seconds": dict.fromkeys(files, 1.5),
                                                         "todo": sorted(sum(every.values(), [])), "words": [],
                                                         "records": {}, "addons": "x", **more})
        self.assertFalse(any((self.repo / rel).exists() for rel in files))
        shutil.copytree(self.repo / split_build.SHARE, self.repo, dirs_exist_ok=True)

    def test_the_joined_shares_are_a_finished_step(self):
        self.share("stls", 1, STLS, STLS["GripV"][:1])
        self.share("stls", 2, STLS, STLS["GripV"][1:] + STLS["GripX"])
        split_build.join(self.repo, "stls")
        state = pipeline.load_state(self.repo)
        self.assertEqual(state["made"], STLS)
        self.assertEqual(pipeline.out_of_date(state, "stls", "x"), [])
        self.assertEqual(pipeline.changed_since(self.repo, "stls"), [])
        self.assertEqual(split_build.load_times(self.repo)["stls"], dict.fromkeys(sum(STLS.values(), []), 1.5))

    def test_a_missing_share_or_file_stops_it(self):
        self.share("stls", 1, STLS, STLS["GripV"])
        with self.assertRaisesRegex(SystemExit, "Only 1 machines"):
            split_build.join(self.repo, "stls")
        self.share("stls", 2, STLS, [])
        with self.assertRaisesRegex(SystemExit, "by no machine.*c.stl"):
            split_build.join(self.repo, "stls")
        self.share("stls", 2, STLS, STLS["GripX"])
        (self.repo / STLS["GripX"][0]).write_text("version https://git-lfs.github.com/spec/v1\noid x\nsize 5\n")
        with self.assertRaisesRegex(SystemExit, "are missing.*c.stl"):
            split_build.join(self.repo, "stls")

    def test_the_records_of_the_3mfs_are_put_together(self):
        folder = "build/3mf_builds/GripV/"
        record, every = folder + rebuild.RECORD, {"GripV": [folder + "a.3mf", folder + "b.3mf"]}
        self.share("3mfs", 1, every, every["GripV"][:1], records={record: {"a.3mf": {"settings": "1"}}})
        self.share("3mfs", 2, every, every["GripV"][1:], records={record: {"b.3mf": {"settings": "2"}}})
        split_build.join(self.repo, "3mfs")
        self.assertEqual(json.loads((self.repo / record).read_text()), {"a.3mf": {"settings": "1"}, "b.3mf": {"settings": "2"}})
        self.assertEqual(pipeline.load_state(self.repo)["made"], {"3mfs": every["GripV"]})

    def test_a_build_of_some_parts_keeps_the_rest_of_the_earlier_one(self):
        folder, picked = "build/3mf_builds/GripV/", STLS["GripV"][:1]
        record, projects = folder + rebuild.RECORD, {"GripV": [folder + "a.3mf", folder + "b.3mf"]}
        for rel in sum([*STLS.values(), *projects.values()], []):
            self.write(rel, "earlier")
        self.write(record, json.dumps({"a.3mf": {"settings": "old"}, "b.3mf": {"settings": "old"}}))
        self.write(split_build.TIMES, json.dumps({"stls": dict.fromkeys(sum(STLS.values(), []), 9), "3mfs": {}}))
        pipeline.save_state(self.repo, {"made": {**STLS, "3mfs": projects["GripV"]}, "stls": {}})
        self.share("stls", 1, {"GripV": picked}, picked, words=["a"])
        self.share("stls", 2, {"GripV": picked}, [], words=["a"])
        split_build.join(self.repo, "stls")
        self.share("3mfs", 1, projects, [], words=["a"], todo=projects["GripV"][:1])
        self.share("3mfs", 2, projects, projects["GripV"][:1], words=["a"], todo=projects["GripV"][:1],
                   records={record: {"a.3mf": {"settings": "new"}}})
        split_build.join(self.repo, "3mfs")
        self.assertEqual(pipeline.load_state(self.repo)["made"], {**STLS, "3mfs": projects["GripV"]})
        texts = {rel: (self.repo / rel).read_text() for rel in [*STLS["GripV"], *projects["GripV"]]}
        self.assertEqual(list(texts.values()), ["made", "earlier", "made", "earlier"])
        self.assertEqual(json.loads((self.repo / record).read_text()),
                         {"a.3mf": {"settings": "new"}, "b.3mf": {"settings": "old"}})
        self.assertEqual(split_build.load_times(self.repo)["stls"], {STLS["GripV"][0]: 1.5, STLS["GripV"][1]: 9,
                                                                     STLS["GripX"][0]: 9})


if __name__ == "__main__":
    unittest.main()
