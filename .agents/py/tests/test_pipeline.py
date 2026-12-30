"""Tests for whole pipeline steps, each on a throwaway repo with a local remote; GitHub's answers are
stubbed. One test per bug found in the 2026-12-22 and 2026-12-23 reviews."""

import base64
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
import check  # noqa: E402
import core  # noqa: E402
import info  # noqa: E402
import install  # noqa: E402
import parts  # noqa: E402
import publish  # noqa: E402
import releases  # noqa: E402
import repo_settings  # noqa: E402
import switches  # noqa: E402

GIT_ENV = {f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER")
           for what, value in (("NAME", "Test"), ("EMAIL", "test@example.com"))}
PIPE_VARS = [v for v in os.environ if v.startswith("PIPE_") and v != "PIPE_BASH"]


def pr(number, ref, sha="b" * 40, repo="olex/app", **more):
    """An open PR as GitHub gives it; repo is where its branch lives (a fork's is another one)."""
    return {"number": number, "head": {"sha": sha, "ref": ref, "repo": {"full_name": repo}}, **more}


def artifact(n, sha, name="", **more):
    """A build CI kept as an artifact, as GitHub gives it."""
    return {"id": 1000 + n, "name": name or f"app-0.1-{n}.apk", "expired": False, "created_at": "",
            "workflow_run": {"id": 2000 + n, "head_sha": sha, "repository_id": 1, "head_repository_id": 1}, **more}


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
        for v in (*PIPE_VARS, "GITHUB_REPOSITORY"):  # CI names its own repo there.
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

    def test_a_strangers_draft_doesnt_hold_the_repo(self):
        c = self.ctx("agent-start")
        c.api = lambda path, method=None, **_: {"html_url": "https://pr"} if method == "POST" else \
            [pr(9, "theirs", repo="stranger/app", draft=True, html_url="x")]
        self.ends("done", lambda: branch.start(c, ["feature"]))

    def test_run_again_opens_the_pr_that_failed(self):
        c = self.ctx("agent-start")
        c.api = lambda path, method=None, **_: core.die("no PR") if method == "POST" else []
        self.ends("failed", lambda: branch.start(c, ["feature"]))
        self.ends("done", self.start)

    def start_needing_a_commit(self):
        """GitHub opens a PR only for a branch with a commit main doesn't have."""
        c = self.ctx("agent-start")

        def api(path, method=None, **_):
            if method == "POST" and self.git("rev-list", "--count", "origin/main..origin/feature") == "0":
                core.die("No commits between main and feature")
            return {"html_url": "https://pr"} if method == "POST" else []

        c.api = api
        return branch.start(c, ["feature"])

    def test_already_on_the_named_branch_without_commits(self):
        self.git("switch", "-q", "-c", "feature")
        (self.repo / "app.txt").write_text("two")
        self.ends("done", self.start_needing_a_commit)
        self.assertEqual(self.git("show", "origin/feature:app.txt"), "two")

    def test_the_named_branch_pushed_without_commits(self):
        self.git("switch", "-q", "-c", "feature")
        self.git("push", "-q", "origin", "feature")
        self.ends("done", self.start_needing_a_commit)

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
        c.published_builds = lambda: {n: ["app.apk"] for n in published} if isinstance(published, set) else published
        c.api = lambda path, **_: [pr(1, "theirs")]
        owners = {"a" * 40: "b" * 40, "f" * 40: "b" * 40}
        b.contains = lambda old, new: owners[old] == new
        return b.guard_other_build("c" * 40)

    def test_an_open_features_build_stops_it(self):
        self.assertIn("build/5", self.ends("other-build", lambda: self.guard({5}, newest=5)).lines[0])

    def test_a_failed_build_doesnt_count(self):
        self.assertIn("build/5", self.ends("other-build", lambda: self.guard({5})).lines[0])
        self.assertIsNone(self.guard(set()))

    def test_only_a_build_of_the_same_app_counts(self):
        parts = self.repo / ".agents" / "hooks" / "parts"
        parts.parent.mkdir(parents=True, exist_ok=True)
        parts.write_text("* exe\n")
        self.assertIsNone(self.guard({6: ["app.apk"]}))
        self.assertIn("build/5", self.ends("other-build", lambda: self.guard({6: ["app.apk"], 5: ["app.exe"]})).lines[0])
        parts.write_text("* exe apk\n")
        self.assertIn("build/6", self.ends("other-build", lambda: self.guard({6: ["app.apk"]})).lines[0])

    def test_an_installed_build_still_uploading_counts(self):
        builds = self.repo / "build" / "builds"
        builds.mkdir(parents=True)
        (builds / ".newest-build").write_text(f"0.1-6-{'f' * 7}\n")
        self.assertIn("build/6", self.ends("other-build", lambda: self.guard({5})).lines[0])

    def test_no_answer_from_github_stops_it(self):
        self.ends("other-build", lambda: self.guard(None))


