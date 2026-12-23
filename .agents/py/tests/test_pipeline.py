"""Tests for whole pipeline steps, each on a throwaway repo with a local remote; GitHub's answers are
stubbed. One test per bug found in the 2026-12-22 review."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import branch  # noqa: E402
import build  # noqa: E402
import core  # noqa: E402
import publish  # noqa: E402
import releases  # noqa: E402
import repo_settings  # noqa: E402

GIT_ENV = {f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER")
           for what, value in (("NAME", "Test"), ("EMAIL", "test@example.com"))}
PIPE_VARS = [v for v in os.environ if v.startswith(("PIPE_", "AGENT_")) and v != "PIPE_BASH"]


class RepoCase(unittest.TestCase):
    """A clone of a local remote with one commit on main. ctx() makes a run in it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "app"
        remote = self.root / "remote" / "olex" / "app.git"
        env = mock.patch.dict(os.environ, {**GIT_ENV, "PIPE_REPO": str(self.repo)})
        env.start()
        self.addCleanup(env.stop)
        for v in PIPE_VARS:
            os.environ.pop(v, None)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        self.git("remote", "add", "origin", remote.as_posix())
        self.commit("app.txt", "one")
        self.git("push", "-q", "-u", "origin", "main")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        (self.repo / ".gitignore").write_text("build/\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", f"Change {name}")
        return self.git("rev-parse", "HEAD")

    def ctx(self, script="agent-test"):
        c = core.Ctx(script)
        self.addCleanup(c._log.close)
        return c

    def ends(self, word, fn):
        with self.assertRaises(core.Finish) as end:
            fn()
        self.assertEqual(end.exception.word, word, end.exception.lines)
        return end.exception


class Start(RepoCase):
    def start(self, name="feature"):
        c = self.ctx("agent-start")
        c.api = lambda path, method=None, **_: {"html_url": "https://pr"} if method == "POST" else []
        return branch.start(c, [name])

    def test_from_a_cloud_threads_own_branch(self):
        self.git("switch", "-q", "-c", "claude/thread")
        self.ends("done", self.start)
        self.assertEqual(self.git("branch", "--show-current"), "feature")

    def test_from_no_branch(self):
        self.git("checkout", "-q", "--detach")
        self.ends("done", self.start)

    def test_not_from_a_branch_with_work_of_its_own(self):
        self.git("switch", "-q", "-c", "other-feature")
        self.commit("app.txt", "two")
        self.assertIn("other-feature", self.ends("failed", self.start).lines[0])


class OtherBuild(RepoCase):
    """guard_other_build, with build 5 of an open feature and build 6, which failed (a tag alone)."""

    def guard(self, published, newest=6):
        c = self.ctx("agent-build")
        b = build.Build(c, ["pc"])
        c.build_tags = lambda: [(6, "f" * 40), (5, "a" * 40)][6 - newest:]
        c.published_numbers = lambda: published
        c.api = lambda path, **_: [{"number": 1, "head": {"sha": "b" * 40, "ref": "theirs"}}]
        owners = {"a" * 40: "b" * 40, "f" * 40: "b" * 40}
        b.contains = lambda old, new: owners[old] == new
        return b.guard_other_build("c" * 40)

    def test_an_open_features_build_stops_it(self):
        self.assertIn("build/5", self.ends("other-build", lambda: self.guard({5}, newest=5)).lines[0])

    def test_a_failed_build_doesnt_count(self):
        self.assertIn("build/5", self.ends("other-build", lambda: self.guard({5})).lines[0])
        self.assertIsNone(self.guard(set()))

    def test_an_installed_build_still_uploading_counts(self):
        builds = self.repo / "build" / "builds"
        builds.mkdir(parents=True)
        (builds / ".newest-build").write_text(f"0.1-6-{'f' * 7}\n")
        self.assertIn("build/6", self.ends("other-build", lambda: self.guard({5})).lines[0])

    def test_no_answer_from_github_stops_it(self):
        self.ends("other-build", lambda: self.guard(None))


class KeepBuilds(RepoCase):
    def test_a_build_file_already_in_the_build_folder(self):
        b = build.Build(self.ctx("agent-build"), ["pc"])
        file = self.repo / "build" / "list.txt"
        b.files = [file]
        for n in ("1", "2"):  # the second build replaces the first one's file, which has the same name
            file.write_text(n)
            b.keep_builds(self.repo / "build" / "builds" / f"0.1.{n}-abc1234")
            self.assertEqual(file.read_text(), n)
            self.assertEqual((self.repo / "build" / "builds" / f"0.1.{n}-abc1234" / "list.txt").read_text(), n)


