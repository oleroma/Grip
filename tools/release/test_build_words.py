"""Tests of build_words.py: python -m unittest test_build_words"""
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

import build_words as bw

BRANCH = "refs/heads/x"
PC = None
FORM = Path(__file__).resolve().parents[2] / ".agents" / "build-form.json"


class WordsTest(unittest.TestCase):
    def test_what_goes_together(self):
        for ref, text, steps, names in (
                (PC, "", ("stls", "3mfs"), ()), (PC, "--steps STLs,3mfs,zips case =L1", ("stls", "3mfs", "zips"), ("case", "=L1")),
                (BRANCH, "GripV/L1 --from 7", ("stls", "3mfs"), ("GripV/L1",)), (BRANCH, "--steps 3mfs,zips --version 0.2.0", ("3mfs", "zips"), ()),
                (bw.MAIN, "--steps stls,3mfs,zips,release", bw.CI_STEPS, ()), (bw.MAIN, "--steps release --from 7", ("release",), ())):
            words = bw.read(text.split(), bw.CI_DEFAULT, ref)
            self.assertEqual((words.steps, words.names), (steps, names), text)

    def test_what_does_not_is_one_sentence(self):
        for ref, text, why in (
                (PC, "--steps stls,zips", "gap: take stls,3mfs,zips"), (PC, "--steps zips,release", "in CI, not on the PC"),
                (PC, "--from 7 L1", "only in CI"), (PC, "--steps zips --version patch", "only in CI"),
                (PC, "--steps stl", "no step stl:"), (PC, "--steps ,", "no step"), (PC, "--step stls", "no --step:"),
                (PC, "--steps", "needs a value"), (PC, "--steps --from 7", "needs a value"), (PC, "--steps stls --steps 3mfs", "twice"),
                (BRANCH, "--from newest L1", "the number"), (BRANCH, "--steps zips --version next", "--version takes"),
                (BRANCH, "--version patch", "zips step"), (BRANCH, "--from 7", "nothing comes from build 7"),
                (BRANCH, "--steps release --from 7", "only from main"), (bw.MAIN, "--steps zips,release --from 7 GripV/", "only some names"),
                (bw.MAIN, "--steps release", "needs --from")):
            with self.assertRaises(SystemExit) as stopped:
                bw.read(text.split(), bw.CI_DEFAULT, ref)
            self.assertIn(why, str(stopped.exception))
            self.assertNotIn("\n", str(stopped.exception))

    def outputs(self, args):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp, "out")
            with mock.patch.dict(os.environ, {"ARGS": args, "GITHUB_REF": BRANCH, "GITHUB_OUTPUT": str(out)}), redirect_stdout(StringIO()):
                bw.main()
            return out.read_text().splitlines()

    def test_the_workflow(self):
        self.assertEqual(self.outputs(""), ["first=stls", "last=3mfs", "names=", "from=", "version=current"])
        self.assertEqual(self.outputs("--steps zips --from 37 --version patch =GripV-hollow\nfirst=release"),
                         ["first=zips", "last=zips", "names==GripV-hollow first=release", "from=37", "version=patch"])
        with self.assertRaisesRegex(SystemExit, "^::error title=Build::A release"):
            self.outputs("--steps release")

    def test_pipes_form_offers_what_the_words_take(self):
        steps, source, version, names = json.loads(FORM.read_text(encoding="utf-8"))["fields"]
        self.assertEqual(tuple(option["value"] for option in steps["options"]), bw.CI_STEPS)
        self.assertEqual(tuple(steps["default"]), bw.CI_DEFAULT)
        for option in version["options"]:
            words = [steps["flag"], "zips", source["flag"], "7", version["flag"], option["value"]]
            self.assertEqual(bw.read(words, bw.CI_DEFAULT, BRANCH).version, option["value"])
        self.assertEqual((names["type"], names["of"]), ("names", steps["id"]))


if __name__ == "__main__":
    unittest.main()
