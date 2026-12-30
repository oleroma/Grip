import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_release as br  # noqa: E402

POINTER = b"version https://git-lfs.github.com/spec/v1\noid sha256:" + b"0" * 64 + b"\nsize 1\n"

FILES = [
    "case_standard/case_bottom_standard.stl",
    "case_standard/case_top_standard_dpad_buttons_cap_knob.stl",
    "case_standard/case_top_standard_dpad_stick_cap_knob.stl",
    "case_hollow/case_bottom_hollow.stl",
    "case_hollow/case_middle_plate.stl",
    "case_hollow/case_top_hollow_dpad_buttons_cap_knob.stl",
    "case_hollow/case_top_hollow_dpad_stick_cap_knob.stl",
    "parts/buttons/default/button_D.stl",
    "parts/buttons/loose/button_L.stl",
    "parts/buttons/default/cap_default/circle_D_CD.stl",
    "parts/buttons/default/cap_loose/circle_D_CL.stl",
    "parts/bumpers/press_default/stem_default/L1_PD_SD.stl",
    "parts/bumpers/press_tight/stem_loose/L1_PT_SL.stl",
    "parts/dpad_stick/rocker.stl",
    "parts/cap_knob/cap_knob.stl",
    "parts/sticks/a/stick_a.stl",
    "parts/sticks/b/stick_b.stl",
    "3mf_builds/GripV_case_standard_dpad_stick_cap_knob.3mf",  # in the scene folder: not taken
    "GripV_old.3mf",
]

# In build/3mf_builds/ (any subfolder), picked by the scene name in front.
PROJECT_FILES = [
    "GripV_case_hollow_dpad_stick_cap_knob.3mf",
    "GripV/GripV_parts_dpad_stick_cap_knob.3mf",
    "GripV_parts_dpad_buttons_cap_knob.3mf",
    "GripX_parts_cap_knob.3mf",
]

CONFIG = {
    "body": ["standard", "hollow"],
    "dpad": ["dpad_buttons", "dpad_stick"],
    "cap": ["cap_knob"],
    "only": {"stick_*": ["stick_a.stl"]},
}


