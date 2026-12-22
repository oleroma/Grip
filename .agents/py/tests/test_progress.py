"""Tests for progress inside a step (core.Ctx.progress_line) and for Blender's settings (blender.py)."""

import contextlib
import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import blender  # noqa: E402
import settings  # noqa: E402
from test_pipeline import RepoCase  # noqa: E402

EXPORT = """#!/usr/bin/env bash
echo "progress: STL export 0/2"
echo "progress: 3MF projects 0/3"
echo "progress: Previews skipped"
echo "progress: STL export 0/2 clip.stl"
echo "progress-ram: 700"
echo "progress-ram: 500"
echo "progress: STL export 2/2"
echo "progress: 3MF projects 1/3 clip base 2.3mf"
echo "progress-note: waiting"
"""


class HookProgress(RepoCase):
    def run_hook(self, script):
        hook = self.repo / ".agents" / "hooks" / "build"
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text(script, newline="\n")
        c = self.ctx()
        self.addCleanup(setattr, c, "finished", True)
        c.start_record("build", ["Build"], window=False)
        out = self.root / "out.txt"
        with contextlib.redirect_stdout(io.StringIO()):
            ok = c.run_hook("build", out, step="Build")
        os.environ.pop("PIPE_RUN_FILE", None)
        record = json.loads(c.record_file.read_text(encoding="utf-8"))
        return ok, record, out.read_text()

    def test_parts_counts_and_memory(self):
        ok, record, out = self.run_hook(EXPORT)
        self.assertTrue(ok)
        step = record["steps"][0]
        export, projects, previews = step["parts"]
        self.assertEqual((export["name"], export["done"], export["total"], export["state"], export["peak_mb"]),
                         ("STL export", 2, 2, "done", 700))
        self.assertEqual((projects["done"], projects["total"], projects["item"]), (1, 3, "clip base 2.3mf"))
        self.assertEqual(previews["state"], "skipped")
        self.assertNotIn("ram_mb", step)
        self.assertNotIn("note", step)
        self.assertIn("waiting", record["status"])
        self.assertNotIn("progress-ram", out)
        self.assertIn("progress: STL export 2/2", out)

    def test_a_failed_hook_fails_the_part_it_was_on(self):
        ok, record, _ = self.run_hook(EXPORT + "exit 1\n")
        self.assertFalse(ok)
        self.assertEqual([p["state"] for p in record["steps"][0]["parts"]], ["done", "failed", "skipped"])

    def test_a_hook_without_progress_has_no_parts(self):
        _, record, _ = self.run_hook("echo progress is fine\n")
        self.assertNotIn("parts", record["steps"][0])


class BlenderSettings(unittest.TestCase):
    def test_threads_follow_the_cores(self):
        p = settings.profile("/nowhere", {"light": {"cores": 3}}, True, 8)
        self.assertEqual(settings.env(p)["PIPE_BLENDER_THREADS"], "3")
        p["blender_threads"] = 2
        self.assertEqual(settings.env(p)["PIPE_BLENDER_THREADS"], "2")

    def test_unknown_render_device_is_dropped(self):
        self.assertEqual(settings.clean_profiles({"light": {"blender_device": "gpu"}}), {"light": {"blender_device": "gpu"}})
        self.assertEqual(settings.clean_profiles({"light": {"blender_device": "tpu"}}), {})
        self.assertEqual(settings.profile("/nowhere", {"light": {"blender_device": "tpu"}}, True, 8)["blender_device"], "file")

    def test_only_counts_are_kept(self):
        given = {"normal": {"blender_max_ram": 9000, "blender_threads": -1, "blender_free_ram": "4"}}
        self.assertEqual(settings.clean_profiles(given), {"normal": {"blender_max_ram": 9000}})


class BlenderRun(unittest.TestCase):
    def setUp(self):
        # Pipe's quick tests run inside a build, which sets these: the tests then waited for free RAM forever.
        inherited = mock.patch.dict(os.environ)
        inherited.start()
        self.addCleanup(inherited.stop)
        for name in [v for v in os.environ if v.startswith("PIPE_BLENDER_")]:
            del os.environ[name]

    def run_blender(self, code, **env):
        """Runs Python in Blender's place."""
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"BLENDER": sys.executable, **env}), contextlib.redirect_stdout(out), \
                mock.patch.object(blender, "POLL_SECONDS", 0.1):
            return blender.main(["-c", code]), out.getvalue()

    def test_its_exit_code_is_passed_on(self):
        self.assertEqual(self.run_blender("raise SystemExit(7)")[0], 7)

    def test_stopped_above_its_limit(self):
        code, out = self.run_blender("import time; x = b'x' * 200_000_000; time.sleep(30)", PIPE_BLENDER_MAX_RAM="100")
        self.assertEqual(code, 1)
        self.assertIn("above the 100 MB", out)

    def test_what_it_starts_counts_for_the_limit(self):
        child = "import time; x = b'x' * 200_000_000; time.sleep(30)"
        code, out = self.run_blender(f"import subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}])",
                                     PIPE_BLENDER_MAX_RAM="150")
        self.assertEqual(code, 1)
        self.assertIn("above the 150 MB", out)

    def test_render_setup_only_when_set(self):
        with mock.patch.dict(os.environ, {"PIPE_BLENDER_DEVICE": "file", "PIPE_BLENDER_TILE": "0"}):
            self.assertEqual(blender.render_args(), [])
            os.environ["PIPE_BLENDER_DEVICE"] = "gpu"
            self.assertEqual(blender.render_args(), ["--python", str(blender.RENDER_SETUP)])

    def test_waits_for_free_ram(self):
        with mock.patch.object(blender, "free_mb", side_effect=[10, 10, 5000]), \
                mock.patch.object(blender.time, "sleep") as sleep:
            code, out = self.run_blender("", PIPE_BLENDER_FREE_RAM="4000")
        self.assertEqual((code, sleep.call_count), (0, 1))
        self.assertIn("Waiting until 4000 MB", out)


if __name__ == "__main__":
    unittest.main()