class Prune(RepoCase):
    def deleted(self, builds):
        """The builds prune-releases would delete. builds: {n: (sha, has files)}."""
        def api(path, **_):
            if "/pulls" in path:
                return [{"number": 1}]
            if path.endswith("page=1"):
                return [{"tag_name": f"build/{n}", "id": n, "assets": [1]} for n, (_, files) in builds.items() if files]
            return []

        real = releases.sh

        def sh(*args, **kw):
            if args[:2] == ("git", "fetch"):
                return 0, ""
            if args[:3] == ("git", "rev-parse", "FETCH_HEAD"):
                args = ("git", "rev-parse", "feature")
            return real(*args, **kw)

        out = io.StringIO()
        with mock.patch.multiple(releases, REPO=self.repo, api=api, sh=sh,
                                 build_tags=lambda: sorted(((n, s) for n, (s, _) in builds.items()), reverse=True)), \
                contextlib.redirect_stdout(out):
            releases.prune_releases(["--dry-run"])
        return [int(line.split()[3].rstrip(".")) for line in out.getvalue().splitlines() if line.startswith("Would delete build ")]

    def test_a_failed_build_doesnt_push_out_the_last_good_one(self):
        main = self.git("rev-parse", "HEAD")
        self.git("switch", "-q", "-c", "feature")
        old, good, bad = (self.commit("app.txt", t) for t in ("a", "b", "c"))
        self.assertEqual(self.deleted({3: (main, True), 4: (old, True), 5: (good, True), 6: (bad, False)}), [4])

    def test_an_old_failed_build_goes(self):
        main = self.git("rev-parse", "HEAD")
        self.git("switch", "-q", "-c", "feature")
        bad, good = (self.commit("app.txt", t) for t in ("a", "b"))
        self.assertEqual(self.deleted({3: (main, True), 4: (bad, False), 5: (good, True)}), [4])


class Publish(RepoCase):
    def test_pc_replaces_another_features_build(self):
        (self.repo / ".agents" / "hooks").mkdir(parents=True)
        (self.repo / ".agents" / "hooks" / "build").write_text("")
        c = self.ctx("agent-publish")
        c.local_builds = lambda: False
        with mock.patch.object(publish.subprocess, "Popen") as popen:
            popen.return_value.stdout = [b"result: failed\n"]
            self.ends("failed", lambda: publish.publish(c, ["pc"]))
        self.assertIn("--replace", popen.call_args[0][0])


class BuildSteps(RepoCase):
    """agent-build pc --step: a repo with three build steps on branch big."""

    def setUp(self):
        super().setUp()
        self.git("checkout", "-q", "-b", "big")
        self.commit(build.STEPS_FILE, "# in order\nstls STLs\n3mfs 3MFs\nzips Release zips\n")
        self.commit(".agents/hooks/build", 'echo "step=$BUILD_STEP number=${BUILD_NUMBER:-none}"\n'
                    'echo "note: made by $BUILD_STEP"\n[ ! -e fail ]\n')
        self.commit("app.txt", "two")
        self.git("push", "-q", "-u", "origin", "big")

    def step(self, name, branch_name="big"):
        """Runs one step like the branch's own scripts do, and returns how it ended."""
        with mock.patch.dict(os.environ, {"PIPE_BRANCH": branch_name}), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            c = self.ctx("agent-build")
            c.mode = "pc"
            c.report_pr = lambda *a: None
            c.warn_unbuilt = c.warn_own_checks = lambda *a: None
            c.open_window = lambda *a: None
            b = build.Build(c, ["pc", "--replace", "--step", name])
            with self.assertRaises(core.Finish) as end:
                b.build_pc()
            c.finished = True  # ends its cancel watcher, which would go on into the next tests
            for cleanup in reversed(c.cleanups):
                cleanup()
        return end.exception, c.record, out.getvalue()

    def test_an_early_step_only_makes_files(self):
        end, record, _ = self.step("stls")
        self.assertEqual(end.word, "done", end.lines)
        self.assertEqual([s["name"] for s in record["steps"]], ["Queue", "Prepare", "Quick tests", "STLs"])
        self.assertIn("made by stls", end.lines)
        self.assertNotIn("number", record)
        self.assertEqual(self.git("tag"), "")

    def test_the_next_step_names_the_run_it_uses(self):
        _, first, _ = self.step("stls")
        end, record, out = self.step("3mfs")
        self.assertEqual(end.word, "done", end.lines)
        self.assertEqual(record["uses"]["run"], first["id"])
        self.assertIn("3MFs uses STLs from the run that ended", out)

    def test_a_step_needs_the_one_before(self):
        self.assertEqual(self.step("3mfs")[0].word, "step-missing")
        self.step("stls")
        self.assertEqual(self.step("zips")[0].word, "step-missing")
        self.assertEqual(self.step("3mfs", "other")[0].word, "step-missing")

    def test_a_step_run_again_undoes_the_ones_after_it(self):
        self.step("stls")
        self.step("3mfs")
        self.step("stls")
        self.assertEqual(self.step("zips")[0].word, "step-missing")

    def test_a_failed_step_isnt_gone_on_from(self):
        self.step("stls")
        (self.repo / "fail").write_text("")
        self.assertEqual(self.step("stls")[0].word, "checks-failed")
        (self.repo / "fail").unlink()
        self.assertEqual(self.step("3mfs")[0].word, "step-missing")

    def test_an_unknown_step_stops(self):
        self.assertEqual(self.step("stl")[0].word, "failed")


