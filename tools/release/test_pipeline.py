"""Tests of pipeline.py's plain helpers (no Blender): python -m unittest test_pipeline"""
import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pipeline
import rebuild


def write(root, rel, text):
    path = Path(root, rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class Pipeline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name, "repo")
        write(self.repo, ".gitignore", "build/")
        write(self.repo, "blender/Grip.blend", "blend1")
        write(self.repo, "orca_slicer/GripV/a.stl", "a1")
        write(self.repo, "orca_slicer/GripV/b.stl", "b1")
        write(self.repo, "orca_slicer/GripV/p.3mf", "p1")
        self.commit("first", init=True)

    def commit(self, message, init=False):
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
        if init:
            subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        subprocess.run(git + ["add", "-A"], check=True)
        subprocess.run(git + ["commit", "-q", "-m", message], check=True)

    def test_sources_are_the_files_on_the_disk(self):
        first = pipeline.sources(self.repo)
        self.assertEqual(sorted(first), ["blender/Grip.blend", "orca_slicer/GripV/p.3mf"])
        write(self.repo, "blender/Grip.blend", "blend2")
        changed = pipeline.sources(self.repo)
        self.assertNotEqual(changed, first)
        self.commit("second")
        self.assertEqual(pipeline.sources(self.repo), changed)

    def test_only_uncommitted_files_an_earlier_build_made_are_removed(self):
        made = ["orca_slicer/GripV/%s.stl" % n for n in ("a", "renamed", "kept")]
        write(self.repo, made[1], "x")
        write(self.repo, made[2], "x")
        mine = write(self.repo, "orca_slicer/GripV/mine.stl", "x")
        pipeline.remove_stale(self.repo, made, made[2:])
        left = sorted(p.name for p in mine.parent.glob("*.stl"))
        self.assertEqual(left, ["a.stl", "b.stl", "kept.stl", "mine.stl"])

    def test_clear(self):
        old = write(self.repo, "build/3mf_builds/GripV/GripV_parts.3mf", "old")
        self.assertEqual(pipeline.clear([old, self.repo / "missing.3mf"]), [str(old)])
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

    def test_the_words_of_the_command(self):
        for words, steps, names in (([], ["stls", "3mfs", "zips"], []), (["--steps", "3mfs", "=GripV_case"], ["3mfs"], ["=GripV_case"])):
            with mock.patch.object(pipeline, "build") as build, mock.patch("sys.argv", ["pipeline.py", "build", *words]):
                pipeline.main()
            build.assert_called_once_with(steps, names)

    def test_a_stopped_step_and_replaced_files(self):
        self.assertIn("stopped half way", pipeline.check_made(self.repo, "stls"))
        pipeline.write_list(self.repo, "stls")
        self.assertIsNone(pipeline.check_made(self.repo, "stls"))
        lines = pipeline.list_path(self.repo, "stls").read_text().splitlines()
        self.assertEqual(lines[0], hashlib.sha256(b"a1").hexdigest() + "  orca_slicer/GripV/a.stl")
        write(self.repo, "orca_slicer/GripV/a.stl", "replaced by hand")
        write(self.repo, "orca_slicer/GripV/c.stl", "added")
        self.assertEqual(pipeline.changed_since(self.repo, "stls"), ["orca_slicer/GripV/a.stl"])
        self.assertIsNone(pipeline.check_made(self.repo, "stls"))
        (self.repo / "orca_slicer/GripV/b.stl").unlink()
        self.assertIn("missing", pipeline.check_made(self.repo, "stls"))

    def export(self, state, scenes, again, fail=()):
        """make_stls with a stand-in for the export. Returns the scenes it exported."""
        done = []

        def export_scene(_rebuild, _bpy, scene, _words, repo, _state):
            done.append(scene.name)
            if scene.name in fail:
                raise SystemExit("stopped")
            write(repo, "orca_slicer/%s/a.stl" % scene.name, "exported")

        with mock.patch.multiple(pipeline, export_scene=export_scene, count_files=lambda *_: 1):
            try:
                pipeline.make_stls(rebuild, None, scenes, [], self.repo, state, "now", again)
            except SystemExit:
                pass
        return done

    def test_export_runs_again_only_for_what_needs_it(self):
        scenes, state = [SimpleNamespace(name="GripV"), SimpleNamespace(name="GripX")], pipeline.load_state(self.repo)
        self.assertEqual(self.export(state, scenes, False, fail=["GripX"]), ["GripV", "GripX"])
        self.assertIsNone(pipeline.changed_since(self.repo, "stls"))
        self.assertEqual(self.export(state, scenes, False), ["GripX"])
        self.assertEqual(self.export(state, scenes, True), [])
        stl = write(self.repo, "orca_slicer/GripV/a.stl", "replaced by hand")
        self.assertEqual(self.export(state, scenes, False), [])
        self.assertEqual(stl.read_text(), "replaced by hand")
        self.assertEqual(self.export(state, scenes, True), ["GripV", "GripX"])
        stl.unlink()
        self.assertEqual(self.export(state, scenes, False), ["GripV", "GripX"])

    def test_words_skip_a_scene_without_such_a_part(self):
        scenes, state, done = [SimpleNamespace(name="GripV"), SimpleNamespace(name="GripX")], pipeline.load_state(self.repo), []
        state["stls"] = {"GripV": "now", "GripX": "now"}
        def check_words(_scenes, words):
            if words == ["nothing"]:
                raise SystemExit("matches: nothing")
        with mock.patch.object(rebuild, "check_words", check_words), \
                mock.patch.multiple(pipeline, export_scene=lambda _r, _b, scene, *_: done.append(scene.name),
                                 count_files=lambda _r, scene, words: int(scene.name == "GripV" and words == ["middle"])):
            pipeline.make_stls(rebuild, None, scenes, ["middle"], self.repo, state, "now", True)
            self.assertEqual((done, state["stls"]), (["GripV"], {"GripX": "now"}))
            with self.assertRaisesRegex(SystemExit, "matches: nothing"):
                pipeline.make_stls(rebuild, None, scenes, ["nothing"], self.repo, state, "now", True)

    def test_named_3mfs(self):
        write(self.repo, "build/3mf_builds/GripV_parts.3mf", "old")
        project = SimpleNamespace(name="case", use=True)
        scenes, built = [SimpleNamespace(name="GripV", orca_reload=SimpleNamespace(projects=[project]))], []
        def build_projects(_rebuild, _bpy, _scene, _part, wanted):
            built.extend(wanted)
            write(self.repo, "build/3mf_builds/GripV_case.3mf", "new")
        with mock.patch.multiple(pipeline, build_projects=build_projects,
                                 project_files=lambda *_: [self.repo / "build/3mf_builds/GripV_case.3mf"]):
            pipeline.make_named_3mfs(rebuild, None, scenes, ["gripv_CASE"], self.repo)
            self.assertEqual(built, ["case"])
            self.assertEqual(pipeline.changed_since(self.repo, "3mfs"), [])   # the list has the older one too
            self.assertEqual(len(pipeline.list_path(self.repo, "3mfs").read_text().splitlines()), 2)
            with self.assertRaisesRegex(SystemExit, "in its name: hollow"):
                pipeline.make_named_3mfs(rebuild, None, scenes, ["hollow"], self.repo)

    def test_3mfs_with_older_stls(self):
        stl = self.repo / "orca_slicer/GripV/a.stl"
        write(self.repo, "build/3mf_builds/GripV/GripV_a.3mf", "x")
        record = {rebuild.key(str(stl)): rebuild.file_hash(str(stl))}
        rebuild.save_record(str(self.repo / "build/3mf_builds" / rebuild.RECORD), {
            "GripV_a.3mf": {"stls": record, "settings": "s"}, "gone.3mf": {"stls": {"x": "y"}, "settings": "s"}})
        self.assertEqual(pipeline.stale_projects(self.repo), [])
        stl.write_text("replaced by hand")
        self.assertEqual(pipeline.stale_projects(self.repo), ["GripV_a.3mf"])

    def test_dev_zips(self):
        write(self.repo, "build/release/GripX/GripX-a-dev/PRINT_LIST.md", "x")
        dev = write(self.repo, "build/release/GripX/GripX-a-dev.zip", "x")
        kept = write(self.repo, "build/release/GripX/GripX-a-v0.1.0.zip", "x")
        self.assertEqual(pipeline.step_files(self.repo, "zips"), [dev])
        pipeline.remove_dev_zips(self.repo / "build/release")
        self.assertEqual(list(kept.parent.iterdir()), [kept])

    def test_addon_behind_github(self):
        clone = Path(self.repo.parent, "clone")
        subprocess.run(["git", "clone", "-q", str(self.repo), str(clone)], check=True)
        self.assertEqual(pipeline.check_addon("combi_export", clone), 0)
        write(self.repo, "new.py", "x")
        self.commit("second")
        self.assertEqual(pipeline.check_addon("combi_export", clone), 1)

    def test_addon_in_the_repo_itself(self):
        write(self.repo, "extensions/combi_export/__init__.py", "x")
        self.commit("add-on copy")
        clone = Path(self.repo.parent, "clone")
        subprocess.run(["git", "clone", "-q", str(self.repo), str(clone)], check=True)
        write(self.repo, "new.py", "x")
        self.commit("pushed while the build runs")
        self.assertEqual(pipeline.check_addon("combi_export", clone / "extensions" / "combi_export", clone), 0)

    def test_addon_left_on_a_merged_branch(self):
        here, clone = ["git", "-C", str(self.repo)], Path(self.repo.parent, "clone")
        main = subprocess.run(here + ["branch", "--show-current"], capture_output=True, text=True, check=True).stdout.strip()
        subprocess.run(here + ["switch", "-q", "-c", "feature"], check=True)
        write(self.repo, "feature.py", "x")
        self.commit("feature")
        subprocess.run(["git", "clone", "-q", str(self.repo), str(clone)], check=True)
        subprocess.run(["git", "-C", str(clone), "remote", "set-head", "origin", main], check=True)
        subprocess.run(here + ["switch", "-q", main], check=True)
        write(self.repo, "other.py", "x")
        self.commit("main goes on")
        self.assertEqual(pipeline.check_addon("combi_export", clone), 0)  # not merged yet: fine to build with
        subprocess.run(here + ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                               "merge", "-q", "--no-edit", "feature"], check=True)
        self.assertEqual(pipeline.check_addon("combi_export", clone), 2)


if __name__ == "__main__":
    unittest.main()