class Parts(RepoCase):
    """The apps a branch changed, from a list of files."""

    LIST = "# a comment\nshared/*  exe apk\ntests/*  -\nandroid/*  apk\nsrc/*  exe\n"

    def apps(self, *files):
        rules = parts.read(self.write_list(self.LIST))
        return parts.of_files(rules, files)

    def write_list(self, text):
        f = self.repo / ".agents" / "hooks" / "parts"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
        return f.parent

    def test_the_first_line_that_matches_counts(self):
        self.assertEqual(self.apps("android/app/Main.kt"), ["apk"])
        self.assertEqual(self.apps("src/a/b.rs", "tests/x.py"), ["exe"])
        self.assertEqual(self.apps("shared/core.rs"), ["exe", "apk"])

    def test_all_apps_when_nothing_says_which(self):
        for files in ([], ["README.md", ".agents/hooks/build"], ["tests/x.py"], ["build.toml"]):
            self.assertEqual(self.apps(*files), ["exe", "apk"], files)

    def test_a_branch_against_main_and_against_a_commit(self):
        self.write_list(self.LIST)
        c = self.ctx()
        self.assertEqual(c.parts(), ["exe", "apk"])
        self.git("checkout", "-q", "-b", "feature")
        self.commit("src/é.rs", "one")
        first = self.git("rev-parse", "HEAD")
        self.commit("android/a.kt", "two")
        self.assertEqual(c.parts(), ["exe", "apk"])
        out = io.StringIO()
        with mock.patch.object(releases, "REPO", self.repo), contextlib.redirect_stdout(out):
            self.assertEqual(parts.main([first]), 0)
        self.assertEqual(out.getvalue(), "apk\n")

    def test_a_repo_with_one_app_has_no_parts(self):
        self.assertEqual(self.ctx().parts(), [])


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
    def deleted(self, builds, unread=""):
        """The builds prune-releases would delete. builds: {n: (sha, has files)}. unread: a ref git can't fetch."""
        def api(path, **_):
            if "/artifacts" in path:
                return {"artifacts": []}
            if "/pulls" in path:
                return [pr(1, "feature", self.git("rev-parse", "feature"))]
            if path.endswith("page=1"):
                return [{"tag_name": f"build/{n}", "id": n, "assets": [1]} for n, (_, files) in builds.items() if files]
            return []

        real = releases.sh

        def sh(*args, **kw):
            if args[:2] == ("git", "fetch"):
                return (128 if unread and unread in args[-1] else 0), ""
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


    def test_a_pr_it_cant_fetch_keeps_everything(self):
        main = self.git("rev-parse", "HEAD")
        self.git("switch", "-q", "-c", "feature")
        old, good, newest = (self.commit("app.txt", t) for t in ("a", "b", "c"))
        builds = {3: (main, True), 4: (old, True), 5: (good, True), 6: (newest, True)}
        self.assertEqual(self.deleted(builds), [5, 4])
        self.assertEqual(self.deleted(builds, unread="refs/pull/1/head"), [])

    def test_the_last_3_drafts_and_real_releases_stay(self):
        self.git("switch", "-q", "-c", "feature")
        shas = [self.commit("app.txt", t) for t in ("a", "b", "c", "d", "e")]
        rels = [{"tag_name": f"build/{n}", "draft": True, "id": n, "target_commitish": sha, "assets": [1]}
                for n, sha in enumerate(shas, 1)]
        rels += [{"tag_name": tag, "draft": draft, "id": 9, "target_commitish": "main", "assets": [1]}
                 for tag, draft in (("gripv-v0.1.0", False), ("gripv-v0.2.0", True))]
        gone = []

        def api(path, method=None, **_):
            if method == "DELETE":
                gone.append(path)
            if "/artifacts" in path:
                return {"artifacts": []}
            if "/pulls" in path:
                return [pr(1, "feature", shas[-1])]
            return rels if path.endswith("page=1") else []

        real = releases.sh
        with mock.patch.multiple(releases, REPO=self.repo, api=api, build_tags=lambda: [],
                                 sh=lambda *a, **k: (0, "") if a[:2] == ("git", "fetch") else real(*a, **k)), \
                contextlib.redirect_stdout(io.StringIO()):
            releases.prune_releases([])
        self.assertEqual([p.rsplit("/", 1)[1] for p in gone if "/releases/" in p], ["2", "1"])


class Artifacts(RepoCase):
    """Phone builds CI keeps as artifacts instead of pre-releases."""

    def pruned(self, artifacts, tags):
        gone = []

        def api(path, method=None, **_):
            if method == "DELETE":
                gone.append(path.removeprefix("repos/olex/app/"))
            if "/artifacts" in path:
                return artifacts and {"artifacts": artifacts}
            return [pr(1, "feature", self.git("rev-parse", "feature"))] if "/pulls" in path else []

        real = releases.sh
        with mock.patch.multiple(releases, REPO=self.repo, api=api, build_tags=lambda: tags,
                                 sh=lambda *a, **k: (0, "") if a[:2] == ("git", "fetch") else real(*a, **k)), \
                contextlib.redirect_stdout(io.StringIO()):
            releases.prune_releases([])
        return gone

    def test_the_newest_of_an_open_branch_stays(self):
        self.git("switch", "-q", "-c", "merged")
        merged = self.commit("other.txt", "a")
        self.git("switch", "-q", "-c", "feature", "main")
        old, new = (self.commit("app.txt", t) for t in ("a", "b"))
        artifacts = [artifact(6, new), artifact(5, old), artifact(4, merged)]
        tags = [(6, new), (5, old), (4, merged)]
        self.assertEqual(self.pruned(artifacts, tags), ["actions/artifacts/1005", "git/refs/tags/build/5",
                                                        "actions/artifacts/1004", "git/refs/tags/build/4"])
        self.assertEqual(self.pruned(None, tags), [])

    def found(self, *artifacts):
        with mock.patch.object(releases, "api", lambda path, **_: {"artifacts": list(artifacts)}):
            return releases.artifact_builds("olex/app")

    def test_only_an_apk_of_the_repos_own_is_a_build(self):
        fork = artifact(9, "a")
        fork["workflow_run"]["head_repository_id"] = 2
        self.assertEqual(list(self.found(artifact(7, "a", name="app-0.1.7.apk"), artifact(8, "a"), fork,
                                         artifact(1, "a", name="frames-1-12"), artifact(2, "a", expired=True))), [7, 8])

    def test_a_build_is_found_and_downloaded_as_an_artifact(self):
        c = self.ctx()
        sha = self.git("rev-parse", "HEAD")
        self.git("push", "-q", "origin", "HEAD:refs/tags/build/7")
        ran = []

        def gh(*args, **_):
            ran.append(args)
            return mock.Mock(ok=True)

        with mock.patch.object(releases, "api", lambda path, **_: {"artifacts": [artifact(7, sha)]}), \
                mock.patch.object(c, "api", lambda path, **_: [] if "per_page" in path else None), mock.patch.object(c, "gh", gh):
            self.assertTrue(c.published_build(sha))
            self.assertEqual(list(c.published_builds()), [7])
            self.assertEqual(c.release(7)["name"], "0.1-7")
            self.assertTrue(c.build_url(7, c.release(7)).endswith("/actions/runs/2007"))
            self.assertTrue(c.download_build(7, "out"))
        self.assertEqual(ran[-1][:3], ("run", "download", 2007))

    def test_a_refused_artifact_is_published_only_once_its_release_is(self):
        c = self.ctx()

        def published(artifact_step, release_step):
            steps = [{"name": "Publish as an artifact", "conclusion": artifact_step},
                     {"name": "Publish as a release", "conclusion": release_step}]
            with mock.patch.object(c, "run_jobs", lambda _: [{"steps": steps}]):
                return c.fallback_published(1)

        self.assertTrue(published("success", "skipped"))
        self.assertTrue(published("skipped", "success"))
        self.assertFalse(published("success", None))

    def place(self, saved, ref="feature"):
        def api(path, **_):
            if saved is None:
                return None
            if "pipe.json" in path:
                return {"sha": "1", "content": base64.b64encode(json.dumps(saved).encode()).decode()}
            return [{"name": "pipe.json"}]

        out = io.StringIO()
        with mock.patch.multiple(releases, REPO=self.repo, api=api), contextlib.redirect_stdout(out), \
                mock.patch.dict(os.environ, {"GITHUB_REF_NAME": ref}):
            releases.ci_build_place([])
        return out.getvalue().strip()

    def test_where_ci_keeps_a_build(self):
        self.assertEqual(self.place({}), "artifact")
        self.assertEqual(self.place({"ci_builds": "releases"}), "release")
        self.assertEqual(self.place({}, ref="main"), "release")
        self.assertEqual(self.place(None), "release")

    def test_ci_marks_the_commit(self):
        sent = []
        env = {"GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "7",
               "GITHUB_SHA": "abc"}
        with mock.patch.object(releases, "api", lambda path, method, fields: sent.append((path, fields)) or {}), \
                mock.patch.dict(os.environ, env), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(releases.ci_mark(["built", "0.1.5"]), 0)
            self.assertEqual(releases.ci_mark(["checked"]), 0)
            self.assertEqual(releases.ci_mark(["built", ""]), 2)
        self.assertEqual([(p, f["context"], f["description"]) for p, f in sent],
                         [("repos/o/r/statuses/abc", "ci-build", "Built in CI: version 0.1.5"),
                          ("repos/o/r/statuses/abc", "full-check", "Passed in CI")])

    def test_saving_on_the_pc_keeps_the_phones_choice(self):
        put = []

        def api(path, method=None, fields=None, **_):
            if method == "PUT":
                put.append(json.loads(base64.b64decode(fields["content"])))
                return {"commit": {}}
            if "pipe.json" in path:
                return {"sha": "1", "content": base64.b64encode(b'{"ci_builds": "releases"}').decode()}
            return [{"name": "pipe.json"}]

        with mock.patch.multiple(releases, REPO=self.repo, api=api), contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(sys, "stdin", io.StringIO('{"build": "ci"}')):
            repo_settings.main(["set"])
        self.assertEqual(put, [{"build": "ci", "ci_builds": "releases"}])