class Checkout(RepoCase):
    """What a build does to the branch the folder is on."""

    def setUp(self):
        super().setUp()
        self.git("checkout", "-q", "-b", "work")
        self.commit("app.txt", "two")
        self.git("push", "-q", "-u", "origin", "work")

    def on(self):
        return self.git("branch", "--show-current"), self.git("rev-parse", "HEAD") == self.git("rev-parse", "origin/work")

    def test_the_folder_stays_on_the_branch_it_builds(self):
        self.git("reset", "-q", "--hard", "HEAD~1")
        self.assertTrue(self.ctx().checkout_pushed("work"))
        self.assertEqual(self.on(), ("work", True))

    def test_commits_not_pushed_yet_arent_built(self):
        tip = self.commit("app.txt", "three")
        self.assertTrue(self.ctx().checkout_pushed("work"))
        self.assertEqual(self.on(), ("", True))
        self.assertEqual(self.git("rev-parse", "work"), tip)

    def test_only_a_step_goes_on_over_changes_and_keeps_them(self):
        c = self.ctx()
        c.take_lock = lambda branch: None
        (self.repo / "app.txt").write_text("made by the first step")
        c.checkout_branch("work", step=True)
        self.assertEqual((self.repo / "app.txt").read_text(), "made by the first step")
        self.ends("failed", lambda: c.checkout_branch("work"))

    def test_a_step_stops_over_changes_when_the_branch_moved_on(self):
        c = self.ctx()
        c.take_lock = lambda branch: None
        self.git("reset", "-q", "--hard", "HEAD~1")
        (self.repo / "app.txt").write_text("mine")
        self.ends("failed", lambda: c.checkout_branch("work", step=True))
        self.assertEqual((self.repo / "app.txt").read_text(), "mine")

    def test_another_branch_stays_as_it_was_and_the_way_back_is_named(self):
        self.git("checkout", "-q", "main")
        self.assertTrue(self.ctx().checkout_pushed("work"))
        self.assertEqual(self.on(), ("", True))
        with self.assertRaises(core.Finish) as end:
            self.ctx().require_feature_branch()
        self.assertIn("Go back with: git switch main", end.exception.lines)


class HandOn(RepoCase):
    """hand_on: the branch's own scripts run as a child, which here is a small stand-in."""

    def hand_on(self, child, cancel=False):
        own = self.repo / ".agents" / "py"
        own.mkdir(parents=True)
        (own / "__main__.py").write_text(child)
        c = self.ctx("agent-build")
        c.branch = "feature"
        reports = []
        c.report = reports.append
        out = io.StringIO()
        # Stops the stand-in alone, as taskkill does on Windows: it has no process group of its own.
        with contextlib.redirect_stdout(out), mock.patch.object(core, "kill_tree", lambda p: p.kill()):
            c.start_record("build", ["Build"], window=False)
            if cancel:
                threading.Timer(0.5, c.cancel_file.touch).start()
            with self.assertRaises(SystemExit):
                c.hand_on("build", "pc")
        return out.getvalue(), json.loads(c.record_file.read_text(encoding="utf-8")), reports

    def test_a_cancelled_child_gets_time_to_end_itself(self):
        out, record, reports = self.hand_on(
            "import json, os, pathlib, time\n"
            "f = pathlib.Path(os.environ['PIPE_RUN_FILE'])\n"
            "while not f.with_suffix('.cancel').exists(): time.sleep(0.1)\n"
            "time.sleep(2)\n"
            "r = json.loads(f.read_text(encoding='utf-8')); r['state'] = 'cancelled'\n"
            "f.write_text(json.dumps(r), encoding='utf-8')\n"
            "print('result: cancelled')\n", cancel=True)
        self.assertEqual(out.count("result: cancelled"), 1)
        self.assertEqual(record["state"], "cancelled")
        self.assertEqual(reports, [], "the child posts its own report")

    def test_a_child_that_dies_without_a_result_still_ends_the_run(self):
        out, record, reports = self.hand_on("import os\nos._exit(1)\n")
        self.assertIn("result: failed", out)
        self.assertEqual(record["state"], "failed")
        self.assertEqual(len(reports), 1)


