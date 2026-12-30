import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import ci_runs


def draft(number, draft=True):
    return {"tag_name": "build/%d" % number, "draft": draft}


def run(number, conclusion="success"):
    return {"run_number": number, "conclusion": conclusion, "head_branch": "b%d" % number}


class Finished(unittest.TestCase):
    def test_a_build_that_is_still_uploading_waits(self):
        self.assertEqual(ci_runs.finished_builds([draft(4), draft(5)], [run(4), run(5, None)]), {4: "b4"})

    def test_checks_and_real_releases_are_no_builds(self):
        releases = [draft(4), draft(6, False), {"tag_name": "gripv-v0.2.0", "draft": True}]
        self.assertEqual(ci_runs.finished_builds(releases, [run(4), run(5), run(6)]), {4: "b4"})


class ToLoad(unittest.TestCase):
    def test_only_the_newest_at_first(self):
        self.assertEqual(ci_runs.to_load({4: "a", 5: "a"}, []), 5)

    def test_only_the_newest_of_those_that_finished_while_the_pc_was_off(self):
        self.assertEqual(ci_runs.to_load({4: "a", 7: "a", 6: "a", 5: "a"}, [3, 5]), 7)

    def test_nothing_new(self):
        self.assertEqual(ci_runs.to_load({4: "a", 5: "a"}, [5]), None)


class ReplaceLatest(unittest.TestCase):
    def test_a_new_build_replaces_the_last_one_and_nothing_else(self):
        with tempfile.TemporaryDirectory() as folder:
            builds = Path(folder)

            def put(name, text):
                (builds / name).parent.mkdir(parents=True, exist_ok=True)
                (builds / name).write_text(text)

            def there():
                return {p.relative_to(builds).as_posix(): p.read_text() for p in builds.rglob("*") if p.suffix != ".json" and p.is_file()}

            put("5/GripV/case/a.stl", "a5")
            put("5/GripV/old/b.stl", "b5")
            ci_runs.replace_latest(builds, 5)
            put("GripV/case/mine.gcode", "mine")
            put("6/GripV/case/a.stl", "a6")
            put("6/.temporary", "")
            ci_runs.replace_latest(builds, 6)
            self.assertEqual(there(), {"5/GripV/case/a.stl": "a5", "5/GripV/old/b.stl": "b5",
                                       "GripV/case/a.stl": "a6", "GripV/case/mine.gcode": "mine"})
            self.assertFalse((builds / "GripV" / "old").exists())
            # Going back to an older build by hand doesn't make Pipe load the newer one again.
            ci_runs.replace_latest(builds, 5)
            self.assertEqual(ci_runs.read_latest(builds)["newest"], 6)


class Marker(unittest.TestCase):
    def test_a_failed_download_is_tried_again_later(self):
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / ".tried-4"
            self.assertFalse(ci_runs.tried_lately(marker))
            marker.touch()
            self.assertTrue(ci_runs.tried_lately(marker))
            old = time.time() - ci_runs.RETRY_SECONDS - 1
            os.utime(marker, (old, old))
            self.assertFalse(ci_runs.tried_lately(marker))


class Message(unittest.TestCase):
    def test_only_the_workflows_own(self):
        github = {"title": "", "message": "Process completed with exit code 1."}
        self.assertEqual(ci_runs.message([github, {"title": "Commit STLs", "message": "2 STLs"}]), "2 STLs")
        self.assertEqual(ci_runs.message([github]), "")


class OpenPr(unittest.TestCase):
    """The PR of build 7, a build of main."""

    def open(self, ahead, there=()):
        calls = []

        def api(path, method="GET", **_):
            calls.append((method, path))
            if "/compare/" in path:
                return ahead
            return {"html_url": "new"} if method == "POST" else list(there)
        return ci_runs.open_pr(SimpleNamespace(api=api), 7), [method for method, _ in calls].count("POST")

    def test_only_for_a_new_branch_with_stls(self):
        self.assertEqual(self.open(None), (None, 0))   # committed to a feature branch: there is no stls-build-7
        self.assertEqual(self.open({"ahead_by": 0}), (None, 0))
        self.assertEqual(self.open({"ahead_by": 1}), ("new", 1))
        self.assertEqual(self.open({"ahead_by": 1}, [{"html_url": "old"}]), ("old", 0))


if __name__ == "__main__":
    unittest.main()