def write_config(repo, config):
    """Write GripV's variants file and release.json from {group: [words], only/skip/drop: ...}."""
    rules = {k: v for k, v in config.items() if k in br.RULES}
    groups = {k: {w: {} for w in v} for k, v in config.items() if k not in rules}
    os.makedirs(os.path.join(repo, br.VARIANTS), exist_ok=True)
    with open(br.config_path(repo, "GripV"), "w") as f:
        json.dump({br.GROUPS: groups}, f)
    with open(os.path.join(repo, br.ROOT, "GripV", br.CONFIG), "w") as f:
        json.dump(rules, f)


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp()
        scene = os.path.join(self.repo, br.ROOT, "GripV")
        for rel in FILES:
            path = os.path.join(scene, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(("model " + rel).encode())
        for rel in PROJECT_FILES:
            path = os.path.join(self.repo, *br.PROJECTS.split("/"), *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(("project " + rel).encode())
        write_config(self.repo, CONFIG)
        with open(os.path.join(self.repo, br.LICENSE), "w") as f:
            f.write("license")

    def tearDown(self):
        shutil.rmtree(self.repo)

    def rels(self):
        return {r.id: r for r in br.releases(br.load_scenes(self.repo))}

    def test_combinations(self):
        self.assertEqual(sorted(self.rels()), sorted([
            "GripV-standard-dpad_buttons-cap_knob", "GripV-standard-dpad_stick-cap_knob",
            "GripV-hollow-dpad_buttons-cap_knob", "GripV-hollow-dpad_stick-cap_knob"]))

    def test_grid_folder(self):
        self.assertEqual(br.zip_path("3mf_builds/GripX_triggers_short_tol_grid.3mf"),
                         "tolerance_grids/GripX_triggers_short_tol_grid.3mf")
        self.assertEqual(br.zip_path("3mf_builds/GripV_bumpers_tol_grid.3mf"), "tolerance_grids/GripV_bumpers_tol_grid.3mf")
        self.assertEqual(br.zip_path("3mf_builds/GripV_parts_cap_knob.3mf"), "GripV_parts_cap_knob.3mf")
        self.assertEqual(br.zip_path("parts/buttons/default/button_D.stl"), "parts/buttons/default/button_D.stl")

    def test_files_by_name(self):
        paths = br.layout(self.rels()["GripV-hollow-dpad_stick-cap_knob"])
        self.assertEqual(sorted(paths.values()), sorted([
            "case_hollow/case_bottom_hollow.stl",
            "case_hollow/case_middle_plate.stl",
            "case_hollow/case_top_hollow_dpad_stick_cap_knob.stl",
            "parts/buttons/default/button_D.stl",
            "parts/buttons/loose/button_L.stl",
            "parts/buttons/default/cap_default/circle_D_CD.stl",
            "parts/buttons/default/cap_loose/circle_D_CL.stl",
            "parts/bumpers/press_default/stem_default/L1_PD_SD.stl",
            "parts/bumpers/press_tight/stem_loose/L1_PT_SL.stl",
            "parts/dpad_stick/rocker.stl",
            "parts/cap_knob/cap_knob.stl",
            "parts/sticks/a/stick_a.stl",
            "GripV_case_hollow_dpad_stick_cap_knob.3mf",
            "GripV_parts_dpad_stick_cap_knob.3mf",
        ]))

    def test_longer_word_wins(self):
        self.assertEqual(br.words_in("parts/dpad_stick/x.stl", ["dpad", "dpad_stick"]), ["dpad_stick"])
        self.assertEqual(br.words_in("a/capacitive_knob.stl", ["cap_knob"]), [])

    def test_plain_choice(self):
        scene = os.path.join(self.repo, br.ROOT, "GripV")
        with open(os.path.join(scene, "case_hollow", "case_top_hollow_cap_knob.stl"), "w") as f:
            f.write("x")
        with open(os.path.join(self.repo, *br.PROJECTS.split("/"), "GripV_parts_cap_knob.3mf"), "w") as f:
            f.write("x")
        write_config(self.repo, dict(CONFIG, dpad=["", "dpad_stick"]))
        rels = self.rels()
        self.assertIn("GripV-hollow-cap_knob", rels)
        plain = rels["GripV-hollow-cap_knob"].files
        stick = rels["GripV-hollow-dpad_stick-cap_knob"].files
        self.assertIn("case_hollow/case_top_hollow_cap_knob.stl", plain)
        self.assertNotIn("case_hollow/case_top_hollow_cap_knob.stl", stick)
        self.assertNotIn("3mf_builds/GripV_parts_cap_knob.3mf", stick)
        self.assertIn("3mf_builds/GripV_parts_cap_knob.3mf", plain)
        self.assertNotIn("parts/dpad_stick/rocker.stl", plain)
        self.assertIn("parts/buttons/default/button_D.stl", stick)
        self.assertIn("parts/buttons/default/button_D.stl", plain)

    def test_check(self):
        code, text = br.check(self.repo)
        self.assertEqual(code, br.EXIT_OK, text)

    def test_only_names_missing_file(self):
        write_config(self.repo, dict(CONFIG, only={"stick_*": ["nope.stl"]}))
        with self.assertRaises(br.BuildError):
            br.load_scenes(self.repo)

    def test_skip(self):
        write_config(self.repo, dict(CONFIG, skip=[["hollow"], ["standard", "dpad_stick"]]))
        self.assertEqual(sorted(self.rels()), ["GripV-standard-dpad_buttons-cap_knob"])

    def test_drop(self):
        scene = os.path.join(self.repo, br.ROOT, "GripV")
        for rel in ("parts/buttons/default/cap_default/dpad_D_CD.stl", "parts/dpad_stick/dpad_stick_cap.stl"):
            with open(os.path.join(scene, *rel.split("/")), "w") as f:
                f.write("x")
        write_config(self.repo, dict(CONFIG, drop={"dpad_stick": ["dpad_*"]}))
        rels = self.rels()
        stick = rels["GripV-hollow-dpad_stick-cap_knob"].files
        buttons = rels["GripV-hollow-dpad_buttons-cap_knob"].files
        self.assertNotIn("parts/buttons/default/cap_default/dpad_D_CD.stl", stick)
        self.assertIn("parts/dpad_stick/dpad_stick_cap.stl", stick)
        self.assertIn("parts/buttons/default/cap_default/circle_D_CD.stl", stick)
        self.assertIn("parts/buttons/default/cap_default/dpad_D_CD.stl", buttons)

    def test_belongs(self):
        scene = os.path.join(self.repo, br.ROOT, "GripV")
        with open(os.path.join(scene, "parts", "bumpers", "L1_stock.stl"), "w") as f:
            f.write("x")
        write_config(self.repo, dict(CONFIG, belongs={"dpad_stick": ["l1_stock.stl"]}))
        rels = self.rels()
        self.assertIn("parts/bumpers/L1_stock.stl", rels["GripV-hollow-dpad_stick-cap_knob"].files)
        self.assertNotIn("parts/bumpers/L1_stock.stl", rels["GripV-hollow-dpad_buttons-cap_knob"].files)

    def test_belongs_unknown_word(self):
        write_config(self.repo, dict(CONFIG, belongs={"nope": ["x*"]}))
        with self.assertRaises(br.BuildError):
            br.load_scenes(self.repo)

    def test_drop_unknown_word(self):
        write_config(self.repo, dict(CONFIG, drop={"nope": ["x*"]}))
        with self.assertRaises(br.BuildError):
            br.load_scenes(self.repo)

    def test_skip_unknown_word(self):
        write_config(self.repo, dict(CONFIG, skip=[["nope"]]))
        with self.assertRaises(br.BuildError):
            br.load_scenes(self.repo)

    def test_build(self):
        out = os.path.join(self.repo, "build", "release", "GripV")
        with redirect_stdout(io.StringIO()):
            code = br.main(["--repo", self.repo, "--release", "GripV-standard-dpad_buttons-cap_knob"])
        self.assertEqual(code, br.EXIT_OK)
        with zipfile.ZipFile(os.path.join(out, "GripV-standard-dpad_buttons-cap_knob.zip")) as z:
            names = z.namelist()
        top = "GripV-standard-dpad_buttons-cap_knob/"
        self.assertIn(top + "PRINT_LIST.md", names)
        self.assertIn(top + "case_standard/case_top_standard_dpad_buttons_cap_knob.stl", names)
        self.assertNotIn(top + "parts/dpad_stick/rocker.stl", names)
        self.assertIn(top + "GripV_parts_dpad_buttons_cap_knob.3mf", names)

    def test_build_refuses_pointers(self):
        path = os.path.join(self.repo, br.ROOT, "GripV", "parts", "dpad_stick", "rocker.stl")
        with open(path, "wb") as f:
            f.write(POINTER)
        with redirect_stdout(io.StringIO()):
            code = br.main(["--repo", self.repo, "--release", "GripV-hollow-dpad_stick-cap_knob"])
        self.assertEqual(code, br.EXIT_ERROR)


    def test_next_version(self):
        tags = {"gripv-v0.1.0", "gripv-v0.1.2", "gripx-v1.0.0", "v9.9.9"}
        self.assertEqual(br.next_version("GripV", "patch", tags), (0, 1, 3))
        self.assertEqual(br.next_version("GripV", "minor", tags), (0, 2, 0))
        self.assertEqual(br.next_version("GripV", "major", tags), (1, 0, 0))
        self.assertEqual(br.next_version("GripD", "minor", tags), (0, 1, 0))
        self.assertEqual(br.next_version("GripD", "current", tags), (0, 1, 0))  # never published
        self.assertEqual(br.next_version("GripV", "0.5.1", tags), (0, 5, 1))
        self.assertTrue(br.is_version("minor") and br.is_version("v1.2.3") and not br.is_version("GripV"))

    def test_publish(self):
        out = os.path.join(self.repo, "build", "release")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(br.main(["--repo", self.repo, "--out", out, "GripV", "0.2.0"]), br.EXIT_OK)
        self.assertIn("GripV-hollow-dpad_stick-cap_knob-v0.2.0.zip", os.listdir(os.path.join(out, "GripV")))
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            class R:
                stdout = {"ls-remote": "abc\trefs/tags/gripv-v0.1.0\n", "rev-parse": "abc123\n",
                          "branch": "  origin/main\n"}.get(cmd[3] if cmd[0] == "git" else "", "")
            return R()
        scenes = br.load_scenes(self.repo)
        rels = br.releases(scenes)
        with redirect_stdout(io.StringIO()):
            br.publish(self.repo, scenes, rels, {"GripV": (0, 2, 0)}, out, run=run)
        gh = calls[-1]
        self.assertEqual(gh[:4], ["gh", "release", "create", "gripv-v0.2.0"])
        self.assertIn("--prerelease", gh)  # the default
        self.assertEqual(sum(1 for a in gh if a.endswith(".zip")), 4)
        self.assertTrue(gh[-1].endswith("gripv-v0.2.0-SHA256SUMS.txt"))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(br.main(["--repo", self.repo, "--out", out, "GripV", "0.2.1"]), br.EXIT_OK)
            br.publish(self.repo, scenes, rels, {"GripV": (0, 2, 1)}, out, pre=False, run=run)
        self.assertNotIn("--prerelease", calls[-1])  # --regular
        with self.assertRaises(br.BuildError):  # already published
            br.publish(self.repo, scenes, rels, {"GripV": (0, 1, 0)}, out, run=run)
        with self.assertRaises(br.BuildError):  # not built
            br.publish(self.repo, scenes, rels, {"GripV": (0, 3, 0)}, out, run=run)

    def test_publish_refuses_old_zips(self):
        out = os.path.join(self.repo, "build", "release")

        def run(cmd, **kw):
            class R:
                stdout = {"rev-parse": "abc123\n", "branch": "  origin/main\n"}.get(cmd[3] if cmd[0] == "git" else "", "")
            return R()

        def publish():
            scenes = br.load_scenes(self.repo)
            with redirect_stdout(io.StringIO()):
                return br.publish(self.repo, scenes, br.releases(scenes), {"GripV": (0, 2, 0)}, out, run=run)
        with redirect_stdout(io.StringIO()):
            br.main(["--repo", self.repo, "--out", out, "GripV", "0.2.0"])
        self.assertEqual(publish(), br.EXIT_OK)
        stl = os.path.join(self.repo, br.ROOT, "GripV", "parts", "cap_knob", "cap_knob.stl")
        with open(stl, "rb") as f:
            was = f.read()
        with open(stl, "wb") as f:
            f.write(was[::-1])  # the same size
        with self.assertRaisesRegex(br.BuildError, "changed since: parts/cap_knob/cap_knob.stl"):
            publish()
        with open(stl, "wb") as f:
            f.write(was)
        added = os.path.join(os.path.dirname(stl), "added.stl")
        with open(added, "wb") as f:
            f.write(b"x")
        with self.assertRaisesRegex(br.BuildError, "not in it: parts/cap_knob/added.stl"):
            publish()
        os.remove(added)
        builds = os.path.join(self.repo, *br.PROJECTS.split("/"))
        with open(os.path.join(builds, "stl_hashes.json"), "w") as f:
            json.dump({"GripV_parts_dpad_buttons_cap_knob.3mf": {"stls": {stl: "older"}, "settings": "s"}}, f)
        with self.assertRaisesRegex(br.BuildError, "hold older STLs"):
            publish()

    def test_a_build_that_stopped_half_way_is_replaced(self):
        args = ["--repo", self.repo, "GripV", "0.2.0"]
        with redirect_stdout(io.StringIO()):
            with mock.patch.object(br.shutil, "copyfile", side_effect=KeyboardInterrupt):
                self.assertRaises(KeyboardInterrupt, br.main, args)
            self.assertEqual(br.main(args), br.EXIT_OK)

    def test_release_notes(self):
        scenes = br.load_scenes(self.repo)
        rels = br.releases(scenes)
        scene = scenes[0]
        mine = [r for r in rels if r.scene is scene]
        names = ["%s-v0.1.0.zip" % r.id for r in mine]
        text = br.release_notes(scene, mine, names, "gripv-v0.1.0")
        self.assertFalse([l for l in text.splitlines() if l.startswith("# ")])  # GitHub shows the title itself
        self.assertIn("**Beta: not a final release.**", text)
        for n in names:
            self.assertIn('<a href="%s/releases/download/gripv-v0.1.0/%s"><code>%s</code></a>' % (br.REPO_URL, n, n), text)
        self.assertIn("<table>", text)
        self.assertIn("fit-report.yml", text)
        self.assertNotIn("**Beta: not a final release.**", br.release_notes(scene, mine, names, "gripv-v0.1.0", pre=False))

    def test_release_notes_screws(self):
        scene = br.load_scenes(self.repo)[0]
        def notes(body):
            mine = [r for r in br.releases([scene]) if body in r.id]
            return br.release_notes(scene, mine, [r.id for r in mine], "gripv-v0.1.0")
        self.assertIn("4 M2.5 nuts, for the standard case; the hollow one needs none.", notes(""))      # both cases in one release
        self.assertIn("The **hollow** case", notes(""))
        self.assertIn("4 M2.5 nuts.", notes("standard"))
        self.assertNotIn("M2.5", notes("hollow"))

    def test_print_list(self):
        scene = br.load_scenes(self.repo)[0]
        def text(body):
            release = next(r for r in br.releases([scene]) if body in r.id and "dpad_stick" not in r.id)
            return br.print_list(release, br.layout(release))
        self.assertIn("- Case: hollow", text("hollow"))
        self.assertIn("- Capacitive part: knob", text("hollow"))
        self.assertIn("docs/print-guide-gripv-hollow.md", text("hollow"))
        self.assertIn("docs/print-guide-gripv.md", text("standard"))

    def test_publish_replace(self):
        out = os.path.join(self.repo, "build", "release")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(br.main(["--repo", self.repo, "--out", out, "GripV", "0.1.0"]), br.EXIT_OK)
        calls = []
        view = {"isPrerelease": True, "assets": [{"name": "GripV-standard-dpad_stick-cap_knob-v0.1.0.zip"},
                                                 {"name": "GripV-old-v0.1.0.zip"}]}

        def run(cmd, **kw):
            calls.append(cmd)
            class R:
                stdout = (json.dumps(view) if cmd[:3] == ["gh", "release", "view"] else
                          {"ls-remote": "abc\trefs/tags/gripv-v0.1.0\n", "rev-parse": "abc123\n",
                           "branch": "  origin/main\n"}.get(cmd[3] if cmd[0] == "git" else "", ""))
            return R()
        scenes = br.load_scenes(self.repo)
        rels = br.releases(scenes)
        self.assertEqual(br.next_version("GripV", "current", {"gripv-v0.1.0"}), (0, 1, 0))
        with redirect_stdout(io.StringIO()):
            br.publish(self.repo, scenes, rels, {"GripV": (0, 1, 0)}, out, run=run, replace=True)
        upload = [c for c in calls if c[:3] == ["gh", "release", "upload"]]
        self.assertEqual(len(upload), 1)
        self.assertIn("--clobber", upload[0])
        self.assertEqual(sum(1 for a in upload[0] if a.endswith(".zip")), 4)
        deleted = [c[4] for c in calls if c[:3] == ["gh", "release", "delete-asset"]]
        self.assertEqual(deleted, ["GripV-old-v0.1.0.zip"])  # no longer built
        self.assertFalse(any(c[:3] == ["gh", "release", "create"] for c in calls))
        edit = [c for c in calls if c[:3] == ["gh", "release", "edit"]]
        self.assertEqual(len(edit), 1)  # the description is rewritten too
        self.assertIn("--notes-file", edit[0])
        with self.assertRaises(br.BuildError):  # not published
            br.publish(self.repo, scenes, rels, {"GripV": (0, 2, 0)}, out, run=run, replace=True)
        view["isPrerelease"] = False
        with self.assertRaises(br.BuildError):  # regular release
            br.publish(self.repo, scenes, rels, {"GripV": (0, 1, 0)}, out, run=run, replace=True)

if __name__ == "__main__":
    unittest.main()
