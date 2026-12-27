"""agent-build, step 3: build the feature branch.

A PC build posts its result on the feature's PR when it ends, so the thread agent watching that PR
wakes up. It installs the build (agent-install); a failed install is reported in the summary but
doesn't fail the build. Every PC build publishes its files as a pre-release on its build/<n> tag,
as the CI fallback does, so Pipe on the phone can install it. The upload runs in the background, unless
the phone needs it. Builds don't run the full checks: agent-check runs them once, before
the merge. Before it builds, it stops with "other-build" when the newest build of the same app came
from another branch whose PR is still open (--replace builds anyway), and with "workflow-change" when
the branch changed only pipeline files or documentation (only Olex passes --force).

A repo whose build takes long can split it into steps, so Olex checks each one's result before the
next (.agents/hooks/build-steps, one "<id> <name>" per line, in order). --step <id> runs one, on the
PC: the build hook gets it as BUILD_STEP. Every step but the last takes no build number, installs
nothing and publishes nothing; the last one ends like a whole build. A step starts only when the one
before it has finished, and running a step again means the ones after it have to run again too.

A repo with .agents/hooks/local-builds keeps its PC builds on the PC: they put nothing on GitHub (no
build/<n> tag, no pre-release). A CI build goes into a draft release, also without a tag, so there
"agent-build ci main" builds main as it is on GitHub. Elsewhere agent-publish builds main.

While on the go is on (agent-on-the-go), a PC build ends "use-ci"; with --anyway it builds.

Usage:
  agent-build pc <branch> [--replace] [--force] [--step <id>] [--anyway]   on the PC, in D:\\dev\\<repo>
  agent-build ci <branch> [--replace] [--force]      in the cloud: builds <branch> in CI
  agent-build auto <branch> --pc-online|--pc-offline ends "use-pc", or "pc-offline" when the PC is off
Without <branch> it builds what's checked out where it runs.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from base import WINDOWS, Finish, die, now_iso, write_json
from core import Ctx

USAGE = ("Usage: agent-build pc <branch> [--replace] [--force] [--step <id>] [--anyway] | agent-build ci <branch> [--replace] [--force] | "
         "agent-build auto <branch> --pc-online|--pc-offline [--replace] [--force] [--step <id>]")
PC_STEPS = ["Queue", "Prepare", "Quick tests", "Build number", "Build", "Install", "Publish"]
STEPS_FILE = ".agents/hooks/build-steps"
KEPT_BUILDS = 4
CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200
VERSION_RE = re.compile(r"^[A-Za-z0-9._+-]+$")


def parse_steps(text):
    """[(id, name)] from a build-steps file; # starts a comment."""
    lines = [line.strip() for line in text.splitlines()]
    return [(line.split()[0], line.partition(" ")[2].strip() or line) for line in lines if line and not line.startswith("#")]


def step_record(build_dir, step):
    """What the last finished run of a step was: {"run", "branch", "commit", "ended"}."""
    return Path(build_dir) / "steps" / f"{step}.json"


