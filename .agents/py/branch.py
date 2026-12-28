"""agent-start, agent-commit and agent-merge: the feature branch's life (steps 1, 2 and 5)."""

import os
import re
import subprocess
import sys
from pathlib import Path

from base import Finish, die
from changes import pipeline_file
from core import Ctx
from pc import HANDED_ON_CANCEL_SECONDS

MAX_MERGE_ATTEMPTS = 3


# agent-start, step 1

START_USAGE = "Usage: agent-start [--continue] <feature-name>"


def start(c, args):
    """Makes the feature branch and opens a draft PR into main. Edits already made on main become
    the branch's first commit, with the latest main merged in. Run it again after resolving conflicts.
    A cloud thread opens on a branch of its own or on no branch: that counts as main while it holds no
    commits main doesn't have.
    --continue skips the check for other agents' draft PRs."""
    skip_check = bool(args) and args[0] == "--continue"
    if skip_check:
        args = args[1:]
    name = args[0] if args else ""
    if not name:
        die(START_USAGE)
    if not c.git_ok("check-ref-format", "--branch", name):
        die(f'"{name}" isn\'t a valid branch name.')
    if name == "main":
        die(f"Pick a feature name, not {name}.")
    c.git("fetch", "origin", "--prune")
    r = c.run(["git", "symbolic-ref", "--quiet", "--short", "HEAD"])
    current = r.out.strip() if r.ok else ""

    def publish():
        c.git("push", "-u", "origin", name)
        pr = c.api(f"repos/{c.slug}/pulls", method="POST",
                   fields={"base": "main", "head": name, "title": name, "body": "Work in progress by an agent."},
                   typed={"draft": "true"}, check=True, msg="Couldn't open the draft PR.")
        raise Finish("done", f"Branch {name} made, with main at {c.git('rev-parse', '--short', 'origin/main')} merged in.",
                     f"Draft PR: {pr.get('html_url', '')}")

    merge_head = Path(c.git("rev-parse", "--git-path", "MERGE_HEAD"))
    if not merge_head.is_absolute():
        merge_head = c.repo / merge_head
    # A cloud session may open on a branch that already has this name, without a commit yet: it still needs one.
    unstarted = current == name and not merge_head.exists() and not c.pr_number(name) \
        and c.git_ok("merge-base", "--is-ancestor", "HEAD", "origin/main")
    if current == name and not unstarted:
        if c.git_ok("ls-remote", "--exit-code", "origin", f"refs/heads/{name}"):
            if c.pr_number(name):
                die(f"{name} is already pushed: this is its feature branch.")
            # An earlier run pushed it, but GitHub didn't open its PR.
            publish()
        if merge_head.exists():
            files = c.git("diff", "--name-only", "--diff-filter=U", check=False).splitlines()
            left = c.conflict_markers(files)
            if left:
                raise Finish("conflicts", "Conflict markers are still in:", *left, f"Resolve them, then run agent-start {name} again.")
            c.stage_all()
            c.git("commit", "--no-edit")
        publish()
    if current != "main" and not c.git_ok("merge-base", "--is-ancestor", "HEAD", "origin/main"):
        die(f"{f'On {current}' if current else 'Not on a branch, and on a commit'}, with work that isn't on main. Start a feature from main.")
    if not skip_check:
        drafts = [f"#{p['number']} {p['head']['ref']} {p['html_url']}"
                  for p in c.own_prs() or [] if p.get("draft")]
        if drafts:
            raise Finish("other-agent", "Another feature holds the repo. Open draft PRs into main:", *drafts,
                         f"If this task isn't a feature, run agent-start --continue {name}.",
                         "Otherwise make no branch: ask Olex whether to wait for it to merge or to send this task to that feature's thread.")
    if not unstarted and (c.git_ok("show-ref", "--verify", "--quiet", f"refs/heads/{name}") or
                          c.git_ok("ls-remote", "--exit-code", "origin", f"refs/heads/{name}")):
        die(f"A branch named {name} already exists. Pick another name.")
    # The branch starts where the agent worked, with its edits, if any, as the first commit. GitHub
    # won't open a PR without a commit, so with no edits it starts with an empty one.
    if not unstarted:
        c.git("switch", "--no-track", "-c", name)
    c.stage_all()
    if c.git("diff", "--cached", "--name-only", check=False):
        c.git("commit", "-m", f"Start {name}")
    else:
        c.git("commit", "--allow-empty", "-m", f"Start {name}")
    if not c.git_ok("merge", "--no-edit", "origin/main"):
        files = c.git("diff", "--name-only", "--diff-filter=U", check=False).splitlines()
        raise Finish("conflicts", f"Merging the latest main into {name} conflicts in:", *files,
                     f"Resolve them, then run agent-start {name} again.")
    publish()


