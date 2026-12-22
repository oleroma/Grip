"""agent-build, step 3: build the feature branch.

A PC build posts its result on the feature's PR when it ends, so the thread agent watching that PR
wakes up. It installs the build (agent-install); a failed install is reported in the summary but
doesn't fail the build. Every PC build publishes its files as a pre-release on its build/<n> tag,
as the CI fallback does, so Obtainium on the phone can install it; once the build is installed, that
upload runs in the background. Builds don't run the full checks: agent-check runs them once, before
the merge. Before it builds, it stops with "other-build" when the repo's newest build came from
another branch whose PR is still open (--replace builds anyway), and with "workflow-change" when
the branch changed only pipeline files or documentation (only Olex passes --force).

Usage:
  agent-build pc <branch> [--replace] [--force]      on the PC, in D:\\dev\\<repo>
  agent-build ci <branch> [--replace] [--force]      in the cloud: builds <branch> in CI
  agent-build auto <branch> --pc-online|--pc-offline ends "use-pc", or "pc-offline" when the PC is off
Without <branch> it builds what's checked out where it runs.
"""

import re
import shutil
import sys
from pathlib import Path

from core import Ctx, Finish, die, spawn_detached

USAGE = ("Usage: agent-build pc|ci <branch> [--replace] [--force] | "
         "agent-build auto <branch> --pc-online|--pc-offline [--replace] [--force]")
PC_STEPS = ["Queue", "Prepare", "Quick tests", "Build number", "Build", "Install", "Publish"]
KEPT_BUILDS = 4
VERSION_RE = re.compile(r"^[A-Za-z0-9._+-]+$")


