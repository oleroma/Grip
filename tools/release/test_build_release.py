import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout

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
    "parts/bumpers/press_default/L1_PD.stl",
    "parts/bumpers/press_tight/L1_PT.stl",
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
        with open(os.path.join(scene, br.CONFIG), "w") as f:
            json.dump(CONFIG, f)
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

    def test_files_by_name(self):
        paths = br.layout(self.rels()["GripV-hollow-dpad_stick-cap_knob"])
        self.assertEqual(sorted(paths.values()), sorted([
            "case_hollow/case_bottom_hollow.stl",
            "case_hollow/case_middle_plate.stl",
            "case_hollow/case_top_hollow_dpad_stick_cap_knob.stl",
            "parts/buttons/default/button_D.stl",
            "parts/buttons/default/cap_default/circle_D_CD.stl",
            "parts/bumpers/press_default/L1_PD.stl",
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
        with open(os.path.join(scene, br.CONFIG), "w") as f:
            json.dump(dict(CONFIG, dpad=["", "dpad_stick"]), f)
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
        with open(os.path.join(self.repo, br.ROOT, "GripV", br.CONFIG), "w") as f:
            json.dump(dict(CONFIG, only={"stick_*": ["nope.stl"]}), f)
        with self.assertRaises(br.BuildError):
            br.load_scenes(self.repo)

    def test_build(self):
        out = os.path.join(self.repo, "build", "release")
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


if __name__ == "__main__":
    unittest.main()
