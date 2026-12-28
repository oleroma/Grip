"""parts: the apps a branch changed, so that only they are tested, built and installed.

A repo with more than one app lists its files in .agents/hooks/parts, one "<files> <app> ..." per line, such as
  android/*   apk
  tests/*     -
  *           exe
The first line that matches a changed file counts ("*" also matches "/", "-" is no app). A file no line matches
changes every app, and a file no build uses (changes.PIPELINE_PATTERNS) none. When nothing says which app
changed, as on main, it's all of them.

  python .agents/py parts [<commit>]   prints the apps changed since the branch left main, or since <commit>
"""

import fnmatch
import sys

import changes
import releases


def read(hooks):
    """[(files, [app, ...])] from the repo's list; empty when the repo has one app and no list."""
    f = hooks / "parts"
    lines = f.read_text(encoding="utf-8").splitlines() if f.exists() else []
    rules = [line.split() for line in lines if line.strip() and not line.startswith("#")]
    return [(files, [a for a in apps if a != "-"]) for files, *apps in rules]


def of_files(rules, files):
    """The apps these files belong to, in the list's order."""
    every = list(dict.fromkeys(a for _, apps in rules for a in apps))
    changed = set()
    for f in files:
        if not changes.pipeline_file(f):
            changed.update(next((apps for pattern, apps in rules if fnmatch.fnmatchcase(f, pattern)), every))
    return [a for a in every if a in changed] or every


def left_main(git, head="HEAD"):
    """The commit of main to compare a branch with: the last one the branch holds, or, once the branch is
    merged, main as it was before that merge. "" when it can't be found."""
    sha = git("rev-parse", head).strip()
    for line in git("rev-list", "--first-parent", "--merges", "--parents", f"{sha}..origin/main").splitlines():
        _, before, *merged = line.split()
        if sha in merged:
            return git("merge-base", sha, before).strip()
    return git("merge-base", sha, "origin/main").strip()


def changed_files(git, since=None):
    """The files changed since the branch left main, or since a commit. None are known on main itself, or when
    the commit can't be found. git is a function running git and returning its output, "" when it failed."""
    if not since:
        # A CI checkout holds only the branch's last commit: fetch the history to compare with.
        shallow = git("rev-parse", "--is-shallow-repository").strip() == "true"
        if shallow or not git("rev-parse", "--verify", "--quiet", "origin/main"):
            git("fetch", "--quiet", "--no-tags", *(["--unshallow"] if shallow else []), "origin",
                "+refs/heads/main:refs/remotes/origin/main")
        since = left_main(git)
    # core.quotePath would put quotes around a name with other than plain letters.
    return git("-c", "core.quotePath=false", "diff", "--name-only", since, "HEAD").splitlines() if since else []


def main(args):
    rules = read(releases.REPO / ".agents" / "hooks")
    if not rules:
        print("This repo has no list of its apps' files (.agents/hooks/parts).", file=sys.stderr)
        return 1

    def git(*a):
        rc, out = releases.sh("git", *a, quiet=True)
        return out if rc == 0 else ""

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(newline="\n")  # the hooks compare whole lines, also on Windows
    sys.stdout.write("".join(f"{a}\n" for a in of_files(rules, changed_files(git, *args[:1]))))
    return 0
