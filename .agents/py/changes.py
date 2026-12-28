"""What a branch changed, and which merges main holds without a build (.agents/unbuilt)."""

import fnmatch
import re

import parts
from base import die

# Files no build uses (see .agents/docs/pipeline.md): fnmatch patterns, where * also matches "/".
PIPELINE_PATTERNS = (".agents/*", ".github/workflows/*", "*.md", "docs/*", ".gitignore",
                     ".gitattributes", ".claude/*", ".gitstat/*", "LICENSE*")


def pipeline_file(path):
    return any(fnmatch.fnmatchcase(path, p) for p in PIPELINE_PATTERNS)


class Changes:
    """The part of a run (core.Ctx) that reads the branch."""

    def require_feature_branch(self):
        r = self.run(["git", "symbolic-ref", "--quiet", "--short", "HEAD"])
        if not r.ok:
            before = self.git("rev-parse", "--abbrev-ref", "@{-1}", check=False)
            die("Not on a branch: a PC build or check leaves the folder on the commit it ran on.",
                f"Go back with: git switch {before}" if before and before != "HEAD" else "")
        self.branch = r.out.strip()
        if self.branch == "main":
            die("On main: run this on a feature branch.")

    def branch_changes(self):
        """The files this branch's own commits changed since main, without what merges of main brought in."""
        base = parts.left_main(lambda *a: self.git(*a, check=False), self.head)
        if not base:
            return []
        out = self.git("log", "--first-parent", "--no-merges", "--format=", "--name-only", f"{base}..{self.head}", check=False)
        return sorted({line for line in out.splitlines() if line.strip()})

    def only_pipeline_changes(self):
        changes = self.branch_changes()
        return bool(changes) and all(pipeline_file(f) for f in changes), changes

    def on_main(self, sha):
        """True once <sha> is merged into main."""
        return self.git_ok("merge-base", "--is-ancestor", sha, "origin/main")

    def warn_own_checks(self):
        hooks = [f.rsplit("/", 1)[1] for f in self.branch_changes()
                 if f in (".agents/hooks/quick-test", ".agents/hooks/full-check", ".agents/hooks/build")]
        if hooks:
            self.status(f"⚠️ This branch changes its own checks ({' '.join(hooks)}): they run as changed. Look at that change before trusting a pass.")

    def stage_all(self):
        self.git("add", "-A")
        staged = self.git("diff", "--cached", "--name-only", check=False).splitlines()
        if any(f.startswith("build/") for f in staged):
            self.git("reset", "-q", "--", "build/")
            die("Files under build/ were about to be committed, so build/ isn't gitignored. Tell Olex.")

    def conflict_markers(self, files):
        left = []
        for f in files:
            p = self.repo / f
            if p.is_file() and re.search(r"^(<<<<<<<|>>>>>>>)( |$)", p.read_text(encoding="utf-8", errors="replace"), re.M):
                left.append(f)
        return left

    # Parts, emoji and merges without a build

    def parts(self):
        """The apps this branch changed (parts.py); empty when the repo has only one."""
        rules = parts.read(self.hooks)
        return parts.of_files(rules, parts.changed_files(lambda *a: self.git(*a, check=False))) if rules else []

    def what_emoji(self):
        """🤖 an Android APK, 🪟 Windows files, both when the branch builds both."""
        parts = self.parts()
        if not parts:
            return "🤖" if (self.repo / "gradlew").exists() else "🪟"
        return ("🤖" if "apk" in parts else "") + ("🪟" if any(p != "apk" for p in parts) else "")

    def replaces(self, files):
        """True if a build of this branch would replace a build with these files where Olex tests it: on
        the phone when both have an APK, on the PC when both have something else."""
        parts = self.parts()
        return not parts or any((p == "apk") == f.endswith(".apk") for p in parts for f in files)

    def build_parts(self):
        return ",".join(self.parts()) or "all"

    def covers(self, commit, parts, unbuilt_commit, unbuilt_parts):
        if not self.git_ok("merge-base", "--is-ancestor", unbuilt_commit, commit):
            return False
        have = parts.split(",")
        return all(p in have for p in unbuilt_parts.split(","))

    def unbuilt_lines(self, ref):
        r = self.run(["git", "show", f"{ref}:.agents/unbuilt"])
        return [line.rstrip() for line in r.out.splitlines() if line.strip()] if r.ok else []

    def warn_unbuilt(self, commit):
        if self.local_builds():
            return
        self.git("fetch", "-q", "origin", "main", check=False)
        parts = self.build_parts()
        pub = self.main_build()
        left = []
        for line in self.unbuilt_lines("origin/main"):
            fields = line.split(" ", 3)
            if len(fields) < 3:
                continue
            c, p, n = fields[:3]
            title = fields[3] if len(fields) > 3 else ""
            if self.covers(commit, parts, c, p):
                continue
            if pub and self.git_ok("merge-base", "--is-ancestor", c, pub):
                continue
            left.append(f"[PR #{n}]({self.url(f'/pull/{n}')}) {title} ({p})")
        if left:
            self.status(f"⚠️ Merged without a build and not in this one: {', '.join(left)}")