class Build:
    def __init__(self, ctx, args):
        self.c = ctx
        self.replace = False
        self.force = False
        self.pc_state = ""
        self.flags = []
        self.branch = ""
        self.mode = args[0] if args else ""
        for a in args[1:]:
            if a == "--replace":
                self.replace = True
                self.flags.append(a)
            elif a == "--force":
                self.force = True
                self.flags.append(a)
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
            self.mode = c.pick_mode(self.branch, self.pc_state, "build")
            c.mode = self.mode
        if self.mode not in ("pc", "ci"):
            die(USAGE)
        if self.branch:
            c.git("fetch", "origin", self.branch, msg=f"Couldn't fetch {self.branch}.")
            if self.mode == "pc":
                c.branch = self.branch
                c.sha = c.git("rev-parse", f"origin/{self.branch}")
                c.report = lambda text: c.report_pr("PC build", text)
                c.start_record("build", PC_STEPS)
                c.checkout_branch(self.branch)
                c.hand_on("build", "pc", *self.flags)
            # CI builds what's pushed: no checkout, so Pipe can start one while the PC builds another.
            c.branch = self.branch
            c.head = f"origin/{self.branch}"
        {"pc": self.build_pc, "ci": self.build_ci}[self.mode]()

    # Guards

    def contains(self, old, new):
        """Whether <new> has <old> in its history. None when GitHub couldn't say."""
        cmp = self.c.api(f"repos/{self.c.slug}/compare/{old}...{new}")
        if not isinstance(cmp, dict) or "status" not in cmp:
            return None
        return cmp["status"] in ("ahead", "identical")

    def guard_other_build(self, sha):
        """Stops with other-build when the newest build is another open feature's, which Olex may
        still be testing. A build that failed left nothing to test, so it doesn't count. When GitHub
        can't answer, it stops too: replacing his build by mistake costs more than a build that waits."""
        c = self.c
        if self.replace:
            return
        tags = c.build_tags()
        if not tags:
            return
        published = c.published_numbers()
        if published is None:
            raise Finish("other-build", "Couldn't read the builds on GitHub, so it isn't clear whether the newest one belongs to another open feature. Not built.",
                         "Run agent-build again; if Olex says the newest build may be replaced, add --replace.")
        here = self.newest_here()
        newest = next(((n, s) for n, s in tags if n in published or s[:7] == here), None)
        if newest is None:
            return
        n, last = newest
        if self.contains(last, sha) or self.contains(last, "main"):
            return
        prs = c.api(f"repos/{c.slug}/pulls?state=open&per_page=100")
        if not isinstance(prs, list):
            raise Finish("other-build",
                         f"Couldn't check whether the newest build, build/{n}, belongs to another open feature (GitHub didn't answer). Not built.",
                         "Run agent-build again; if Olex says build/{n} may be replaced, add --replace.".replace("{n}", str(n)))
        for pr in prs:
            inside = self.contains(last, pr["head"]["sha"])
            if inside or inside is None:
                what = "came from" if inside else "may have come from"
                raise Finish("other-build",
                             f"The newest build, build/{n}, {what} {pr['head']['ref']} (PR #{pr['number']}: {c.url('/pull/' + str(pr['number']))}), which is still open.",
                             "Olex may still be testing it; this build would replace it on the phone. Not built.",
                             "Ask Olex. If he says to go on, run agent-build again with --replace.")

    def newest_here(self):
        """The short commit of the newest build made on this PC, which may not be published yet."""
        f = self.c.build_dir / "builds" / ".newest-build"
        return f.read_text().strip().rpartition("-")[2] if f.exists() else ""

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
        """(n, version) of the newest pre-release CI built of <sha> (its ci-build status), or None."""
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
        self.c.gh("release", "download", f"build/{n}", "-R", self.c.slug, "-D", str(folder), check=True,
                  msg=f"Couldn't download the files of build/{n}.")
        self.files = sorted(p for p in folder.iterdir() if p.is_file())
        if not self.files:
            die(f"The build/{n} pre-release has no files.")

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
            shutil.copy2(f, c.build_dir / f.name)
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
        c.branch = c.branch or os_branch()
        c.count_rounds(c.branch)
        c.start_record("build", PC_STEPS)
        c.take_lock(c.git("rev-parse", "--short=7", "HEAD"))
        c.sha = c.git("rev-parse", "HEAD")
        commit = c.sha[:7]
        c.set_record(commit=commit, branch=c.branch)
        c.step("Prepare")
        self.guard_workflow_change()
        self.guard_other_build(c.sha)
        c.warn_own_checks()
        what = c.what_emoji()
        c.warn_unbuilt(c.sha)
        if "🤖" not in what:
            c.status(f"🔨🖥️{what} Building on the PC.")
        elif phone_count(c) > 0:
            c.status(f"🔨🖥️{what} Building on the PC, installing to the phone.")
        else:
            c.status(f"🔨🖥️{what} Building on the PC. Phone is offline: connect it before the build ends to have it installed.")
        c.step("Prepare", "done")

        ci = self.ci_build_release(c.sha)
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
            c.step("Build number")
            r = c.run([sys.executable, "-B", str(c.agents_dir / "py"), "build-number"])
            if not r.ok or not r.out.strip().isdigit():
                die("Couldn't get a build number from GitHub. Not built.")
            number = r.out.strip()
            c.set_record(number=number)
            c.step("Build number", "done")
            if not c.run_hook("build", self.out_file, env={"BUILD_NUMBER": number}, step="Build"):
                c.status(f"❌{what} Build failed at {commit}.")
                c.checks_failed(f"Build failed at {commit}.", *c.tail)
            self.read_build_files()
        c.set_record(number=number, version=self.version)

        dest = c.build_dir / "builds" / f"{self.version}-{commit}"
        self.keep_builds(dest)
        rel_url = c.url(f"/releases/tag/build/{number}")
        if built_here:
            summary = [f"Built {self.version}-{commit}:"]
        else:
            summary = [f"Downloaded {self.version}-{commit} from its CI pre-release ({rel_url}), not built again:"]
        summary += [f"File: {c.build_dir / f.name}" for f in self.files]

        # Install it; a failed install doesn't fail the build.
        c.step("Install")
        r = c.run([sys.executable, "-B", str(c.agents_dir / "py"), "install", dest.name],
                  env={"PIPE_RUN_FILE": "", "PIPE_IN_BUILD": "1"})
        installed = r.ok
        away = []
        for line in r.out.splitlines():
            if line.startswith(("result: ", "status: ", "Installed build ", "Install of build ")):
                continue
            if line.startswith("log: "):
                if not installed:
                    summary.append(f"Install log: {line[5:]}")
            elif line.startswith("phone-away: "):
                away.append(line[len("phone-away: "):])
            elif line.strip():
                summary.append(line)
        c.step("Install", "done" if installed else "failed")
        emoji = "📲" if any(f.name.endswith(".apk") for f in self.files) else "🪟"

        c.step("Publish")
        c.link(f"build {number}", rel_url)
        if built_here:
            notes = c.run([sys.executable, "-B", str(c.agents_dir / "py"), "release-notes", c.sha, number,
                           f"PC build of {c.sha}"]).out.strip()
            up = [sys.executable, "-B", str(c.agents_dir / "py"), "upload-build", c.sha, number, self.version,
                  notes, *[str(dest / f.name) for f in self.files]]
            if installed and not away:
                # The record's Publish step ends when the upload does.
                spawn_detached(up, env={"UPLOAD_BACKGROUND": "1", "PIPE_RUN_FILE": str(c.record_file or "")})
                summary += [f"Publishing in the background: {rel_url}",
                            f"A failed upload is posted on the PR; its log is {c.build_dir}/logs/upload-build-*.log."]
                c.status(f"{emoji}📦 Build {number} installed, publishing: [build {number}]({rel_url})")
                c.set_record(background="Publish")
            elif c.run(up, env={"PIPE_RUN_FILE": "", "PIPE_IN_BUILD": "1"}).ok:
                summary.append(f"Published: {rel_url}")
                c.status(f"📦 Build {number} published, not installed: [build {number}]({rel_url})")
                c.step("Publish", "done")
            else:
                summary.append(f"Publishing the build failed (see {c.build_dir}/logs/upload-build-*.log).")
                c.status(f"❌ Build {number} built but not published (see the log).")
                c.step("Publish", "failed")
        else:
            summary.append("CI already published this build.")
            c.step("Publish", "skipped")
            if installed and not away:
                c.status(f"{emoji} Build {number} installed from CI: [build {number}]({rel_url})")
            else:
                c.status(f"📦 Build {number} not installed; it's published: [build {number}]({rel_url})")
        if away:
            summary.append("Not installed on the phone (the reason is above); it can get the build from the pre-release.")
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
        elif c.branch == "main":
            die("On main: run this on a feature branch.")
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
            die(f"The fallback run passed but no build/<n> tag is on this commit: {url}")
        raise Finish("done", f"Built in CI: {url}", "Full checks: before the merge (agent-check).", *c.release_lines(n))


def os_branch():
    import os
    return os.environ.get("PIPE_BRANCH") or os.environ.get("AGENT_BRANCH", "")


def phone_count(c):
    import shutil as sh
    if not sh.which("adb"):
        return 0
    out = c.run(["adb", "devices"]).out
    return sum(1 for line in out.splitlines()[1:] if line.split("\t")[-1:] == ["device"])


def main(args):
    ctx = Ctx("agent-build")
    ctx.main(lambda: Build(ctx, args).run())