class UpdateLatest(RepoCase):
    def test_builds_it_cant_read_leave_latest_alone(self):
        calls = []
        real = releases.sh

        def sh(*args, **kw):
            if args[0] == "gh":
                calls.append(args)
                return 0, ""
            return real(*args, **kw)

        with mock.patch.multiple(releases, REPO=self.repo, api=lambda *a, **k: None, sh=sh), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(releases.update_latest([]), 1)
        self.assertEqual(calls, [])

    def test_a_merged_features_artifact_gets_on_latest(self):
        sha = self.git("rev-parse", "HEAD")
        self.git("switch", "-q", "-c", "feature")
        unmerged = self.commit("app.txt", "a")
        calls = []
        real = releases.sh
        latest = {"name": "Development build", "body": "", "assets": [{"name": "app-0.1-3.apk"}]}

        def sh(*args, **kw):
            if args[0] == "gh":
                calls.append(args[1:])
                return 0, ""
            return (0, "") if args[:2] == ("git", "fetch") else real(*args, **kw)

        def api(path, **_):
            if "/artifacts" in path:
                return {"artifacts": [artifact(8, unmerged), artifact(7, sha)]}
            return latest if path.endswith("/latest") else []

        with mock.patch.multiple(releases, REPO=self.repo, api=api, sh=sh, build_tags=lambda: [(8, unmerged), (7, sha)]), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(releases.update_latest([]), 0)
        self.assertEqual([c[:3] for c in calls if c[1] in ("download", "delete-asset", "upload")],
                         [("run", "download", 2007), ("release", "delete-asset", "latest"), ("release", "upload", "latest")])
        self.assertIn("- app-0.1-7.apk: build 7", calls[-1][-1])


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

    # What the build inside the publish does to the run record; its upload ends the Publish step.
    BUILD = """import json, os, sys
sys.path.insert(0, {py!r})
import core
def build(c):
    c.start_record("build", ["Build", "Publish"], window=False)
    c.step("Build")
    c.status("Building")
    c.set_record(number="7")
    c.step("Publish", {publish!r})
    raise core.Finish("done", "Built")
if sys.argv[1] == "build":
    c = core.Ctx("agent-build")
    c.main(lambda: build(c))
"""

    def publish(self, uploaded):
        """Publishes main from Pipe. Returns how it ended, its record, and the record's state after the build."""
        (self.repo / ".agents" / "hooks").mkdir(parents=True)
        (self.repo / ".agents" / "hooks" / "build").write_text("")
        scripts = self.root / "scripts" / "py"
        scripts.mkdir(parents=True)
        (scripts / "__main__.py").write_text(self.BUILD.format(
            py=str(Path(core.__file__).parent), publish="done" if uploaded else "failed"))
        c = self.ctx("agent-publish")
        c.agents_dir = scripts.parent
        c.open_window = lambda: None
        c.newest_build_tag = lambda sha: "7"
        c.api = lambda path, **_: {}
        between = []
        c.has_files = lambda n: between.append(json.loads(c.record_file.read_text(encoding="utf-8"))) or uploaded
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.dict(os.environ), \
                mock.patch.object(publish, "UPLOAD_WAIT_SECONDS", 0), self.assertRaises(SystemExit):
            c.main(lambda: publish.publish(c, ["pc"]))
        return json.loads(c.record_file.read_text(encoding="utf-8")), between[0]

    def test_it_keeps_the_builds_steps_and_goes_on_after_it(self):
        record, between = self.publish(uploaded=True)
        self.assertEqual((between["state"], between["pid"]), ("running", os.getpid()))
        self.assertEqual((record["state"], record["number"], record["status"][0]), ("done", "7", "Building"))
        self.assertEqual([(s["name"], s["state"]) for s in record["steps"]],
                         [("Build", "done"), ("Publish", "done"), ("Latest release", "done")])

    def test_a_failed_upload_isnt_called_published(self):
        record, _ = self.publish(uploaded=False)
        self.assertEqual((record["state"], record["steps"][-1]["name"], record["steps"][-1]["state"]),
                         ("failed", "Publish", "failed"))
        self.assertNotIn("📦", "".join(record["status"]))

    def test_its_upload_leaves_latest_to_it(self):
        ran = []
        with mock.patch.object(core.Ctx, "gh", lambda *a, **k: mock.Mock(ok=True)), \
                mock.patch.object(core.Ctx, "run", lambda c, args, **k: ran.append(args[-1])), \
                contextlib.redirect_stdout(io.StringIO()):
            for part_of, expected in (("1", []), ("", ["update-latest", "prune-releases"])):
                ran.clear()
                with mock.patch.dict(os.environ, {"PIPE_PART_OF_RUN": part_of}), self.assertRaises(SystemExit):
                    releases.upload_build(["a" * 40, "7", "0.1.7", "notes", "app.exe"])
                self.assertEqual(ran, expected)