class ReportPr(RepoCase):
    def test_posts_on_the_branchs_pr_when_the_branch_moved_on(self):
        c = self.ctx()
        c.branch, c.sha = "feature", "a" * 40
        posted = []

        def api(path, method=None, **_):
            if method == "POST":
                posted.append(path)
            return [{"number": 7, "head": {"sha": "b" * 40, "ref": "feature"}}]

        c.api = api
        c.report_pr("PC build", "result: done")
        self.assertEqual(posted, ["repos/olex/app/issues/7/comments"])


class LocalBuilds(RepoCase):
    """A repo with .agents/hooks/local-builds on main: its builds put nothing on GitHub."""

    def setUp(self):
        super().setUp()
        self.commit(".agents/hooks/local-builds", "")
        self.commit(".agents/hooks/build", 'mkdir -p build\necho x > "build/list-0.1.$BUILD_NUMBER.txt"\n'
                    'echo "build-file: build/list-0.1.$BUILD_NUMBER.txt 0.1.$BUILD_NUMBER"\n')
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "-c", "feature")
        self.commit("app.txt", "two")
        self.git("push", "-q", "-u", "origin", "feature")

    def build(self):
        """A whole PC build. Returns how it ended, its record, its output and its GitHub calls."""
        calls = []
        with mock.patch.dict(os.environ, {"PIPE_BRANCH": "feature"}), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            c = self.ctx("agent-build")
            c.mode = "pc"
            c.gh = lambda *a, **k: calls.append(a) or core.die("gh was called")
            c.api = lambda path, method=None, **k: calls.append((method, path)) if method else {"status": "identical"}
            c.report_pr = c.open_window = lambda *a: None
            run = c.run
            c.run = lambda args, **k: (mock.Mock(ok=True, out="") if "install" in args else run(args, **k))
            b = build.Build(c, ["pc"])
            with self.assertRaises(core.Finish) as end:
                b.build_pc()
            c.finished = True
            for cleanup in reversed(c.cleanups):
                cleanup()
        return end.exception, c.record, out.getvalue(), calls

    def test_a_build_leaves_nothing_on_github(self):
        for n in ("1", "2"):
            end, record, out, calls = self.build()
            self.assertEqual(end.word, "done", end.lines)
            self.assertEqual((record["number"], calls), (n, []))
            self.assertNotIn("Publish", [s["name"] for s in record["steps"]])
            self.assertIn(f"Build {n} done, on the PC only", out)
        self.assertEqual(self.git("ls-remote", "--tags", "origin"), "")
        self.assertEqual(self.git("tag"), "")

    def test_the_number_goes_on_from_the_newest_build_there(self):
        for name in ("0.1.9-abc1234", "0.1.12-def5678", "odd"):
            (self.repo / "build" / "builds" / name).mkdir(parents=True)
        self.assertEqual(build.Build(self.ctx("agent-build"), ["pc"]).local_number(), 13)

    def test_it_still_stops_over_another_features_build(self):
        (self.repo / "build" / "builds").mkdir(parents=True)
        (self.repo / "build" / "builds" / ".newest-build").write_text("0.1.3-aaaaaaa\n")
        c = self.ctx("agent-build")
        b = build.Build(c, ["pc"])
        c.api = lambda path, **_: [{"number": 1, "head": {"sha": "b" * 40, "ref": "theirs"}}]
        b.contains = lambda old, new: new == "b" * 40
        self.ends("other-build", lambda: b.guard_other_build("c" * 40))

    def test_no_ci_build_and_no_publish(self):
        c = self.ctx("agent-build")
        c.run_fallback = lambda *a, **k: self.fail("started CI")
        self.ends("failed", build.Build(c, ["ci", "feature"]).run)
        c.repo_settings = lambda: {"follow": {"build": "pc-or-ci", "checks": "pc-or-ci"}}
        self.ends("pc-offline", lambda: c.pick_mode("feature", "--pc-offline"))
        self.assertEqual(c.pick_mode("feature", "--pc-offline", "checks"), "ci")
        self.ends("local-only", lambda: publish.publish(self.ctx("agent-publish"), ["pc"]))

    def merge(self, *args, checked=True):
        c = self.ctx("agent-merge")
        c.checked = lambda sha: checked
        m = branch.Merge(c, list(args))
        m.merge_into_main = lambda: core.die("reached the merge")
        return m

    def test_a_merge_asks_only_for_the_checks(self):
        self.ends("needs-checks", self.merge(checked=False).run)
        m = self.merge()
        self.assertIn("reached the merge", self.ends("failed", m.run).lines[0])
        m = self.merge("--unbuilt", checked=False)
        self.assertIn("reached the merge", self.ends("failed", m.run).lines[0])
        self.assertEqual((m.unbuilt, m.unchecked), (False, True))
        self.assertIn("stay on the PC", m.build_line())


