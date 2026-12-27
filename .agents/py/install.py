"""agent-install: installs a build made by agent-build pc, which runs this itself after building.
Run it on its own to install without building.

Usage: agent-install [<version>-<commit> | <n>]   on the PC, in D:\\dev\\<repo>
  no argument: the newest build; <version>-<commit>: that build from build/builds/;
  <n>: build n (a CI build too), downloaded from its build/<n> pre-release if not in build/builds/.
Runs the repo's install hook for the build files that aren't APKs: Pipe on the phone installs those
from GitHub. It ends "failed" when the hook failed.
"""

import os
import re
import shutil

import repo_settings
from base import Finish, die
from core import Ctx

STEPS = ["Find the build", "Install"]
VERSION_RE = re.compile(r"^[A-Za-z0-9._+-]+$")


class Install:
    def __init__(self, c, args):
        self.c = c
        self.build_id = args[0] if args else ""
        self.notes = []
        self.failed = False

    def find(self):
        c = self.c
        builds = c.build_dir / "builds"
        if not self.build_id:
            newest = builds / ".newest-build"
            if not newest.exists():
                die("No build to install yet: run agent-build pc first.")
            self.build_id = newest.read_text().splitlines()[0].strip()
        n = self.build_id.removeprefix("build/")
        if n.isdigit() and not c.local_builds():
            rel = c.release(n)
            if not rel:
                die(f"No build {n} on GitHub.")
            title = rel.get("name") or ""
            # The title becomes a folder name: without "/" it stays inside build/builds/.
            if not VERSION_RE.match(title):
                die(f"build/{n} has an odd title: {title}")
            commit = c.api(f"repos/{c.slug}/commits/build/{n}") or {}
            sha = commit.get("sha", "")
            if not sha:
                die(f"Couldn't find the commit of build/{n}.")
            self.build_id = f"{title}-{sha[:7]}"
            folder = builds / self.build_id
            if not folder.is_dir():
                folder.mkdir(parents=True)
                if not c.download_build(n, folder):
                    shutil.rmtree(folder, ignore_errors=True)
                    die(f"Couldn't download the files of build/{n}.")
        folder = builds / self.build_id
        if not folder.is_dir():
            have = " ".join(sorted(p.name for p in builds.iterdir())) if builds.is_dir() else ""
            die(f"No build {self.build_id} in build/builds/. Builds there: {have}")
        paths = sorted(p for p in folder.iterdir() if p.is_file())
        if not paths:
            die(f"Build {self.build_id} has no build files.")
        return paths

    def run(self):
        c = self.c
        c.mode = "pc"
        if not os.environ.get("PIPE_IN_BUILD"):
            c.start_record("install", STEPS, window=False)
            c.step("Find the build")
        paths = self.find()
        rs = c.repo_settings()
        skipped = [p for p in paths if not repo_settings.installs(rs, p.name)]
        if skipped:
            paths = [p for p in paths if p not in skipped]
            self.notes += [f"{p.name}: not installed (install is off in the build settings)." for p in skipped]
        c.set_record(version=self.build_id)
        c.step("Install")
        self.notes += [f"{p.name}: Pipe on the phone installs it." for p in paths if p.name.endswith(".apk")]
        paths = [p for p in paths if not p.name.endswith(".apk")]
        has_hook = (c.hooks / "install").exists()
        if not has_hook:
            self.notes += [f"{p.name}: the repo has no install hook, ask Olex whether to install it." for p in paths]
        if has_hook and paths:
            out = c.build_dir / "logs" / "install-output.txt"
            if not c.run_hook("install", out, self.build_id, *paths):
                self.notes.append("The install hook failed; see the log.")
                self.failed = True
            self.notes += [line[len("note: "):] for line in c.hook_output(out) if line.startswith("note: ")]
        if self.failed:
            c.status(f"❌ Install of build {self.build_id} failed.")
            raise Finish("failed", f"Install of build {self.build_id} failed:", *self.notes)
        what = "Installed" if has_hook and paths else "Nothing installed on the PC from"
        raise Finish("done", f"{what} build {self.build_id}:", *self.notes)


def main(args):
    ctx = Ctx("agent-install")
    ctx.main(lambda: Install(ctx, args).run())

