import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import ci_runs


def draft(number, draft=True):
    return {"tag_name": "build/%d" % number, "draft": draft}


def run(number, conclusion="success"):
    return {"run_number": number, "conclusion": conclusion, "head_branch": "b%d" % number}


class Hooks(unittest.TestCase):
    def test_they_dont_pass_on_the_standard_input_of_pipe(self):
        # Pipe has no console: with its invalid standard input, Python can't start gh on Windows (WinError 6).
        hooks = Path(__file__).resolve().parents[2] / ".agents" / "hooks"
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            (repo / ".agents" / "hooks").mkdir(parents=True)
            (repo / "tools" / "release").mkdir(parents=True)
            (repo / "tools" / "release" / "ci_runs.py").write_text("import sys; print(repr(sys.stdin.read()))")
            for hook in ("load-ci-builds", "commit-stls"):
                shutil.copy(hooks / hook, repo / ".agents" / "hooks" / hook)
                r = subprocess.run([os.environ.get("PIPE_BASH") or "bash", ".agents/hooks/" + hook, "5"], cwd=repo,
                                   input="from Pipe", capture_output=True, text=True)
                self.assertEqual(r.stdout.strip(), "''", hook + r.stderr)


class Finished(unittest.TestCase):
    def test_a_build_that_is_still_uploading_waits(self):
        self.assertEqual(ci_runs.finished_builds([draft(4), draft(5)], [run(4), run(5, None)]), {4: "b4"})

    def test_checks_and_real_releases_are_no_builds(self):
        releases = [draft(4), draft(6, False), {"tag_name": "gripv-v0.2.0", "draft": True}]
        self.assertEqual(ci_runs.finished_builds(releases, [run(4), run(5), run(6)]), {4: "b4"})


class ToLoad(unittest.TestCase):
    def test_only_the_newest_at_first(self):
        self.assertEqual(ci_runs.to_load({4: "a", 5: "a"}, []), [5])

    def test_all_that_finished_while_the_pc_was_off(self):
        self.assertEqual(ci_runs.to_load({4: "a", 7: "a", 6: "a", 5: "a"}, [3, 5]), [6, 7])

    def test_nothing_new(self):
        self.assertEqual(ci_runs.to_load({4: "a", 5: "a"}, [5]), [])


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


if __name__ == "__main__":
    unittest.main()