# agent-commit, step 2

def commit(c, args):
    """Commits all changes with the agent's message and pushes. --other: work unrelated to the
    feature; the message gets "Other: " in front, and release notes list it under "Other features"."""
    c.require_feature_branch()
    other = bool(args) and args[0] == "--other"
    if other:
        args = args[1:]
    message = args[0] if args else ""
    if not message:
        die('Usage: agent-commit [--other] "<message>"')
    if other:
        message = "Other: " + message.removeprefix("Other: ")
    c.stage_all()
    staged = c.git("diff", "--cached", "--name-only", check=False)
    added = ", ".join(c.git("diff", "--cached", "--name-only", "--diff-filter=A", check=False).splitlines())
    if staged:
        c.git("commit", "-m", message)
        committed = f"Committed {c.git('rev-parse', '--short', 'HEAD')}."
    else:
        committed = "Nothing new to commit."
    c.git("push", "origin", c.branch, msg=f"Couldn't push {c.branch}.")
    if staged:
        c.status(f"✏️ {message.splitlines()[0]}" + (f" · new: {added}" if added else ""))
    raise Finish("done", f"{committed} Pushed {c.branch}.")


# agent-merge, step 5

class Merge:
    """Brings the latest main into the feature branch, then merges the branch into main.
    --unbuilt: only when Olex chooses to merge without the missing build or checks. It changes nothing
    for a branch with only files no build uses, which needs neither. A branch that has its build, or
    needs none, only skips the checks. Otherwise the merge commit's title ends in
    "(unbuilt)" and the branch is listed in .agents/unbuilt, so every build warns about it until a
    later feature's build covers it.
    The full checks run after the merge, on the branch: it holds the main it merged into, so it's the same
    code. It then ends "run-checks". Two cases want them before the merge: a repo whose build settings say
    "merge": "check-first" (repo_settings.py), and a merge from Pipe, with no agent there to fix main.
    A repo whose settings say "merge": "free" merges without a build or checks, never asks and lists nothing.
    A repo whose builds stay on the PC (.agents/hooks/local-builds) needs only the checks: GitHub, and so
    this script in the cloud, can't tell whether it was built."""

    def __init__(self, c, args):
        self.c = c
        self.unbuilt = "--unbuilt" in args
        self.unchecked = False
        self.free = False
        self.check_first = False
        self.check_after = False
        c.require_feature_branch()
        base = c.git("rev-parse", "--path-format=absolute", "--git-path",
                     f"agent-merge-attempts-{c.branch.replace('/', '-')}")
        self.attempts_file = Path(base)
        self.files_file = Path(base + ".files")
        self.rules_file = Path(base + ".rules")

    def needs_build(self):
        """False in a library repo (no build hook) and where builds stay on the PC, out of GitHub's sight."""
        return (self.c.hooks / "build").exists() and not self.c.local_builds()

    def has_build(self, sha):
        return self.c.published_build(sha)

    def last_built(self):
        c = self.c
        base = c.git("merge-base", "HEAD", "origin/main")
        for sha in c.git("rev-list", "--first-parent", f"{base}..HEAD", check=False).split():
            if self.has_build(sha):
                return sha
        return ""

    def clean_merge(self, m):
        """True if merge commit <m> brought main into the branch without touching what the feature changed."""
        c = self.c
        if not c.git_ok("rev-parse", "-q", "--verify", f"{m}^2"):
            return False
        if not c.git_ok("merge-base", "--is-ancestor", f"{m}^2", "origin/main"):
            return False
        fork = c.git("merge-base", f"{m}^1", f"{m}^2")
        feature = set(c.git("diff", "--name-only", fork, f"{m}^1", check=False).splitlines())
        for f in c.git("diff", "--name-only", f"{m}^1", m, check=False).splitlines():
            if f and not pipeline_file(f) and f in feature:
                return False
        return True

    def built(self, test):
        c = self.c
        if test(c.git("rev-parse", "HEAD")):
            return True
        return self.clean_merge("HEAD") and test(c.git("rev-parse", "HEAD^1"))

    def built_but_pipeline(self, test):
        """True if the newest commit passing <test> is followed only by pipeline-only commits and
        clean merges of main."""
        c = self.c
        base = c.git("merge-base", "HEAD", "origin/main")
        last = next((sha for sha in c.git("rev-list", "--first-parent", f"{base}..HEAD", check=False).split() if test(sha)), "")
        if not last:
            return False
        for sha in c.git("rev-list", "--first-parent", f"{last}..HEAD", check=False).split():
            if c.git_ok("rev-parse", "-q", "--verify", f"{sha}^2"):
                if not self.clean_merge(sha):
                    return False
                continue
            files = c.git("diff-tree", "--no-commit-id", "--name-only", "-r", sha, check=False).splitlines()
            if any(f and not pipeline_file(f) for f in files):
                return False
        return True

    def passed(self, test):
        """True if the branch as it is now passes <test> (has its build, or its full checks), or only
        got commits since that no build uses."""
        return self.built(test) or self.built_but_pipeline(test)

    def track_unbuilt(self, n):
        """Updates .agents/unbuilt on the branch before the merge."""
        c = self.c
        path = c.repo / ".agents" / "unbuilt"
        parts = c.build_parts()
        old = c.unbuilt_lines("HEAD")
        if not self.needs_build():
            lines = []
        elif self.unbuilt:
            lines = list(old)
            if not any(line.split(" ")[2:3] == [n] for line in lines):
                title = (c.api(f"repos/{c.slug}/pulls/{n}") or {}).get("title", "")
                title = title.replace("\t", " ").replace("\n", " ")
                lines.append(f"{c.git('rev-parse', 'HEAD')} {parts} {n} {title}")
        else:
            built = self.last_built()
            pub = c.main_build()
            lines = []
            for line in old:
                f = line.split(" ", 3)
                if len(f) < 3:
                    continue
                if built and c.covers(built, parts, f[0], f[1]):
                    continue
                if pub and c.git_ok("merge-base", "--is-ancestor", f[0], pub):
                    continue
                lines.append(line)
        if lines == old:
            return
        if lines:
            path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
            c.git("add", str(path))
        else:
            c.git("rm", "-q", str(path))
        c.git("commit", "-q", "-m", "Update the list of merges without a build (.agents/unbuilt)")

    def build_line(self):
        c = self.c
        skipped = " · ⚠️ full checks skipped" if self.unchecked else " · 🔎 full checks next" if self.check_after else ""
        if self.unbuilt:
            return f"⚠️ Not built: listed in .agents/unbuilt{skipped}."
        if not (c.hooks / "build").exists():
            return f"📚 Library repo, no build{skipped}."
        if c.local_builds():
            return f"🖥️ Builds stay on the PC{skipped}."
        sha = self.last_built()
        if not sha and self.free:
            return "✅ Not built: this repo merges without a build."
        if not sha:
            return "🔧 Not built: pipeline or docs changes only."
        b = c.newest_build_tag(sha)
        rel = c.release(b) or {}
        body = rel.get("body", "") or ""
        where = "🖥️" if "PC build of" in body else "☁️"
        return f"🔨{where}{c.what_emoji()} [Build {b}]({c.build_url(b, rel)}) · 📦 published{skipped}"

    def merge_into_main(self):
        c = self.c
        n = c.pr_number(c.branch)
        if not n:
            die(f"No open PR from {c.branch} into main.")
        self.track_unbuilt(n)
        if c.git("rev-parse", "HEAD") != c.git("rev-parse", f"origin/{c.branch}"):
            c.git("push", "origin", c.branch)
        c.pr_ready(n)
        fields = {"merge_method": "merge"}
        if self.unbuilt:
            fields["commit_title"] = f"Merge pull request #{n} from {c.branch} (unbuilt)"
        if c.api(f"repos/{c.slug}/pulls/{n}/merge", method="PUT", fields=fields) is None:
            die(f"GitHub refused to merge PR #{n}, most likely because main moved meanwhile. Run agent-merge again.")
        old = self.rules_file.read_text().strip() if self.rules_file.exists() else ""
        for f in (self.attempts_file, self.files_file, self.rules_file):
            f.unlink(missing_ok=True)
        pr_url = c.url(f"/pull/{n}")
        c.status(f"🔀 Merged {c.branch}{', not built' if self.unbuilt else ''}: [PR #{n}]({pr_url})")
        c.status(self.build_line())
        rules = []
        if old and not c.git_ok("diff", "--quiet", old, "origin/main", "--", "AGENTS.md"):
            now = c.git("rev-parse", "--short=7", "origin/main")
            c.status(f"📜 The rules changed on main since this feature started: [changes]({c.url(f'/compare/{old[:7]}...{now}')}).")
            rules = [f"rules-changed: AGENTS.md changed on main since {old[:7]}. Read AGENTS.md again before more work."]
        # The PC's merge runs in a worktree under build/merge/: merge_pc moves the repo itself.
        back = [] if os.environ.get("PIPE_MERGE_WORKTREE") else [c.back_to_main(lock=False)]
        word = "run-checks" if self.check_after else "done"
        if self.unbuilt:
            raise Finish(word, f"Merged {c.branch} into main unbuilt: {pr_url}",
                         "Listed in .agents/unbuilt: every build warns about it until a later feature's build covers it.",
                         "The feature branch is kept.", *back, *rules)
        raise Finish(word, f"Merged {c.branch} into main: {pr_url}", "The feature branch is kept.", *back, *rules)

    def stop_test_engine(self):
        """Stops for a PR titled "TEST ...": modules opened it so Olex can try an engine that isn't released."""
        prs = self.c.own_prs()
        if prs is None:
            die("GitHub didn't answer, so the PR's title couldn't be read. Run agent-merge again.")
        for p in prs:
            if p["head"]["ref"] == self.c.branch and re.match(r"TEST\b", p["title"]):
                raise Finish("not-released", f"PR #{p['number']} holds an engine that modules hasn't released yet: {p['title']}")

    def run(self):
        c = self.c
        self.stop_test_engine()
        c.git("fetch", "origin")
        self.free = c.repo_settings().get("merge") == "free"
        self.check_first = c.repo_settings().get("merge") == "check-first" or bool(os.environ.get("PIPE_MERGE_WORKTREE"))
        # The main this feature started from: the merge says when AGENTS.md changed since.
        if not self.rules_file.exists() or not self.rules_file.read_text().strip():
            self.rules_file.write_text(c.git("merge-base", "HEAD", "origin/main") + "\n")
        merge_head = Path(c.git("rev-parse", "--git-path", "MERGE_HEAD"))
        if not merge_head.is_absolute():
            merge_head = c.repo / merge_head
        if merge_head.exists():
            # The run after the agent resolved conflicts.
            if self.files_file.exists():
                files = [f for f in self.files_file.read_text().splitlines() if f]
            else:
                files = c.git("diff", "--name-only", "--diff-filter=U", check=False).splitlines()
            left = c.conflict_markers(files)
            if left:
                raise Finish("stuck", "Conflict markers are still in:", *left)
            c.git("add", "-A", "--", *files)
            unmerged = c.git("diff", "--name-only", "--diff-filter=U", check=False)
            if unmerged:
                raise Finish("stuck", "Still unmerged:", unmerged)
            c.git("commit", "--no-edit")
            c.git("push", "origin", c.branch)
            self.files_file.unlink(missing_ok=True)
            if not self.free:
                raise Finish("needs-testing", "Conflicts resolved, committed and pushed.",
                             "Build again (step 3). Once Olex says it still works, run agent-merge again.")

        only, _ = c.only_pipeline_changes()
        if only or self.free:
            self.unbuilt = False
        skip = self.unbuilt or self.free
        if self.unbuilt and (not self.needs_build() or self.passed(self.has_build)):
            self.unbuilt = False
            self.unchecked = self.check_first and not self.passed(c.checked)
        if not skip and not only and self.needs_build() and not self.passed(self.has_build):
            raise Finish("not-built", f"{c.git('rev-parse', '--short', 'HEAD')} has no published build (a PC build's upload may still be running).",
                         "Build it (step 3) and have Olex test it, then run agent-merge again.")
        self.check_after = not self.check_first and not only and not self.free and not self.passed(c.checked)
        if self.check_first and not skip and not only and not self.passed(c.checked):
            raise Finish("needs-checks", f"{c.git('rev-parse', '--short', 'HEAD')} hasn't had its full checks.",
                         f"Run them with agent-check auto {c.branch} --pc-online|--pc-offline (AGENTS.md step 5), then run agent-merge again.")

        if c.git_ok("merge-base", "--is-ancestor", "origin/main", "HEAD"):
            self.merge_into_main()
        base = c.git("merge-base", "HEAD", "origin/main")
        ours = set(c.git("diff", "--name-only", base, "HEAD", check=False).splitlines())
        theirs = set(c.git("diff", "--name-only", base, "origin/main", check=False).splitlines())
        overlap = sorted(f for f in ours & theirs if f and not pipeline_file(f))
        if c.git_ok("merge", "--no-edit", "origin/main"):
            c.git("push", "origin", c.branch)
            if overlap and not skip:
                raise Finish("needs-testing", "Merged the latest main. It changed files this feature also changed:", *overlap,
                             "Build again (step 3). Once Olex says it still works, run agent-merge again.")
            if overlap and not self.free and self.needs_build():
                self.unbuilt = True  # its build doesn't hold main's changes to the same files
            self.merge_into_main()
        unmerged = c.git("diff", "--name-only", "--diff-filter=U", check=False).splitlines()
        if not unmerged:
            die("git merge failed without conflicts.")
        try:
            attempts = int(self.attempts_file.read_text().strip()) + 1
        except (OSError, ValueError):
            attempts = 1
        self.attempts_file.write_text(f"{attempts}\n")
        self.files_file.write_text("".join(f"{f}\n" for f in unmerged))
        if attempts > MAX_MERGE_ATTEMPTS:
            raise Finish("stuck", f"Conflicts again after {MAX_MERGE_ATTEMPTS} attempts, in:", *unmerged)
        raise Finish("conflicts", f"Conflicts (attempt {attempts} of {MAX_MERGE_ATTEMPTS}) in:", *unmerged,
                     "Resolve them, then run agent-merge again.")


