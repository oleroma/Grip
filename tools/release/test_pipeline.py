"""Tests of pipeline.py's plain helpers (no Blender): python -m unittest test_pipeline"""
import hashlib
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
        for step in pipeline.ADDONS:
            key = pipeline.built_from(files, step)
            self.assertEqual(pipeline.built_from(dict(files, **{"orca_slicer/GripV/a.stl": "4"}), step), key)
            self.assertNotEqual(pipeline.built_from(dict(files, **{"blender/Grip.blend": "9"}), step), key)
            project = pipeline.built_from(dict(files, **{"orca_slicer/GripV/p.3mf": "9"}), step)
            (self.assertEqual if step == "stls" else self.assertNotEqual)(project, key)

    def test_out_of_date(self):
        files = {"blender/Grip.blend": "1"}
        state = {"files": files, "stls": {}, "3mfs": {}}
        self.assertEqual(pipeline.out_of_date(state, "stls"), ["every scene"])
        state["stls"]["GripV"] = {"files": pipeline.built_from(files, "stls"), "addons": "a"}
        self.assertEqual(pipeline.out_of_date(state, "stls"), [])
        self.assertEqual(pipeline.out_of_date(state, "stls", "b"), ["GripV"])
        state["files"] = {"blender/Grip.blend": "2"}
        self.assertEqual(pipeline.out_of_date(state, "stls"), ["GripV"])

    def test_steps(self):
        self.assertEqual(pipeline.parse_steps(""), ["stls", "3mfs", "zips"])
        self.assertEqual(pipeline.parse_steps("zips, STLs"), ["stls", "zips"])
        self.assertRaises(SystemExit, pipeline.parse_steps, "stl")

    def test_write_list(self):
        self.update()
        self.assertIsNone(pipeline.changed_since(self.copy, "stls"))
        pipeline.write_list(self.copy, "stls")
        self.assertEqual(pipeline.changed_since(self.copy, "stls"), [])
        lines = (self.copy / "build/lists/stls.txt").read_text().splitlines()
        self.assertEqual([line.split("  ")[1] for line in lines], ["orca_slicer/GripV/a.stl", "orca_slicer/GripV/b.stl"])
        self.assertEqual(lines[0].split()[0], hashlib.sha256(b"a1").hexdigest())
        write(self.copy, "orca_slicer/GripV/a.stl", "edited")
        (self.copy / "orca_slicer/GripV/b.stl").unlink()
        write(self.copy, "orca_slicer/GripV/c.stl", "added")
        self.assertEqual(pipeline.changed_since(self.copy, "stls"), ["orca_slicer/GripV/%s.stl" % n for n in "abc"])

    def test_a_step_with_changed_files_runs_again(self):
        self.update()
        self.state["stls"] = {"GripV": {"files": "x", "addons": "y"}}
        pipeline.write_list(self.copy, "stls")
        pipeline.forget_changed(self.copy, self.state, ["stls"])
        self.assertIn("GripV", self.state["stls"])
        write(self.copy, "orca_slicer/GripV/a.stl", "edited")
        pipeline.forget_changed(self.copy, self.state, ["stls"])
        self.assertEqual(self.state["stls"], {})
        self.assertEqual(pipeline.load_state(self.copy)["stls"], {})

    def test_exported_stls_show_as_changes_and_the_next_step_goes_on_once_committed(self):
        write(self.repo, ".gitignore", "build/")
        self.commit("ignore")
        self.copy = self.repo / "build" / "pipeline"
        self.update()
        write(self.copy, "orca_slicer/GripV/a.stl", "exported")
        write(self.copy, "orca_slicer/GripX/new.stl", "exported")
        pipeline.write_list(self.copy, "stls")
        changed = ["orca_slicer/GripV/a.stl", "orca_slicer/GripX/new.stl"]
        self.assertEqual(pipeline.hand_over_stls(self.copy), changed)
        status = pipeline.git_out(self.repo, "status", "--porcelain", "-uall").splitlines()
        self.assertEqual([line.split()[1] for line in status], changed)
        self.assertEqual(pipeline.changed_since(self.copy, "stls"), [])
        self.commit("STLs")
        self.update()
        self.assertEqual(pipeline.changed_since(self.copy, "stls"), [])
        self.assertEqual(pipeline.hand_over_stls(self.copy), [])

    def test_finished_files_go_to_the_repos_build_folder(self):
        copy = self.repo / "build" / "pipeline"
        write(copy, "build/3mf_builds/GripX/GripX_parts.3mf", "new")
        write(self.repo, "build/3mf_builds/GripX/GripX_parts.3mf", "old")
        pipeline.hand_over_3mfs(copy)
        self.assertEqual((self.repo / "build/3mf_builds/GripX/GripX_parts.3mf").read_text(), "new")

        write(self.repo, "build/release/GripX/GripX-a-dev/PRINT_LIST.md", "x")
        write(self.repo, "build/release/GripX/GripX-a-dev.zip", "x")
        kept = write(self.repo, "build/release/GripX/GripX-a-v0.1.0.zip", "x")
        self.assertEqual([line.split("  ")[1] for line in pipeline.file_list(copy, "zips")], ["build/release/GripX/GripX-a-dev.zip"])
        pipeline.remove_dev_zips(self.repo / "build/release")
        self.assertEqual(list((self.repo / "build/release/GripX").iterdir()), [kept])

    def test_addon_behind_github(self):
        clone = Path(self.repo.parent, "clone")
        subprocess.run(["git", "clone", "-q", str(self.repo), str(clone)], check=True)
        self.assertEqual(pipeline.check_addon("combi_export", clone), 0)
        write(self.repo, "new.py", "x")
        self.commit("second")
        self.assertEqual(pipeline.check_addon("combi_export", clone), 1)


if __name__ == "__main__":
    unittest.main()