class Auto(RepoCase):
    def test_the_pc_command_keeps_the_flags(self):
        self.commit(".agents/hooks/build", "")
        b = build.Build(self.ctx("agent-build"), ["auto", "feature", "--pc-online", "--replace", "--force"])
        self.assertIn("agent-build pc feature --replace --force", self.ends("use-pc", b.run).lines[0])


class OnTheGo(RepoCase):
    """While on the go is on, the PC takes no build, check or publish from an agent."""

    def setUp(self):
        super().setUp()
        self.commit(".agents/hooks/build", "exit 1\n")
        self.git("push", "-q", "origin", "main")
        self.git("push", "-q", "origin", "main:feature")
        with contextlib.redirect_stdout(io.StringIO()):
            self.ends("done", lambda: switches.on_the_go(self.ctx("agent-on-the-go"), ["on"]))

    def build(self, *args):
        return build.Build(self.ctx("agent-build"), ["pc", "feature", *args])

    def goes_on(self, run):
        """The run gets past the switch, to where it would check out the branch."""
        with mock.patch.object(core.Ctx, "checkout_branch", side_effect=core.Finish("got-past")), \
                mock.patch.object(core.Ctx, "open_window"), mock.patch.dict(os.environ):
            self.ends("got-past", run)

    def test_a_build_goes_to_ci_with_its_flags(self):
        end = self.ends("use-ci", self.build("--replace").run)
        self.assertIn('"bash .agents/agent-build ci feature --replace"', end.lines[0])
        self.assertIn("Pipe installs it", end.lines[1])

    def test_a_build_with_nothing_to_install_doesnt_ask_for_it(self):
        self.commit(".agents/hooks/local-builds", "")
        self.git("push", "-q", "origin", "main")
        end = self.ends("use-ci", self.build("--", "--parts", "one").run)
        self.assertIn('"bash .agents/agent-build ci feature -- --parts one"', end.lines[0])
        self.assertNotIn("Pipe installs it", " ".join(end.lines))

    def test_checks_and_publishing_go_to_ci(self):
        end = self.ends("use-ci", lambda: check.run(self.ctx("agent-check"), ["pc", "feature"]))
        self.assertIn("agent-check ci feature", end.lines[0])
        end = self.ends("use-ci", lambda: publish.publish(self.ctx("agent-publish"), ["pc"]))
        self.assertIn("agent-publish ci", end.lines[0])

    def test_olex_can_still_run_on_the_pc(self):
        self.goes_on(self.build("--anyway").run)
        self.goes_on(lambda: check.run(self.ctx("agent-check"), ["pc", "feature", "--anyway"]))
        with mock.patch.dict(os.environ, {"PIPE_APP": "1"}):
            self.goes_on(self.build().run)

    def test_a_run_that_already_started_goes_on(self):
        for var in ("PIPE_LOCKED", "PIPE_PART_OF_RUN"):
            with mock.patch.dict(os.environ, {var: "1"}):
                self.goes_on(self.build().run)

    def test_off_builds_on_the_pc_again(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.ends("done", lambda: switches.on_the_go(self.ctx("agent-on-the-go"), ["off"]))
        self.goes_on(self.build().run)


class Install(RepoCase):
    def test_pipe_on_the_phone_installs_the_phone_app(self):
        self.commit(".agents/hooks/install", 'shift; for f in "$@"; do echo "note: got $(basename "$f")"; done\n')
        folder = self.repo / "build" / "builds" / "0.1.7-abc1234"
        folder.mkdir(parents=True)
        for name in ("app.apk", "app.exe"):
            (folder / name).write_text("")
        c = self.ctx("agent-install")
        c.repo_settings = dict
        with mock.patch.dict(os.environ, {"PIPE_IN_BUILD": "1"}):
            end = self.ends("done", install.Install(c, ["0.1.7-abc1234"]).run)
        self.assertEqual(end.lines[1:], ["app.apk: Pipe on the phone installs it.", "got app.exe"])

    def test_a_target_that_isnt_installed_leaves_the_hook_out(self):
        self.commit(".agents/hooks/install", "exit 1\n")
        folder = self.repo / "build" / "builds" / "0.1.7-abc1234"
        folder.mkdir(parents=True)
        (folder / "app.exe").write_text("")
        c = self.ctx("agent-install")
        c.repo_settings = lambda: {"targets": {"app.exe": {"install": False}}}
        with mock.patch.dict(os.environ, {"PIPE_IN_BUILD": "1"}):
            end = self.ends("done", install.Install(c, ["0.1.7-abc1234"]).run)
        self.assertIn("app.exe: not installed", end.lines[1])


class Lock(RepoCase):
    def test_a_dead_runs_lock_goes_and_a_live_ones_stays(self):
        for alive in (True, False):
            c = self.ctx()
            c.lock_holder_alive = lambda pid, alive=alive: alive
            c.lock_file.write_text("284 oryx main\n")
            c.drop_dead_lock()
            self.assertEqual(c.lock_file.exists(), alive)


class Cancel(RepoCase):
    def test_a_stuck_command_is_stopped(self):
        c = self.ctx()
        c.start_record("build", ["Prepare"], window=False)
        self.addCleanup(setattr, c, "finished", True)
        threading.Timer(0.3, c.cancel_file.touch).start()
        started = time.time()
        self.ends("cancelled", lambda: c.run([sys.executable, "-c", "import time; time.sleep(30)"], cancel_grace=1))
        self.assertLess(time.time() - started, 15)

    def test_a_command_about_to_end_may(self):
        c = self.ctx()
        c.start_record("build", ["Prepare"], window=False)
        self.addCleanup(setattr, c, "finished", True)
        threading.Timer(0.3, c.cancel_file.touch).start()
        done = self.repo / "build" / "done"
        self.ends("cancelled", lambda: c.run([sys.executable, "-c", f"import time; time.sleep(3); open({str(done)!r}, 'w')"]))
        self.assertTrue(done.exists())


class MergeFromPipe(RepoCase):
    """agent-merge pc, with a stand-in for the branch's own agent-merge."""

    def setUp(self):
        super().setUp()
        self.git("switch", "-q", "-c", "feature")

    def merge(self, child):
        self.commit(".agents/py/__main__.py", child)
        self.git("push", "-q", "-u", "origin", "feature")
        c = self.ctx("agent-merge")
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            c.main(lambda: branch.merge_pc(c, ["feature"]))
        return c.log_file.read_text(encoding="utf-8")

    def test_a_folder_on_the_branch_gets_it_back_after_a_failed_merge(self):
        log = self.merge("import pathlib\nlogs = pathlib.Path('build/logs'); logs.mkdir(parents=True)\n"
                         "(logs / 'agent-merge-1.log').write_text('what git said')\nprint('result: not-built')\n")
        self.assertIn("result: not-built", log)
        self.assertIn("what git said", log)
        self.assertEqual(self.git("branch", "--show-current"), "feature")

    def test_a_folder_on_the_branch_goes_to_main_after_the_merge(self):
        self.merge("import subprocess\nsubprocess.run(['git', 'push', '-q', 'origin', 'HEAD:main'], check=True)\nprint('result: done')\n")
        self.assertEqual(self.git("branch", "--show-current"), "main")

    def test_changes_not_committed_stop_it(self):
        self.commit("app.txt", "two")
        self.git("push", "-q", "-u", "origin", "feature")
        (self.repo / "app.txt").write_text("three")
        self.assertIn("changes", self.ends("failed", lambda: branch.merge_pc(self.ctx(), ["feature"])).lines[0])
        self.assertEqual((self.repo / "app.txt").read_text(), "three")


class Settings(RepoCase):
    def get(self, api):
        out = io.StringIO()
        with mock.patch.multiple(releases, REPO=self.repo, api=api), contextlib.redirect_stdout(out):
            repo_settings.main(["get"])
        return json.loads(out.getvalue())

    def test_no_answer_isnt_no_settings(self):
        self.assertIn("error", self.get(lambda path, **_: None))
        self.assertEqual(self.get(lambda path, **_: [])["settings"], {})

    def test_targets_of_builds_with_one_app_each_are_all_listed(self):
        def api(path, **_):
            return [{"tag_name": "build/8", "assets": [{"name": "app-0.1.8.apk"}]},
                    {"tag_name": "latest", "assets": [{"name": "App.exe"}]}] if "/releases" in path else []

        self.assertEqual(self.get(api)["targets"], ["App.exe", "app.apk"])

    def test_a_target_not_in_the_newest_build_stays_listed(self):
        saved = {"targets": {"driver.zip": {"install": False}}}

        def api(path, **_):
            if "/releases" in path:
                return [{"tag_name": "build/7", "assets": [{"name": "app-0.1.7.apk"}]}]
            if "pipe.json" in path:
                return {"sha": "1", "content": base64.b64encode(json.dumps(saved).encode()).decode()}
            return [{"name": "pipe.json"}]

        self.assertEqual(self.get(api)["targets"], ["app.apk", "driver.zip"])


class Forks(RepoCase):
    """PRs from strangers' forks aren't Olex's."""

    def test_pipe_doesnt_offer_them(self):
        prs = [pr(9, "main", repo="stranger/app", title="x", draft=False), pr(7, "feature", title="y", draft=True)]
        out = io.StringIO()
        with mock.patch.multiple(releases, REPO=self.repo, slug=lambda: "olex/app",
                                 api=lambda path, **_: prs if "/pulls" in path else []), contextlib.redirect_stdout(out):
            info.main([])
        self.assertEqual([p["number"] for p in json.loads(out.getvalue())["prs"]], [7])


class BuildWords(RepoCase):
    """agent-build ... -- <words>: a repo whose build has choices, on branch big."""

    def setUp(self):
        super().setUp()
        self.git("checkout", "-q", "-b", "big")
        self.commit(build.FORM_FILE, '{"form": 1, "fields": []}')
        self.commit(".agents/hooks/local-builds", "")
        self.commit(".agents/hooks/build", 'printf "got %s\\n" "$@"\necho "note: number=$BUILD_NUMBER, $# words"\n'
                    '[ "$1" != fail ] || exit 1\n[ "$1" != whole ] || { echo made >build/app.zip; echo "build-file: build/app.zip 0.1.$BUILD_NUMBER"; }\n')
        self.commit("app.txt", "two")
        self.git("push", "-q", "-u", "origin", "big", "big:main")

    def run_words(self, *words):
        """A PC build with these words, as the branch's own scripts run it. Returns how it ended, its record and its hook's output."""
        with mock.patch.dict(os.environ, {"PIPE_BRANCH": "big"}), contextlib.redirect_stdout(io.StringIO()):
            c = self.ctx("agent-build")
            c.mode = "pc"
            c.report_pr = c.warn_unbuilt = c.warn_own_checks = c.open_window = lambda *a: None
            c.build_tags = lambda *a: []
            run = c.run
            c.run = lambda args, **k: (mock.Mock(ok=True, out="") if "install" in args else run(args, **k))
            b = build.Build(c, ["pc", "--replace", "--", *words])
            with self.assertRaises(core.Finish) as end:
                b.build_pc()
            c.finished = True  # ends its cancel watcher, which would go on into the next tests
            for cleanup in reversed(c.cleanups):
                cleanup()
        return end.exception, c.record, b.out_file.read_text() if b.out_file.exists() else ""

    def test_the_hook_gets_the_words_as_they_are(self):
        end, record, out = self.run_words("--parts", "one,two", "=L1", "--replace")
        self.assertEqual(end.word, "done", end.lines)
        self.assertIn("got --parts\ngot one,two\ngot =L1\ngot --replace\n", out)
        self.assertEqual(record["words"], "--parts one,two =L1 --replace")

    def test_a_build_that_only_made_files_installs_and_publishes_nothing(self):
        end, record, _ = self.run_words("some")
        self.assertEqual({s["name"]: s["state"] for s in record["steps"]}["Install"], "skipped")
        self.assertIn("number=1, 1 words", end.lines)
        self.assertNotIn("number", record)

    def test_a_build_with_words_can_be_a_whole_one(self):
        end, record, _ = self.run_words("whole")
        self.assertEqual(end.word, "done", end.lines)
        self.assertEqual((record["number"], record["version"]), ("1", "0.1.1"))
        self.assertEqual({s["name"]: s["state"] for s in record["steps"]}["Install"], "done")

    def test_a_refusal_of_the_repo_shows(self):
        end, _, _ = self.run_words("fail")
        self.assertEqual(end.word, "checks-failed")

    def test_a_repo_without_choices_takes_no_words(self):
        self.git("rm", "-q", build.FORM_FILE)
        self.git("commit", "-q", "-m", "No choices")
        end, _, out = self.run_words("some")
        self.assertEqual((end.word, out), ("failed", ""))
        self.assertIn("takes no words", end.lines[0])

    def test_a_word_cant_hold_a_quote_or_a_space(self):
        for word in ("a b", "a'b", 'a"b', "$HOME", "`x`", "a\\b", ""):
            c = self.ctx("agent-build")
            self.ends("failed", build.Build(c, ["ci", "big", "--", word]).run)

    def in_ci(self, *args, tag=None):
        """How agent-build ci ends, and the words CI got."""
        c, got = self.ctx("agent-build"), []
        c.run_fallback = lambda words=(): got.extend(words) or (True, "5", "https://run")
        c.newest_build_tag = lambda sha: tag
        c.count_rounds = c.warn_unbuilt = c.warn_own_checks = lambda *a: None
        c.own_prs = c.build_tags = lambda *a: []
        with mock.patch.object(core.Ctx, "release_lines", lambda *a: []), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(core.Finish) as end:
                build.Build(c, args).run()
        return end.exception, got

    def test_ci_gets_the_words_and_may_add_to_an_earlier_build(self):
        end, got = self.in_ci("ci", "big", "--replace", "--", "--from", "37")
        self.assertEqual((end.word, got), ("done", ["--from", "37"]))

    def test_a_ci_build_without_words_must_make_one(self):
        self.commit("app.txt", "three")
        self.git("push", "-q", "origin", "big")
        self.assertEqual(self.in_ci("ci", "big", "--replace")[0].word, "failed")

    def test_a_repo_without_a_build_hook_builds_only_in_ci(self):
        self.git("rm", "-q", ".agents/hooks/build")
        self.commit("app.txt", "three")
        self.git("push", "-q", "origin", "big")
        self.assertEqual(self.in_ci("auto", "big", "--pc-online", "--replace")[0].word, "done")
        self.assertIn("agent-build ci big -- x", self.in_ci("pc", "big", "--", "x")[0].lines[0])

    def test_the_workflow_gets_the_words_only_when_there_are_any(self):
        for words, sent in ((["a", "b"], ["-f", "args=a b"]), ([], [])):
            c, calls = self.ctx("agent-build"), []
            c.branch, c.head = "big", "HEAD"
            c.wait_main_cache = lambda: None
            c.gh = lambda *a, **k: calls.append(a)
            c.find_run = lambda *a, **k: ""
            self.ends("failed", lambda: c.run_fallback(words=words))
            self.assertEqual(list(calls[0][-2 - len(sent):]), ["-f", "checks=false", *sent])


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

    def test_only_a_build_with_words_goes_on_over_changes_and_keeps_them(self):
        c = self.ctx()
        c.take_lock = lambda branch: None
        (self.repo / "app.txt").write_text("made by the build before")
        c.checkout_branch("work", over_changes=True)
        self.assertEqual((self.repo / "app.txt").read_text(), "made by the build before")
        self.ends("failed", lambda: c.checkout_branch("work"))

    def test_a_build_with_words_stops_over_changes_when_the_branch_moved_on(self):
        c = self.ctx()
        c.take_lock = lambda branch: None
        self.git("reset", "-q", "--hard", "HEAD~1")
        (self.repo / "app.txt").write_text("mine")
        self.ends("failed", lambda: c.checkout_branch("work", over_changes=True))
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


    def test_a_branch_from_before_the_pipeline_says_what_to_do(self):
        c = self.ctx("agent-build")
        c.branch = "old"
        self.assertIn("merge main into it", self.ends("failed", lambda: c.hand_on("build", "pc")).lines[0])


class BuildNumber(RepoCase):
    def test_counts_on_from_the_newest_tag(self):
        def claim():
            out = io.StringIO()
            with mock.patch.object(releases, "REPO", self.repo), contextlib.redirect_stdout(out):
                self.assertEqual(releases.build_number([]), 0)
            return out.getvalue().strip()

        self.assertEqual(claim(), "1")
        self.git("push", "-q", "origin", "HEAD:refs/tags/build/99", "HEAD:refs/tags/build/100")
        self.assertEqual(claim(), "101")


class ReportPr(RepoCase):
    def test_posts_on_the_branchs_own_pr_when_the_branch_moved_on(self):
        c = self.ctx()
        c.branch, c.sha = "feature", "a" * 40
        posted = []

        def api(path, method=None, **_):
            if method == "POST":
                posted.append(path)
            return [pr(9, "feature", repo="stranger/app"), pr(7, "feature")]

        c.api = api
        c.report_pr("PC build", "result: done")
        self.assertEqual(posted, ["repos/olex/app/issues/7/comments"])

    def test_posts_on_the_merged_pr_after_the_merge(self):
        c = self.ctx()
        c.branch, c.sha = "feature", "a" * 40
        posted = []

        def api(path, method=None, **_):
            if method == "POST":
                posted.append(path)
            return [{"number": 8, "merged_at": None}, {"number": 7, "merged_at": "2026-12-28"}] if "state=closed" in path else []

        c.api = api
        c.report_pr("PC full checks", "result: main-broken")
        self.assertEqual(posted, ["repos/olex/app/issues/7/comments"])


class CiMain(RepoCase):
    def test_where_ci_builds_are_published_main_goes_through_publish(self):
        self.commit(".agents/hooks/build", "")
        c = self.ctx("agent-build")
        c.run_fallback = lambda words=(): self.fail("started CI")
        self.assertIn("agent-publish ci", self.ends("failed", build.Build(c, ["ci", "main"]).run).lines[0])


class LocalBuilds(RepoCase):
    """A repo with .agents/hooks/local-builds on main: its PC builds put nothing on GitHub."""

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
        c = self.ctx("agent-build")
        c.api = lambda path, **_: [self.draft(20)]
        self.assertEqual(build.Build(c, ["pc"]).local_number(), 21)

    def draft(self, n, name="build/{}"):
        return {"tag_name": name.format(n), "name": f"0.1.{n}", "draft": True, "target_commitish": f"{n:040}",
                "html_url": f"https://github.com/olex/app/releases/tag/untagged-{n}",
                "assets": [{"name": "a.zip", "browser_download_url": "https://github.com/a.zip"}]}

    def test_a_ci_build_is_found_as_a_draft(self):
        c = self.ctx("agent-build")
        c.api = lambda path, **_: [self.draft(4), self.draft(5), self.draft(7, "gripv-v0.{}.0")]
        self.assertEqual(c.newest_build_tag(f"{5:040}"), "5")
        self.assertEqual(c.newest_build_tag(f"{7:040}"), "")
        self.assertIn("releases/tag/untagged-5", c.release_lines("5")[0])

    def test_it_still_stops_over_another_features_build(self):
        (self.repo / "build" / "builds").mkdir(parents=True)
        (self.repo / "build" / "builds" / ".newest-build").write_text("0.1.3-aaaaaaa\n")
        c = self.ctx("agent-build")
        b = build.Build(c, ["pc"])
        c.api = lambda path, **_: [pr(1, "theirs")]
        b.contains = lambda old, new: new == "b" * 40
        self.ends("other-build", lambda: b.guard_other_build("c" * 40))

    def test_ci_builds_while_the_pc_is_off_but_no_publish(self):
        c = self.ctx("agent-build")
        c.run_fallback = lambda *a, **k: core.die("started CI")
        c.count_rounds = lambda *a: None
        b = build.Build(c, ["ci", "feature"])
        b.prepare_away = lambda: None
        self.assertIn("started CI", self.ends("failed", b.run).lines[0])
        c.repo_settings = lambda: {"follow": {"build": "pc-or-ci", "checks": "pc-or-ci"}}
        self.assertEqual(c.pick_mode("feature", "--pc-offline"), "ci")
        self.assertEqual(c.pick_mode("feature", "--pc-offline", "checks"), "ci")
        self.ends("local-only", lambda: publish.publish(self.ctx("agent-publish"), ["pc"]))

    def test_ci_builds_main_as_it_is_on_github(self):
        main = self.git("rev-parse", "origin/main")
        c = self.ctx("agent-build")
        c.api = lambda path, **_: [{**self.draft(8), "target_commitish": main}]
        ran = []
        c.run_fallback = lambda words=(): ran.append((c.branch, c.git("rev-parse", c.head))) or (True, 1, "the run")
        end = self.ends("done", build.Build(c, ["ci", "main"]).run)
        self.assertEqual(ran, [("main", main)])
        self.assertIn("releases/tag/untagged-8", "\n".join(end.lines))
        self.assertNotIn("merge", "\n".join(end.lines))

    def merge(self, *args, checked=True):
        c = self.ctx("agent-merge")
        c.checked = lambda sha: checked
        c.own_prs = lambda: []
        m = branch.Merge(c, list(args))
        m.merge_into_main = lambda: core.die("reached the merge")
        return m

    def test_a_merge_asks_only_for_the_checks(self):
        m = self.merge(checked=False)
        m.c.repo_settings = lambda: {"merge": "check-first"}
        self.ends("needs-checks", m.run)
        m = self.merge()
        self.assertIn("reached the merge", self.ends("failed", m.run).lines[0])
        m = self.merge("--unbuilt", checked=False)
        m.c.repo_settings = lambda: {"merge": "check-first"}
        self.assertIn("reached the merge", self.ends("failed", m.run).lines[0])
        self.assertEqual((m.unbuilt, m.unchecked), (False, True))
        self.assertIn("stay on the PC", m.build_line())


class MergeUnbuilt(RepoCase):
    def merge(self, file):
        self.commit(".agents/hooks/build", "")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "-c", "feature")
        self.commit(file, "new")
        c = self.ctx("agent-merge")
        c.own_prs = lambda: []
        m = branch.Merge(c, ["--unbuilt"])
        m.merge_into_main = lambda: core.die("reached the merge")
        self.ends("failed", m.run)
        return m.unbuilt

    def test_a_docs_only_branch_isnt_listed(self):
        self.assertFalse(self.merge("README.md"))

    def test_a_code_branch_is(self):
        self.assertTrue(self.merge("app.txt"))

    def built(self, *args, checked=False, file="app.txt"):
        self.git("switch", "-q", "-C", "feature", "main")
        self.commit(file, "new")
        hook = self.repo / ".agents" / "hooks" / "build"
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text("")
        c = self.ctx("agent-merge")
        c.published_build = lambda sha: True
        c.checked = lambda sha: checked
        c.own_prs = lambda: []
        m = branch.Merge(c, list(args))
        m.merge_into_main = lambda: core.die("reached the merge")
        return m

    def test_a_built_branch_merges_and_its_checks_run_after(self):
        m = self.built()
        self.assertIn("reached the merge", self.ends("failed", m.run).lines[0])
        self.assertEqual((m.unbuilt, m.unchecked, m.check_after), (False, False, True))
        m = self.built("--unbuilt")
        self.ends("failed", m.run)
        self.assertEqual((m.unbuilt, m.unchecked, m.check_after), (False, False, True))

    def test_checked_already_or_nothing_to_check(self):
        for file, checked in (("app.txt", True), ("README.md", False)):
            m = self.built(checked=checked, file=file)
            self.assertIn("reached the merge", self.ends("failed", m.run).lines[0])
            self.assertFalse(m.check_after, file)

    def test_the_checks_come_first_where_olex_chose_so_and_from_pipe(self):
        m = self.built()
        m.c.repo_settings = lambda: {"merge": "check-first"}
        self.ends("needs-checks", m.run)
        m = self.built()
        with mock.patch.dict(os.environ, {"PIPE_MERGE_WORKTREE": "1"}):
            self.ends("needs-checks", m.run)

    def test_a_built_branch_can_skip_its_checks_and_isnt_listed(self):
        m = self.built("--unbuilt")
        m.c.repo_settings = lambda: {"merge": "check-first"}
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
        self.assertEqual((m.unbuilt, m.unchecked, m.check_after), (False, False, False))
        self.assertIn("without a build", m.build_line())

    def test_an_engine_that_isnt_released_never_merges(self):
        m = self.built("--unbuilt", checked=True)
        m.c.repo_settings = lambda: {"merge": "free"}
        for title in ("TEST, don't merge: engine 12", "TEST: engine", "TEST"):
            m.c.own_prs = lambda: [pr(7, "feature", title=title)]
            self.ends("not-released", m.run)
        m.c.own_prs = lambda: None
        self.assertIn("GitHub didn't answer", self.ends("failed", m.run).lines[0])
        for prs in ([pr(7, "feature", title="Test the pad")], [pr(7, "feature", title="Testing")],
                    [pr(7, "feature", title="TESTING")], [pr(8, "engine-test", title="TEST"), pr(7, "feature", title="Pad")]):
            m.c.own_prs = lambda: prs
            self.assertIn("reached the merge", self.ends("failed", m.run).lines[0])

    def test_the_merge_setting_is_kept_and_described(self):
        self.assertEqual(repo_settings.clean({"merge": "free"}), {"merge": "free"})
        self.assertEqual(repo_settings.clean({"merge": "check-first"}), {"merge": "check-first"})
        self.assertEqual(repo_settings.clean({"merge": "ask"}), {})
        self.assertEqual(repo_settings._describe({}, {"merge": "free"}), "merge without a build or checks")
        self.assertEqual(repo_settings._describe({"merge": "free"}, {}), "full checks after a merge")


