"""What Pipe and agents start for Grip's CI builds: load finished ones to this computer, or commit one's STLs.

    python tools/release/ci_runs.py load          the newest finished CI build, into ci/<n>/
    python tools/release/ci_runs.py load 12       build 12
    python tools/release/ci_runs.py load --new    the newest finished build, if it is newer than the ones here
    python tools/release/ci_runs.py commit 12     commit the STLs of build 12 to its feature branch, in CI, or for a build
                                                  of main to a new branch with a PR

Pipe runs load --new every few minutes while its "Load CI builds" switch is on (.agents/hooks/load-ci-builds). Of
several that finished while the PC was off it loads only the newest, and it does nothing when there is nothing to load.

With --latest a build goes directly into ci/ (ci/orca_slicer/...) and replaces the one that was loaded there
before. Folders of single builds (ci/12/) and files that didn't come from a build stay.

commit runs only when Olex asks for it (.agents/hooks/commit-stls). It starts .github/workflows/commit-stls.yml,
waits for it and says what it committed. The work is done on GitHub, so it doesn't matter which branch is checked
out here. ci_build.py does the downloading and comparing for both.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / ".agents" / "py"))
from core import Ctx, Finish, die  # noqa: E402

CI_BUILD = REPO / "tools" / "release" / "ci_build.py"
BUILDS = REPO / "ci"
SLUG = "oleroma/Grip"
BUILD_WORKFLOW = "fallback.yml"
COMMIT_WORKFLOW = "commit-stls.yml"
LATEST = "latest.json"  # in ci/, for --latest: {"build", "newest" ever loaded there, "files"}
TEMPORARY = ".temporary"  # in the folder of a build that was only unpacked for --latest
RETRY_SECONDS = 3600   # after a download that failed
FIND_RUN_TRIES = 20
TITLE = "Commit STLs"  # of the workflow's messages for Olex
STLS_BRANCH = "stls-build-%d"  # the workflow makes it for a build of main


def finished_builds(releases, runs):
    """{number: branch} of the draft builds whose CI run passed. While a run uploads its zips, its draft is there
    already, with only some of them."""
    passed = {r["run_number"]: r["head_branch"] for r in runs if r["conclusion"] == "success"}
    numbers = [int(r["tag_name"][6:]) for r in releases
               if r["draft"] and r["tag_name"].startswith("build/") and r["tag_name"][6:].isdigit()]
    return {n: passed[n] for n in numbers if n in passed}


def to_load(finished, here):
    """The build load --new downloads: the newest finished one, or None when it isn't newer than those here."""
    newest = max(finished, default=0)
    return newest if newest > max(here, default=0) else None


def tried_lately(marker):
    return marker.exists() and time.time() - marker.stat().st_mtime < RETRY_SECONDS


def shows_in_pipe():
    return os.name == "nt" or bool(os.environ.get("PIPE_APP"))


def read_github(path):
    """The answer of GitHub, or None when it gave none."""
    r = subprocess.run(["gh", "api", path], capture_output=True, text=True, encoding="utf-8")
    return json.loads(r.stdout) if r.returncode == 0 else None


def read_finished():
    """finished_builds from GitHub, or None when it didn't answer."""
    releases = read_github("repos/%s/releases?per_page=100" % SLUG)
    runs = read_github("repos/%s/actions/workflows/%s/runs?per_page=100" % (SLUG, BUILD_WORKFLOW))
    return None if releases is None or runs is None else finished_builds(releases, runs["workflow_runs"])


def read_latest(builds):
    file = builds / LATEST
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else {"build": 0, "newest": 0, "files": []}