class Build:
    def __init__(self, ctx, args):
        self.c = ctx
        self.replace = False
        self.force = False
        self.anyway = False
        self.pc_state = ""
        self.flags = []
        self.branch = ""
        self.mode = args[0] if args else ""
        self.only = ""  # --step: the one step to run
        rest = iter(args[1:])
        for a in rest:
            if a == "--step":
                self.only = next(rest, "")
                if not self.only or self.only.startswith("-"):
                    die(USAGE)
                self.flags += [a, self.only]
            elif a == "--replace":
                self.replace = True
                self.flags.append(a)
            elif a == "--force":
                self.force = True
                self.flags.append(a)
            elif a == "--anyway":
                self.anyway = True
            elif a in ("--pc-online", "--pc-offline"):
                self.pc_state = a
            elif a.startswith("-") or self.branch:
                die(USAGE)
            else:
                self.branch = a
        self.files = []
        self.version = ""
        self.out_file = ctx.build_dir / "logs" / "build-output.txt"

    def run(self):
        c = self.c
        c.mode = self.mode
        if not (c.hooks / "build").exists():
            raise Finish("no-build", "This repo has no build (no .agents/hooks/build): its tests are the full checks. Run agent-check (step 5).")
        if self.mode == "auto":
            if not self.branch:
                die(USAGE)
            self.mode = c.pick_mode(" ".join([self.branch, *self.flags]), self.pc_state, "build")
            c.mode = self.mode
        if self.mode not in ("pc", "ci"):
            die(USAGE)
        if self.only and self.mode == "ci":
            die("A single step runs only on the PC, where the steps before it left their files.")
        if self.mode == "pc" and not self.anyway:
            flags = [f for f in ("--replace", "--force") if f in self.flags]
            c.stop_on_the_go(" ".join(["agent-build ci", self.branch or handed_branch(), *flags]),
                             "CI builds every step at once." if self.only else "",
                             "" if c.local_builds() else "Pipe installs it once its 📦 line shows.")
        if self.branch:
            c.git("fetch", "origin", self.branch, msg=f"Couldn't fetch {self.branch}.")
            if self.mode == "pc":
                c.branch = self.branch
                c.sha = c.git("rev-parse", f"origin/{self.branch}")
                c.report = lambda text: c.report_pr("PC build", text)
                self.start_record(f"origin/{self.branch}")
                c.checkout_branch(self.branch, step=bool(self.only))
                c.hand_on("build", "pc", *self.flags)
            # CI builds what's pushed: no checkout, so Pipe can start one while the PC builds another.
            c.branch = self.branch
            c.head = f"origin/{self.branch}"
        {"pc": self.build_pc, "ci": self.build_ci}[self.mode]()

    # Steps

    def start_record(self, ref):
        """The run record, with the steps of <ref> for a run of one step."""
        c = self.c
        self.steps = parse_steps(c.git("show", f"{ref}:{STEPS_FILE}", check=False))
        names = dict(self.steps)
        if self.only and self.only not in names:
            have = ", ".join(names) or "none"
            die(f"{self.branch or 'This branch'} has no build step {self.only} (it has: {have}).")
        self.partial = bool(self.only) and self.only != self.steps[-1][0]
        whole = [s for s in PC_STEPS if s != "Publish" or not c.local_builds()]
        c.start_record("build", PC_STEPS[:3] + [names[self.only]] if self.partial else whole)
        if self.only:
            c.set_record(build_step=names[self.only])

    def check_step(self):
        """Stops a step whose step before it has no finished run on this branch, and says which run's
        files it goes on from. Whether those files still match is the build hook's to check."""
        c = self.c
        at = [i for i, _ in self.steps].index(self.only) if self.only else 0
        if not at:
            return
        this, (before_id, before) = self.steps[at][1], self.steps[at - 1]
        try:
            used = json.loads(step_record(c.build_dir, before_id).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raise Finish("step-missing", f"{this} needs {before} first: there's no finished run of it to go on from.")
        if used["branch"] != c.branch:
            raise Finish("step-missing", f"{this} needs {before} of {c.branch}: the last finished run of it was on {used['branch']}.")
        c.set_record(uses={"step": before, **used})
        when = datetime.fromisoformat(used["ended"].replace("Z", "+00:00")).astimezone().strftime("%d %b %H:%M")
        c.status(f"🔗 {this} uses {before} from the run that ended {when}, at {used['commit']}.")

    def forget_steps(self):
        """Forgets the finished runs this one replaces: its own step's and those of the steps after it."""
        ids = [i for i, _ in self.steps]
        for i in ids[ids.index(self.only) if self.only else 0:]:
            step_record(self.c.build_dir, i).unlink(missing_ok=True)

    def close_steps(self):
        c = self.c
        for i in [self.only] if self.only else [i for i, _ in self.steps]:
            path = step_record(c.build_dir, i)
            path.parent.mkdir(parents=True, exist_ok=True)
            write_json(path, {"run": c.record["id"], "branch": c.branch, "commit": c.sha[:7], "ended": now_iso()})

    def build_step(self, commit):
        """Runs one step that isn't the last: only its files, no build number, install or upload."""
        c = self.c
        name = dict(self.steps)[self.only]
        if not c.run_hook("build", self.out_file, env={"BUILD_STEP": self.only}, step=name):
            c.status(f"❌ {name} failed at {commit}.")
            c.checks_failed(f"{name} failed at {commit}.", *c.tail)
        self.close_steps()
        after = self.steps[[i for i, _ in self.steps].index(self.only) + 1]
        c.status(f"✅ {name} done at {commit}. Check them, then run {after[1]}.")
        raise Finish("done", f"{name} done at {commit}.", *self.hook_notes(),
                     f"Next step: {after[1]} (agent-build pc {c.branch} --step {after[0]}).")

    def hook_notes(self):
        """The build hook's "note: <text>" lines, for the summary."""
        return [line[len("note: "):] for line in self.c.hook_output(self.out_file) if line.startswith("note: ")]

    # Guards

    def contains(self, old, new):
        """Whether <new> has <old> in its history. None when GitHub couldn't say."""
        cmp = self.c.api(f"repos/{self.c.slug}/compare/{old}...{new}")
        if not isinstance(cmp, dict) or "status" not in cmp:
            return None
        return cmp["status"] in ("ahead", "identical")

    def guard_other_build(self, sha):
        """Stops with other-build when the newest build this one would replace is another open
        feature's, which Olex may still be testing. A build that failed left nothing to test, and one of
        the other apps (.agents/hooks/parts) isn't replaced, so neither counts. When GitHub
        can't answer, it stops too: replacing his build by mistake costs more than a build that waits."""
        c = self.c
        if self.replace:
            return
        if c.local_builds():
            here = self.newest_here()
            tags, published = [(self.local_number() - 1, here)] if here else [], {}
        else:
            tags = c.build_tags()
            published = c.published_builds() if tags else {}
        if not tags:
            return
        if published is None:
            raise Finish("other-build", "Couldn't read the builds on GitHub, so it isn't clear whether the newest one belongs to another open feature. Not built.",
                         "Run agent-build again; if Olex says the newest build may be replaced, add --replace.")
        here = self.newest_here()
        newest = next(((n, s) for n, s in tags
                       if (c.replaces(published[n]) if n in published else s[:7] == here)), None)
        if newest is None:
            return
        n, last = newest
        if self.contains(last, sha) or self.contains(last, "main"):
            return
        prs = c.own_prs()
        if prs is None:
            raise Finish("other-build",
                         f"Couldn't check whether the newest build, build/{n}, belongs to another open feature (GitHub didn't answer). Not built.",
                         "Run agent-build again; if Olex says build/{n} may be replaced, add --replace.".replace("{n}", str(n)))
        for pr in prs:
            inside = self.contains(last, pr["head"]["sha"])
            if inside or inside is None:
                what = "came from" if inside else "may have come from"
                raise Finish("other-build",
                             f"The newest build of the same app, build/{n}, {what} {pr['head']['ref']} (PR #{pr['number']}: {c.url('/pull/' + str(pr['number']))}), which is still open.",
                             "Olex may still be testing it; this build would replace it on the phone. Not built.",
                             "Ask Olex. If he says to go on, run agent-build again with --replace.")

    def newest_here(self):
        """The short commit of the newest build made on this PC, which may not be published yet."""
        f = self.c.build_dir / "builds" / ".newest-build"
        return f.read_text().strip().rpartition("-")[2] if f.exists() else ""

    def local_number(self):
        """The next build number of a repo whose PC builds stay on the PC: one after the highest of its CI
        builds and of build/builds/, whose folders are named <version>-<commit> with the number ending the
        version."""
        folders = (self.c.build_dir / "builds").glob("*-*")
        numbers = [re.search(r"(\d+)-[0-9a-f]+$", d.name) for d in folders if d.is_dir()]
        in_ci = [n for n, _ in self.c.build_tags()]
        return max([int(m.group(1)) for m in numbers if m] + in_ci, default=0) + 1

    def guard_workflow_change(self):
        if self.force:
            return
        only, changes = self.c.only_pipeline_changes()
        if only:
            raise Finish("workflow-change",
                         f"Not built: {self.c.git('rev-parse', '--short=7', self.c.head)} changed only pipeline files or documentation since main:",
                         *changes,
                         "Olex tests these himself. Tell him in the thread what changed and how to test it; don't run it.",
                         "agent-merge accepts this branch without a new build.")

    # Build files

    def read_build_files(self):
        for line in self.c.hook_output(self.out_file):
            if not line.startswith("build-file: "):
                continue
            rest = line[len("build-file: "):]
            if " " not in rest:
                die(f"Bad build-file line from the build hook: {line}")
            rel, v = rest.rsplit(" ", 1)
            path = self.c.repo / rel
            if not path.is_file():
                die(f"Build file not found: {rel}")
            self.files.append(path)
            if not self.version:
                self.version = v
        if not self.files:
            die('The build hook printed no "build-file: <path> <version>" line.')

    def ci_build_release(self, sha):
        """(n, version) of the newest published build CI made of <sha> (its ci-build status), or None."""
        c = self.c
        statuses = c.api(f"repos/{c.slug}/commits/{sha}/statuses?per_page=100") or []
        if not any(s.get("state") == "success" and s.get("context") == "ci-build" for s in statuses):
            return None
        for n, s in c.build_tags():
            if s != sha:
                continue
            rel = c.release(n)
            if rel and rel.get("assets") and VERSION_RE.match(rel.get("name") or ""):
                return str(n), rel["name"]
        return None

    def fetch_ci_build(self, n, folder):
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        if not self.c.download_build(n, folder):
            die(f"Couldn't download the files of build/{n}.")
        self.files = sorted(p for p in folder.iterdir() if p.is_file())
        if not self.files:
            die(f"Build {n} has no files.")

    def keep_builds(self, dest):
        """build/builds/<version>-<commit>/ per build, the newest files also in build/. Keeps the last
        4 builds, plus the newest build of each part (and the newest on main) they don't have, so
        agent-install still finds a part that hasn't been rebuilt for a while."""
        c = self.c
        builds = c.build_dir / "builds"
        dest.mkdir(parents=True, exist_ok=True)
        for f in self.files:
            shutil.copy2(f, dest / f.name)
        newest = builds / ".newest"
        if newest.exists():
            for old in newest.read_text().splitlines():
                if old.strip():
                    (c.build_dir / old.strip()).unlink(missing_ok=True)
        for f in self.files:
            # From dest: a hook may have written the file right in build/, where it can't be copied onto itself.
            kept = c.build_dir / f.name
            if not (kept.exists() and kept.samefile(f)):
                shutil.copy2(dest / f.name, kept)
        newest.write_text("".join(f"{f.name}\n" for f in self.files))
        (builds / ".newest-build").write_text(dest.name + "\n")
        c.git("fetch", "-q", "origin", "main", check=False)
        seen, seen_main = set(), set()
        folders = sorted((d for d in builds.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime, reverse=True)
        for i, d in enumerate(folders, 1):
            version, _, commit = d.name.rpartition("-")
            keep = i <= KEPT_BUILDS
            on_main = c.git_ok("merge-base", "--is-ancestor", commit, "origin/main")
            for f in d.iterdir():
                if not f.is_file():
                    continue
                part = f.name.replace(version, "")
                if part not in seen:
                    seen.add(part)
                    keep = True
                if on_main and part not in seen_main:
                    seen_main.add(part)
                    keep = True
            if not keep:
                shutil.rmtree(d, ignore_errors=True)
        c.git("worktree", "prune", check=False)

    # PC

    def build_pc(self):
        c = self.c
        c.report = lambda text: c.report_pr("PC build", text)
        c.branch = c.branch or handed_branch()
        self.start_record("HEAD")
        if not self.partial:
            c.count_rounds(c.branch)
        c.take_lock(c.git("rev-parse", "--short=7", "HEAD"))
        c.sha = c.git("rev-parse", "HEAD")
        commit = c.sha[:7]
        c.set_record(commit=commit, branch=c.branch)
        c.step("Prepare")
        if not self.partial:
            self.guard_workflow_change()
            self.guard_other_build(c.sha)
        self.check_step()
        c.warn_own_checks()
        what = c.what_emoji()
        c.warn_unbuilt(c.sha)
        if self.only:
            c.status(f"🔨🖥️{what} {dict(self.steps)[self.only]}: running this step on the PC.")
        else:
            c.status(f"🔨🖥️{what} Building on the PC.")
        c.step("Prepare", "done")

        local = c.local_builds()
        ci = None if self.steps or local else self.ci_build_release(c.sha)
        built_here = ci is None
        number = ""
        if ci:
            number, self.version = ci
            for s in ("Quick tests", "Build number", "Build"):
                c.step(s, "skipped")
            self.fetch_ci_build(number, c.build_dir / "logs" / "ci-build")
        else:
            if (c.hooks / "quick-test").exists():
                if not c.run_hook("quick-test", self.out_file, step="Quick tests"):
                    c.status(f"❌{what} Quick tests failed at {commit}.")
                    c.checks_failed(f"Quick tests failed at {commit}. Not built.", *c.tail)
            else:
                c.step("Quick tests", "skipped")
            self.forget_steps()
            if self.partial:
                self.build_step(commit)
            c.step("Build number")
            if local:
                number = str(self.local_number())
            else:
                r = c.run([sys.executable, "-B", str(c.agents_dir / "py"), "build-number"])
                if not r.ok or not r.out.strip().isdigit():
                    die("Couldn't get a build number from GitHub. Not built.")
                number = r.out.strip()
            c.set_record(number=number)
            c.step("Build number", "done")
            if not c.run_hook("build", self.out_file, env={"BUILD_NUMBER": number, "BUILD_STEP": self.only}, step="Build"):
                c.status(f"❌{what} Build failed at {commit}.")
                c.checks_failed(f"Build failed at {commit}.", *c.tail)
            self.read_build_files()
        c.set_record(number=number, version=self.version)

        dest = c.build_dir / "builds" / f"{self.version}-{commit}"
        self.keep_builds(dest)
        if built_here:
            self.close_steps()
        rel_url = c.build_url(number, {} if built_here else c.release(number) or {})
        if built_here:
            summary = [f"Built {self.version}-{commit}:"]
        else:
            summary = [f"Downloaded {self.version}-{commit} from its CI build ({rel_url}), not built again:"]
        summary += [f"File: {c.build_dir / f.name}" for f in self.files]
        if built_here:
            summary += self.hook_notes()

        # Install it; a failed install doesn't fail the build.
        c.step("Install")
        r = c.run([sys.executable, "-B", str(c.agents_dir / "py"), "install", dest.name],
                  env={"PIPE_RUN_FILE": "", "PIPE_IN_BUILD": "1"}, cancel_grace=0)
        installed = r.ok
        for line in r.out.splitlines():
            if line.startswith(("result: ", "status: ", "Installed build ", "Install of build ", "Nothing installed on the PC from build ")):
                continue
            if line.startswith("log: "):
                if not installed:
                    summary.append(f"Install log: {line[5:]}")
            elif line.strip():
                summary.append(line)
        c.step("Install", "done" if installed else "failed")
        for_phone = any(f.name.endswith(".apk") for f in self.files)
        for_pc = any(not f.name.endswith(".apk") for f in self.files)
        # How the install went, for the status lines: a phone app is installed by Pipe on the phone.
        on_pc = "" if not for_pc else ", installed on the PC" if installed else ", not installed on the PC"

        if local:
            c.status(f"✅{what} Build {number} done, on the PC only.")
            raise Finish("done", *summary, "On the PC only: nothing was tagged or published.",
                         "Full checks: before the merge (agent-check).")

        c.step("Publish")
        c.link(f"build {number}", rel_url)
        if built_here:
            notes = c.run([sys.executable, "-B", str(c.agents_dir / "py"), "release-notes", c.sha, number,
                           f"PC build of {c.sha}"]).out.strip()
            up = [sys.executable, "-B", str(c.agents_dir / "py"), "upload-build", c.sha, number, self.version,
                  notes, *[str(dest / f.name) for f in self.files]]
            if installed and not for_phone:
                # The record's Publish step ends when the upload does.
                spawn_detached(up, env={"UPLOAD_BACKGROUND": "1", "PIPE_RUN_FILE": str(c.record_file or "")})
                summary += [f"Publishing in the background: {rel_url}",
                            f"A failed upload is posted on the PR; its log is {c.build_dir}/logs/upload-build-*.log."]
                c.status(f"🪟📦 Build {number} installed, publishing: [build {number}]({rel_url})")
                c.set_record(background="Publish")
            elif c.run(up, env={"PIPE_RUN_FILE": "", "PIPE_IN_BUILD": "1"}).ok:
                summary.append(f"Published: {rel_url}")
                c.status(f"📦 Build {number} published{on_pc}: [build {number}]({rel_url})")
                c.step("Publish", "done")
            else:
                summary.append(f"Publishing the build failed (see {c.build_dir}/logs/upload-build-*.log).")
                c.status(f"❌ Build {number} built but not published (see the log).")
                c.step("Publish", "failed")
        else:
            summary.append("CI already published this build.")
            c.step("Publish", "skipped")
            c.status(f"📦 Build {number} published by CI{on_pc}: [build {number}]({rel_url})")
        if built_here:
            summary.append("Full checks: before the merge (agent-check).")
        raise Finish("done", *summary)

    # Away from the PC

    def prepare_away(self):
        c = self.c
        if c.head == "HEAD":
            c.require_feature_branch()
            c.git("fetch", "origin", c.branch)
            if c.git("rev-parse", "HEAD") != c.git("rev-parse", f"origin/{c.branch}"):
                die(f"HEAD isn't what's pushed on origin/{c.branch}. Run agent-commit first.")
        elif c.branch == "main" and not c.local_builds():
            die("CI publishes what it builds, so main is built with agent-publish ci, when Olex asks to publish.")
        self.guard_workflow_change()
        sha = c.git("rev-parse", c.head)
        self.guard_other_build(sha)
        c.warn_unbuilt(sha)
        c.warn_own_checks()

    def build_ci(self):
        c = self.c
        self.prepare_away()
        c.count_rounds(c.branch)
        ok, run_id, url = c.run_fallback()
        if not ok:
            c.status(f"❌{c.what_emoji()} CI build failed: [CI run]({url})")
            failed = c.failed_steps(run_id)
            c.ci_tail(run_id)
            c.checks_failed(f"The CI build failed: {url}", f"Failed: {failed}", *c.tail)
        n = c.newest_build_tag(c.git("rev-parse", c.head))
        if not n:
            die(f"The fallback run passed but no build of this commit is on GitHub: {url}")
        checks = [] if c.branch == "main" else ["Full checks: before the merge (agent-check)."]
        raise Finish("done", f"Built in CI: {url}", *checks, *c.release_lines(n))


def spawn_detached(args, env=None):
    """Starts a process that outlives this run (the background upload). On Windows it gets a hidden
    console of its own, which every program it starts (git, gh) shares: a process with no console
    at all (DETACHED_PROCESS) would make each of them open a visible console window."""
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if WINDOWS:
        kwargs["creationflags"] = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    full_env = dict(os.environ)
    full_env.update(env or {})
    subprocess.Popen(args, env=full_env, **kwargs)


def handed_branch():
    """The branch of a run handed on to the branch's own scripts, or ""."""
    return os.environ.get("PIPE_BRANCH", "")


def main(args):
    ctx = Ctx("agent-build")
    ctx.main(lambda: Build(ctx, args).run())