class CheckAfterMerge(RepoCase):
    """The whole way on a local remote: merge, then the full checks on the merged branch."""

    def setUp(self):
        super().setUp()
        self.commit(".agents/hooks/parts", "android/* apk\nsrc/* exe\n")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "-c", "feature")
        self.commit("src/a.rs", "new")
        self.git("push", "-q", "-u", "origin", "feature")
        # main moved on in another app: the merge has to bring that in first.
        self.git("switch", "-q", "main")
        self.commit("android/b.kt", "other")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "feature")

    def merge(self):
        c = self.ctx("agent-merge")
        c.own_prs = lambda: [pr(7, "feature", title="Feature")]
        c.pr_number = lambda b: "7"
        c.pr_ready = lambda n: None
        c.checked = lambda sha: False

        def api(path, method=None, **_):
            if not path.endswith("/merge"):
                return None
            self.git("switch", "-q", "main")
            self.git("merge", "-q", "--no-ff", "--no-edit", "feature")
            self.git("push", "-q", "origin", "main")
            self.git("switch", "-q", "feature")
            return {"merged": True}

        c.api = api
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.ends("run-checks", branch.Merge(c, []).run)
        self.assertIn("full checks next", out.getvalue())
        self.assertIn("agent-check auto", c.next_step("run-checks"))

    def check(self, passes):
        c = self.ctx("agent-check")
        c.checked = lambda sha: False
        c.run_fallback = lambda checks: (passes, "1", "https://ci")
        c.failed_steps = lambda run: "Full checks"
        c.ci_tail = lambda run: None
        with contextlib.redirect_stdout(io.StringIO()):
            return self.ends("done" if passes else "main-broken", lambda: check.run(c, ["ci", "feature"]))

    def test_the_checks_after_the_merge(self):
        self.merge()
        self.check(True)
        for _ in range(4):  # it never turns into "stuck": the fix has its own branch
            self.check(False)

    def test_a_fix_that_keeps_failing_stops_after_three_tries(self):
        """A build that passes in between doesn't start the count over."""
        self.git("switch", "-q", "-c", "fix-feature")
        self.commit("src/a.rs", "fix")
        ends = []
        for _ in range(3):
            b = self.ctx("agent-build")
            b.count_rounds("fix-feature")
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                b.finish("done", [])
            c = self.ctx("agent-check")
            c.count_rounds("fix-feature")
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(core.Finish) as end:
                c.checks_failed("x")
            ends.append(end.exception.word)
        self.assertEqual(ends, ["checks-failed", "checks-failed", "stuck"])

    def test_a_failure_before_the_merge_is_the_features(self):
        c = self.ctx("agent-check")
        c.sha = self.git("rev-parse", "HEAD")
        self.ends("checks-failed", lambda: c.checks_failed("x"))

    def test_a_failed_build_of_main_isnt_a_failed_check(self):
        c = self.ctx("agent-build")
        c.sha = self.git("rev-parse", "origin/main")
        self.ends("checks-failed", lambda: c.checks_failed("x"))

    def test_a_merged_branch_still_checks_only_the_apps_it_changed(self):
        self.assertEqual(self.ctx().parts(), ["exe"])
        self.merge()
        self.git("switch", "-q", "feature")  # the merge went back to main
        c = self.ctx()
        self.assertEqual(c.parts(), ["exe"])
        self.assertEqual(c.branch_changes(), ["src/a.rs"])
        # Also once main has moved on after it.
        self.git("switch", "-q", "main")
        self.commit("android/c.kt", "later")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "feature")
        self.assertEqual(self.ctx().parts(), ["exe"])


