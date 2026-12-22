"""Tests of pipeline.py's plain helpers (no Blender): python -m unittest test_pipeline"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import pipeline


def write(root, rel, text):
    path = Path(root, rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class Pipeline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo, self.copy = Path(temp.name, "repo"), Path(temp.name, "copy")
        write(self.repo, "orca_slicer/GripV/a.stl", "a1")
        write(self.repo, "orca_slicer/GripV/b.stl", "b1")
        write(self.repo, "docs/x.md", "not copied")
        self.commit("first", init=True)
        self.state = pipeline.load_state(self.copy)

    def commit(self, message, init=False):
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
        if init:
            subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        subprocess.run(git + ["add", "-A"], check=True)
        subprocess.run(git + ["commit", "-q", "-m", message], check=True)

    def update(self):
        return pipeline.update_copy(self.repo, self.copy, pipeline.tracked(self.repo), self.state)

    def test_copy_takes_only_changed_files(self):
        self.assertEqual(self.update(), 2)
        self.assertFalse((self.copy / "docs").exists())
        self.assertEqual(self.update(), 0)
        write(self.repo, "orca_slicer/GripV/b.stl", "b2")
        self.commit("second")
        self.assertEqual(self.update(), 1)
        self.assertEqual((self.copy / "orca_slicer/GripV/b.stl").read_text(), "b2")

    def test_exported_stl_stays_until_a_new_one_is_committed(self):
        self.update()
        write(self.copy, "orca_slicer/GripV/a.stl", "exported")
        self.assertEqual(self.update(), 0)
        self.assertEqual(pipeline.changed_stls(self.repo, self.copy), ["orca_slicer/GripV/a.stl"])
        write(self.repo, "orca_slicer/GripV/a.stl", "a2")
        self.commit("second")
        self.update()
        self.assertEqual(pipeline.changed_stls(self.repo, self.copy), [])

    def test_deleted_file_leaves_the_copy(self):
        self.update()
        (self.repo / "orca_slicer/GripV/a.stl").unlink()
        self.commit("second")
        self.update()
        self.assertFalse((self.copy / "orca_slicer/GripV/a.stl").exists())

    def test_stale_stls(self):
        self.update()
        old = write(self.copy, "orca_slicer/GripV/renamed.stl", "x")
        os.utime(old, (1000, 1000))
        write(self.copy, "orca_slicer/GripV/new.stl", "x")
        gone = pipeline.remove_stale(self.copy, pipeline.tracked(self.repo), "GripV", 2000)
        self.assertEqual(gone, ["orca_slicer/GripV/renamed.stl"])
        self.assertTrue((self.copy / "orca_slicer/GripV/new.stl").exists())

    def test_clear(self):
        old = write(self.copy, "build/3mf_builds/GripV/GripV_parts.3mf", "old")
        self.assertEqual(pipeline.clear([old, self.copy / "missing.3mf"]), [str(old)])
        self.assertFalse(old.exists())

    def test_built_from(self):
        files = {"blender/Grip.blend": "1", "orca_slicer/GripV/p.3mf": "2", "orca_slicer/GripV/a.stl": "3"}
        key = pipeline.built_from(files, "addons")
        self.assertEqual(pipeline.built_from(dict(files, **{"orca_slicer/GripV/a.stl": "4"}), "addons"), key)
        self.assertNotEqual(pipeline.built_from(dict(files, **{"blender/Grip.blend": "9"}), "addons"), key)
        self.assertNotEqual(pipeline.built_from(dict(files, **{"orca_slicer/GripV/p.3mf": "9"}), "addons"), key)
        self.assertNotEqual(pipeline.built_from(files, "other add-ons"), key)


if __name__ == "__main__":
    unittest.main()