class MergeUnbuilt(RepoCase):
    def merge(self, file):
        self.git("switch", "-q", "-c", "feature")
        self.commit(file, "new")
        m = branch.Merge(self.ctx("agent-merge"), ["--unbuilt"])
        m.merge_into_main = lambda: core.die("reached the merge")
        self.ends("failed", m.run)
        return m.unbuilt

    def test_a_docs_only_branch_isnt_listed(self):
        self.assertFalse(self.merge("README.md"))

    def test_a_code_branch_is(self):
        self.assertTrue(self.merge("app.txt"))

    def built(self, *args, checked=False):
        self.git("switch", "-q", "-c", "feature")
        self.commit("app.txt", "new")
        hook = self.repo / ".agents" / "hooks" / "build"
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text("")
        c = self.ctx("agent-merge")
        c.published_build = lambda sha: True
        c.checked = lambda sha: checked
        m = branch.Merge(c, list(args))
        m.merge_into_main = lambda: core.die("reached the merge")
        return m

    def test_a_built_branch_without_checks_stops(self):
        self.ends("needs-checks", self.built().run)

    def test_a_built_branch_can_skip_its_checks_and_isnt_listed(self):
        m = self.built("--unbuilt")
        self.ends("failed", m.run)
        self.assertEqual((m.unbuilt, m.unchecked), (False, True))

    def test_a_checked_branch_isnt_called_unchecked(self):
        m = self.built("--unbuilt", checked=True)
        self.ends("failed", m.run)
        self.assertEqual((m.unbuilt, m.unchecked), (False, False))

    def test_a_repo_set_to_just_merge_needs_no_build_and_lists_nothing(self):
        m = self.built()
        m.c.published_build = lambda sha: False
        self.ends("not-built", m.run)
        m.c.repo_settings = lambda: {"merge": "free"}
        m.merge_into_main = lambda: core.die("reached the merge")
        self.ends("failed", m.run)
        self.assertEqual((m.unbuilt, m.unchecked), (False, False))
        self.assertIn("without a build", m.build_line())

    def test_the_merge_setting_is_kept_and_described(self):
        self.assertEqual(repo_settings.clean({"merge": "free"}), {"merge": "free"})
        self.assertEqual(repo_settings.clean({"merge": "ask"}), {})
        self.assertEqual(repo_settings._describe({}, {"merge": "free"}), "merge without a build or checks")


class OncePerRun(RepoCase):
    def test_the_merge_asks_for_the_build_tags_once(self):
        c = self.ctx()
        asked = []
        c.build_tags = lambda: asked.append(1) or [(1, "a" * 40)]
        for sha in ("b" * 40, "c" * 40, "d" * 40):
            self.assertFalse(c.published_build(sha))
        self.assertEqual(len(asked), 1)

    def test_a_builds_own_steps_make_no_run_record(self):
        def records(**env):
            with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                self.ctx().main(lambda: None)
            return len(list((self.root / ".pipe" / "runs").glob("*.json")))

        self.assertEqual(records(PIPE_APP="1", PIPE_IN_BUILD="1"), 0)
        self.assertEqual(records(PIPE_APP="1"), 1)


class PruneLogs(RepoCase):
    def test_keeps_the_newest_logs_and_every_other_file(self):
        logs = self.repo / "build" / "logs"
        logs.mkdir(parents=True)
        (logs / "build-output.txt").write_text("")
        for i in range(core.KEPT_LOGS + 5):
            f = logs / f"agent-build-20260101-{i:06d}.log"
            f.write_text("")
            os.utime(f, (time.time() - 1000 + i,) * 2)
        core.prune_logs(logs)
        left = sorted(f.name for f in logs.iterdir())
        self.assertEqual(len(left), core.KEPT_LOGS + 1)
        self.assertIn("build-output.txt", left)
        self.assertNotIn("agent-build-20260101-000004.log", left)


if __name__ == "__main__":
    unittest.main()