class LibraryMerge(RepoCase):
    """A repo without a build hook: its merge can skip the checks, but there's no build to miss."""

    def merge(self, *args):
        self.git("switch", "-q", "-c", "feature")
        self.commit("app.txt", "new")
        c = self.ctx("agent-merge")
        c.own_prs = lambda: []
        c.checked = lambda sha: False
        m = branch.Merge(c, list(args))
        m.merge_into_main = lambda: core.die("reached the merge")
        return m

    def test_skipping_its_checks_doesnt_list_it_as_unbuilt(self):
        m = self.merge("--unbuilt")
        m.c.repo_settings = lambda: {"merge": "check-first"}
        self.ends("failed", m.run)
        self.assertEqual((m.unbuilt, m.unchecked), (False, True))
        self.assertIn("full checks skipped", m.build_line())

    def test_its_checks_run_after_the_merge(self):
        m = self.merge()
        self.ends("failed", m.run)
        self.assertTrue(m.check_after)
        self.assertIn("full checks next", m.build_line())

    def test_an_old_list_of_unbuilt_merges_goes(self):
        self.commit(".agents/unbuilt", f"{'a' * 40} all 71 wave-speed\n")
        self.git("push", "-q", "origin", "main")
        m = self.merge()
        m.c.known_tags = lambda: []
        m.track_unbuilt("72")
        self.assertFalse((self.repo / ".agents" / "unbuilt").exists())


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

    def test_one_scripts_logs_dont_push_out_anothers(self):
        logs = self.repo / "build" / "logs"
        logs.mkdir(parents=True)
        (logs / "agent-build-20260101-000000.log").write_text("")
        os.utime(logs / "agent-build-20260101-000000.log", (1, 1))
        for i in range(core.KEPT_LOGS + 5):
            (logs / f"agent-park-20260102-{i:06d}.log").write_text("")
        core.prune_logs(logs)
        self.assertTrue((logs / "agent-build-20260101-000000.log").exists())
        self.assertEqual(len(list(logs.iterdir())), core.KEPT_LOGS + 1)


if __name__ == "__main__":
    unittest.main()