def main_start(args):
    ctx = Ctx("agent-start")
    os.chdir(ctx.repo)
    ctx.main(lambda: start(ctx, args))


def main_commit(args):
    ctx = Ctx("agent-commit")
    os.chdir(ctx.repo)
    ctx.main(lambda: commit(ctx, args))


def merge_pc(c, args):
    """agent-merge pc <branch> [--unbuilt]: the merge started from Pipe on the PC. The repo there is
    never edited, so the branch is merged from a worktree in build/merge/, with the branch's own
    agent-merge. A merge that conflicts stops there: an agent resolves it in the cloud."""
    branch = next((a for a in args if not a.startswith("-")), "")
    flags = [a for a in args if a == "--unbuilt"]
    if not branch or branch == "main":
        die("Usage: agent-merge pc <branch> [--unbuilt]")
    c.branch = branch
    c.set_record(branch=branch)
    c.git("fetch", "origin", branch, "main", msg=f"Couldn't fetch {branch}.")
    remote = c.git("rev-parse", f"origin/{branch}")
    local = c.run(["git", "rev-parse", "-q", "--verify", f"refs/heads/{branch}"]).out.strip()
    if local and not c.git_ok("merge-base", "--is-ancestor", local, remote):
        die(f"The PC's local {branch} has commits that aren't on GitHub, so it isn't merged from here.",
            "Ask Olex what to do with them.")
    if c.git("symbolic-ref", "-q", "--short", "HEAD", check=False) == branch:
        # Git keeps a branch in one folder at a time: this one lets go of it for the merge.
        if c.git("status", "--porcelain", "--untracked-files=no", check=False):
            die(f"{c.repo} is on {branch} and has changes that aren't committed, so it isn't merged from here.",
                "Ask Olex what to do with them.")
        c.git("checkout", "-q", "--detach")

        def back_on_branch():
            if not c.git("symbolic-ref", "-q", "--short", "HEAD", check=False):
                c.git("switch", "-q", branch, check=False)

        c.cleanups.append(back_on_branch)
    wt = c.build_dir / "merge" / branch.replace("/", "-")
    if wt.exists():
        c.git("worktree", "remove", "--force", str(wt), check=False)
    c.git("worktree", "prune", check=False)
    c.git("worktree", "add", "-B", branch, str(wt), f"origin/{branch}", msg=f"Couldn't make a worktree for {branch}.")

    def remove_worktree():
        c.run(["git", "merge", "--abort"], cwd=wt)
        c.git("worktree", "remove", "--force", str(wt), check=False)

    c.cleanups.append(remove_worktree)
    cmd = [sys.executable, "-B", str(wt / ".agents" / "py"), "merge", *flags]
    env = dict(os.environ, PIPE_ROOT=str(c.root), PIPE_MERGE_WORKTREE="1")
    p = subprocess.Popen(cmd, cwd=str(wt), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL)
    c.child_grace = HANDED_ON_CANCEL_SECONDS
    c.child = p
    word, lines = "failed", []
    for raw in p.stdout:
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        c.log(line)
        if line.startswith("status: "):
            c.status(line[len("status: "):])
        elif line.startswith("result: "):
            word, lines = line[len("result: "):], []
        elif not line.startswith(("next: ", "log: ")):
            lines.append(line)
    p.wait()
    c.child = None
    if word != "done":
        # Its own log, with what git and gh said, goes away with the worktree.
        for f in sorted((wt / "build" / "logs").glob("agent-merge-*.log")):
            c.log(f"The merge's own log:\n{f.read_text(encoding='utf-8', errors='replace')}")
    if word in ("conflicts", "stuck", "needs-testing"):
        lines.append("Merging from Pipe stops here: ask the feature's agent to resolve it and merge.")
    if word == "done":
        remove_worktree()
        lines.append(c.back_to_main())
    raise Finish(word, *lines)


def main_park(args):
    """park: puts the PC repo's checkout back on main once what it holds is merged. Pipe runs it
    for an idle repo that isn't on main, so a merge done from the cloud lands on the PC too."""
    ctx = Ctx("agent-park")
    os.chdir(ctx.repo)

    def park():
        line = ctx.back_to_main()
        raise Finish("done" if "back on main" in line else "kept", line)

    ctx.main(park)


def main_merge(args):
    ctx = Ctx("agent-merge")
    os.chdir(ctx.repo)
    if args and args[0] == "pc":
        ctx.main(lambda: merge_pc(ctx, args[1:]))
    ctx.main(lambda: Merge(ctx, args).run())