def replace_latest(builds, number):
    """Puts the files of ci/<number>/ directly into ci/, and deletes what the last build put there
    and this one doesn't have."""
    folder, last = builds / str(number), read_latest(builds)
    files = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.suffix in (".stl", ".3mf", ".zip"))
    # Both lists while it works, so a try that stopped halfway leaves nothing behind that no list has.
    state = {"build": number, "newest": last["newest"], "files": sorted({*files, *last["files"]})}
    (builds / LATEST).write_text(json.dumps(state), encoding="utf-8")
    for name in files:
        (builds / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(folder / name, builds / name)
    for name in set(last["files"]) - set(files):
        (builds / name).unlink(missing_ok=True)
        for parent in (builds / name).parents:
            if parent == builds or any(parent.iterdir()):
                break
            parent.rmdir()
    state.update(newest=max(number, last["newest"]), files=files)
    (builds / LATEST).write_text(json.dumps(state), encoding="utf-8")
    if (folder / TEMPORARY).exists():
        shutil.rmtree(folder)


def load_new(latest):
    """Says nothing and fails nothing without a network or a new build: Pipe runs it again."""
    finished = read_finished() if CI_BUILD.exists() else None
    if not finished:
        return
    if latest:
        here = [read_latest(BUILDS)["newest"]]
    else:
        here = [int(p.parent.name) for p in BUILDS.glob("*/build.json") if p.parent.name.isdigit()]
    number = to_load(finished, here)
    if number is None:
        return
    marker = BUILDS / (".tried-%d" % number)
    if tried_lately(marker):
        return
    BUILDS.mkdir(parents=True, exist_ok=True)
    marker.touch()
    # Its own process, since the load ends with its own result.
    if subprocess.run([sys.executable, "-B", __file__, "load", str(number), *(["--latest"] if latest else [])]).returncode == 0:
        marker.unlink()


def load(c, number, latest):
    if shows_in_pipe():
        c.start_record("load-build", ["Download"], window=False)
        c.set_record(number=str(number or ""), command=[
            "hooks/load-ci-builds", *([str(number)] if number else []), *(["--latest"] if latest else [])])
        c.step("Download")
    if not CI_BUILD.exists():
        die("The branch that is checked out has no tools/release/ci_build.py yet: merge main into it.")
    finished = read_finished()
    if finished is None:
        die("GitHub didn't answer.")
    number = number or max(finished, default=None)
    if number not in finished:
        die("No finished CI build%s on GitHub. There: %s." % (
            " %d" % number if number else "", ", ".join(map(str, sorted(finished))) or "none"))
    c.set_record(number=str(number), branch=finished[number])
    had_it = (BUILDS / str(number) / "build.json").exists()
    r = c.run([sys.executable, "-B", CI_BUILD, "get", number])
    if not r.ok:
        c.status("❌ Build %d didn't download." % number)
        die(*r.err.strip().splitlines()[-1:])
    if latest:
        if not had_it:
            (BUILDS / str(number) / TEMPORARY).touch()
        try:
            replace_latest(BUILDS, number)
        except PermissionError as e:
            c.status("❌ Build %d couldn't replace the last one: a file is open." % number)
            die("Close the program that has %s open, then load it again." % e.filename)
        c.status("📥 Build %d is on the PC, in ci." % number)
        raise Finish("done", "%d files are in %s" % (len(read_latest(BUILDS)["files"]), BUILDS))
    c.status("📥 Build %d is on the PC, in ci/%d." % (number, number))
    raise Finish("done", r.out.strip().splitlines()[-1])


def message(annotations):
    """What the workflow has to say to Olex, from the annotations of its job."""
    return next((a["message"] for a in annotations if a.get("title") == TITLE), "")


def open_pr(c, number):
    """The link of the PR with the STLs of a build of main: opens it, unless it's open. None when the workflow committed
    to a feature branch, or nothing. It isn't opened in CI: GitHub lets Actions open PRs only with a setting."""
    branch = STLS_BRANCH % number
    ahead = c.api("repos/%s/compare/main...%s" % (SLUG, branch))
    if not ahead or not ahead["ahead_by"]:
        return None
    pulls = "repos/%s/pulls" % SLUG
    there = c.api("%s?state=open&head=%s:%s" % (pulls, SLUG.split("/")[0], branch))
    if there:
        return there[0]["html_url"]
    return c.api(pulls, method="POST", check=True, msg="The STLs are on %s, but its PR didn't open: start it again." % branch,
                 fields={"base": "main", "head": branch, "title": "STLs of build %d" % number,
                         "body": "The STLs of build %d whose shape differs from main's, committed by Commit STLs." % number}
                 )["html_url"]


def commit(c, number):
    if shows_in_pipe():
        c.start_record("commit-stls", ["Start", "Commit in CI"], window=False)
        c.set_record(number=str(number), command=["hooks/commit-stls", str(number)])
        c.step("Start")
    runs = "repos/%s/actions/workflows/%s/runs?event=workflow_dispatch&per_page=20" % (SLUG, COMMIT_WORKFLOW)
    before = c.api(runs)
    if before is None:
        die("GitHub doesn't have %s on main, or didn't answer." % COMMIT_WORKFLOW)
    newest = max((r["id"] for r in before["workflow_runs"]), default=0)
    c.api("repos/%s/actions/workflows/%s/dispatches" % (SLUG, COMMIT_WORKFLOW), method="POST",
          fields={"ref": "main", "inputs[build]": number}, check=True)
    run = None
    for _ in range(FIND_RUN_TRIES):
        time.sleep(3)
        run = next((r for r in (c.api(runs) or {}).get("workflow_runs", [])
                    if r["id"] > newest and r["display_title"] == "Commit STLs from build %d" % number), None)
        if run:
            break
    if not run:
        die("Started it on GitHub, but couldn't find its run: %s" % c.url("/actions"))

    ended = []

    def stop_on_cancel():
        if c.cancelled() and not ended:
            subprocess.run(["gh", "api", "-X", "POST", "repos/%s/actions/runs/%d/cancel" % (SLUG, run["id"])],
                           capture_output=True)

    c.cleanups.append(stop_on_cancel)
    c.step("Commit in CI")
    c.link("CI run", run["html_url"])
    c.status("⏳ Committing the STLs of build %d: [CI run](%s)" % (number, run["html_url"]))
    passed = c.wait_run(run["id"], on_poll=c.check_cancel, every=5)
    ended.append(True)
    # A job's id is also the id of its check run, which has the annotations.
    text = next(filter(None, (message(c.api("repos/%s/check-runs/%d/annotations" % (SLUG, job["id"])) or [])
                              for job in c.run_jobs(run["id"]))), "")
    if not passed:
        c.status("❌ The STLs of build %d weren't committed." % number)
        die(text or "The CI run failed: %s" % run["html_url"])
    pr = open_pr(c, number)
    c.status("✅ " + (text or "Done: [CI run](%s)" % run["html_url"]) + (" [PR to merge](%s)" % pr if pr else ""))
    raise Finish("done", text)


def main():
    def build(text):
        return int(text.removeprefix("build/"))

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    loading = commands.add_parser("load")
    loading.add_argument("build", nargs="?", type=build)
    loading.add_argument("--new", action="store_true")
    loading.add_argument("--latest", action="store_true")
    commands.add_parser("commit").add_argument("build", type=build)
    args = parser.parse_args()
    if args.command == "commit":
        c = Ctx("commit-stls")
        c.main(lambda: commit(c, args.build))
    elif args.new:
        load_new(args.latest)
    else:
        c = Ctx("load-ci-builds")
        c.main(lambda: load(c, args.build, args.latest))


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    main()
