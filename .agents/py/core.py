"""One run of a pipeline command (Ctx), which every command starts from.

A command ends by printing "result: <word>", a short summary, a "next:" line and its log. Status
lines for Olex ("status: ...") show as they happen. Everything else, including each command run and
its output, goes to the command's log in build/logs/.

On the PC, a run also keeps a run record, <root>/.pipe/runs/<id>.json (root is the folder that
holds the repos, D:\\dev): its steps, status lines and result. The Pipe tray app shows these live
and cancels a run by making <id>.cancel next to it.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

import releases
import repo_settings
from base import EXIT_CODES, WINDOWS, Cmd, Finish, die, emit, hook_args, kill_tree
from changes import Changes
from github import GitHub
from pc import Pc
from records import Records

FAILED_ROUNDS_LIMIT = 3
TAIL_LINES = 30
CANCEL_POLL_SECONDS = 1
# How long a cancelled run lets a command (git, gh, adb) finish, so git isn't stopped halfway.
COMMAND_CANCEL_SECONDS = 15
KEPT_LOGS = 100  # per script
LOG_NAME = re.compile(r"-\d{8}-\d{6}\.(log|txt)$")

NEXT_STEPS = {
    ("*", "failed"): "Read the log, explain to Olex, stop.",
    ("agent-start", "other-agent"): "Another feature holds the repo. If your task changes only files no build uses, run agent-start --continue <name>. Otherwise make no branch or edits: work out the task, ask Olex what you need, then whether to wait for that feature to merge or send the task to its thread.",
    ("*", "checks-failed"): "Fix it, commit (agent-commit), and run the same build or check again.",
    ("*", "cancelled"): "Olex stopped it in Pipe: wait for him.",
    ("*", "other-build"): "Tell Olex which build of which feature it would replace. If he says go on, build again with --replace.",
    ("*", "workflow-change"): "Olex tests pipeline changes himself: tell him what changed and how to test it, and don't run it. agent-merge accepts it without a build.",
    ("agent-check", "main-broken"): "Main is broken: fix it now, without asking (AGENTS.md step 5).",
    ("*", "conflicts"): "Resolve them, then run {script} again.",
    ("agent-merge", "needs-testing"): "Ask Olex with a decision card: build and test again (recommended), or merge now. Build: step 3, and agent-merge again once he says it works. Merge now: agent-merge --unbuilt.",
    ("agent-merge", "run-checks"): "Post the merge message, then run agent-check auto <branch> --pc-online|--pc-offline (or pc, ci where Olex said so) on the merged branch: it's the same code as main. Don't wait for Olex.",
    ("agent-merge", "not-built"): "Ask Olex with a decision card: build first (recommended), or merge now. Build: step 3. Merge now, or he already said so: agent-merge --unbuilt.",
    ("agent-merge", "needs-checks"): "Ask Olex with a decision card: run the full checks first (recommended), or merge now. Checks: agent-check auto <branch> --pc-online|--pc-offline (or pc, ci where Olex said so), then agent-merge again. Merge now, or he already said so: agent-merge --unbuilt.",
    ("agent-merge", "not-released"): "Tell Olex it can merge once modules sends the released engine to this app, stop. --unbuilt doesn't change this.",
    ("agent-merge", "stuck"): "Show Olex the files, ask what to do, stop.",
    ("*", "stuck"): "Tell Olex what keeps failing, stop.",
    ("*", "no-build"): "Nothing to build or publish in a library repo: run the full checks (agent-check) instead.",
    ("*", "local-only"): "Nothing was published. A release is made only when Olex asks, the repo's own way.",
    ("agent-build", "step-missing"): "Tell Olex which step has to run first.",
    ("agent-light", "done"): "Tell Olex in one line which mode the PC builds in now.",
    ("agent-on-the-go", "done"): "Tell Olex in one line whether on the go is on.",
    ("*", "use-ci"): "Run the command above yourself, not in the PC session.",
    ("*", "use-pc"): "Hand the feature's PC session the command above (.agents/docs/pc.md).",
    ("*", "pc-offline"): "Tell Olex the PC is offline and wait for it. Run it with ci instead only when he says so.",
}


def prune_logs(folder):
    """Keeps the newest KEPT_LOGS run logs of each script in build/logs/ (<script>-<date>-<time>.log or
    .txt), so one that runs all day (agent-park) doesn't push out the builds' logs."""
    logs = {}
    for f in folder.iterdir():
        if LOG_NAME.search(f.name):
            try:
                logs.setdefault(LOG_NAME.sub("", f.name), []).append((f.stat().st_mtime, f))
            except OSError:
                continue
    for of_script in logs.values():
        for _, f in sorted(of_script, key=lambda x: x[0])[:-KEPT_LOGS]:
            try:
                f.unlink()
            except OSError:
                # Still open in another run, or already gone.
                continue


class Ctx(Records, Pc, GitHub, Changes):
    """One run of one command: the repo, its log, its status lines and its result."""

    def __init__(self, script):
        self.script = script
        self.agents_dir = Path(__file__).resolve().parent.parent
        self.started = time.time()
        # PIPE_REPO: Pipe runs its own copy of the pipeline on another repo (park).
        top = subprocess.run(["git", "-C", os.environ.get("PIPE_REPO") or str(self.agents_dir), "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True)
        if top.returncode != 0:
            print(f"result: failed\n{self.agents_dir} isn't in a git repo.", flush=True)
            sys.exit(1)
        self.repo = Path(top.stdout.strip())
        self.build_dir = self.repo / "build"
        self.hooks = self.repo / ".agents" / "hooks"
        (self.build_dir / "logs").mkdir(parents=True, exist_ok=True)
        prune_logs(self.build_dir / "logs")
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.log_file = self.build_dir / "logs" / f"{script}-{stamp}.log"
        self._log = open(self.log_file, "a", encoding="utf-8", errors="replace")
        self._log_lock = threading.Lock()
        # The folder that holds the repos (D:\\dev); PIPE_ROOT when this runs in a worktree under build/.
        self.root = Path(os.environ.get("PIPE_ROOT") or self.repo.parent)
        self.lock_file = self.root / ".build-lock"
        self.light_file = self.root / ".build-light"
        self.on_the_go_file = self.root / ".on-the-go"
        self.bash = os.environ.get("PIPE_BASH") or shutil.which("bash") or "bash"
        # The id this run writes into the build lock: under Git Bash the bash shim's PID, which
        # lock_holder_alive asks bash about.
        self.lock_pid = int(os.environ.get("PIPE_SHIM_PID") or os.getpid())
        self.finished = False
        self.tail = []
        self.notes = []
        self.mode = ""
        self.branch = ""
        self.sha = ""
        # The commit a run is about: HEAD, or origin/<branch> for a CI run, which needs no checkout.
        self.head = "HEAD"
        self.cleanups = []
        self.report = None
        self.rounds_file = None
        # The program running now, and how long a cancel lets it go on before it's stopped.
        self.child = None
        self.child_grace = 0
        self._tags = None
        self.priority = 0
        self.light = False
        self.helpers_before = None
        self._repo_settings = None
        self._local_builds = None
        self.record = None
        self.record_file = None
        self.cancel_file = None
        self.cancel_seen = False
        self.slug = self._slug()

    # Logging and output

    def log(self, text):
        with self._log_lock:
            self._log.write(text if text.endswith("\n") else text + "\n")
            self._log.flush()

    def status(self, line):
        """A status line for Olex (AGENTS.md "Status lines"), posted by the agent as it shows."""
        emit(f"status: {line}")
        self.log(f"status: {line}")
        if self.record is not None:
            self.record["status"].append(line)
            self.save_record()

    def out(self, line):
        """A line on the command's own output (not a status line)."""
        emit(line)
        self.log(line)

    # Running programs

    def run(self, args, check=False, cwd=None, env=None, input=None, msg=None, log_output=True,
            cancel_grace=COMMAND_CANCEL_SECONDS):
        """Runs a program and returns its Cmd. check stops the run with msg (or the error) when it
        fails. A cancel stops the program after cancel_grace seconds."""
        self.check_cancel()
        self.log("+ " + shlex.join(str(a) for a in args))
        full_env = None
        if env:
            full_env = dict(os.environ)
            full_env.update(env)
        try:
            # Its own process group outside Windows, so kill_tree stops it and not this script.
            with subprocess.Popen([str(a) for a in args], cwd=str(cwd or self.repo), env=full_env,
                                  stdin=None if input is None else subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                  creationflags=self.priority if WINDOWS else 0,
                                  start_new_session=not WINDOWS) as p:
                self.child_grace = cancel_grace
                self.child = p
                try:
                    out, err = p.communicate(input)
                except BaseException:
                    kill_tree(p)
                    raise
                finally:
                    self.child = None
            result = Cmd(p.returncode, out, err)
        except FileNotFoundError:
            result = Cmd(127, "", f"{args[0]}: not found")
        if log_output:
            if result.out.strip():
                self.log(result.out.rstrip("\n"))
            if result.err.strip():
                self.log(result.err.rstrip("\n"))
        if result.rc != 0:
            self.log(f"(exit {result.rc})")
        self.check_cancel()
        if check and not result.ok:
            die(msg or f"{args[0]} {args[1] if len(args) > 1 else ''} failed: {(result.err or result.out).strip()[-400:]}")
        return result

    def git(self, *args, check=True, msg=None, cwd=None):
        r = self.run(["git", *args], check=check, msg=msg, cwd=cwd)
        return r.out.strip() if r.ok else ""

    def git_ok(self, *args, cwd=None):
        return self.run(["git", *args], cwd=cwd).ok

    def gh(self, *args, check=False, msg=None):
        return self.run(["gh", *args], check=check, msg=msg)

    def api(self, path, method=None, fields=None, typed=None, check=False, msg=None):
        """gh api (REST: cloud sessions can't reach GraphQL). Returns the parsed answer, or None
        when the call failed (and check is off)."""
        args = ["gh", "api"]
        if method:
            args += ["-X", method]
        args.append(path)
        for k, v in (fields or {}).items():
            args += ["-f", f"{k}={v}"]
        for k, v in (typed or {}).items():
            args += ["-F", f"{k}={v}"]
        r = self.run(args, check=check, msg=msg)
        if not r.ok:
            return None
        text = r.out.strip()
        if not text:
            return {}
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None

    def api_retry(self, path, tries=5, wait=10):
        for i in range(tries):
            answer = self.api(path)
            if answer is not None:
                return answer
            if i < tries - 1:
                time.sleep(wait)
        return None

    def _slug(self):
        url = subprocess.run(["git", "-C", str(self.repo), "remote", "get-url", "origin"],
                             capture_output=True, text=True).stdout.strip()
        return releases.parse_slug(url)

    @property
    def owner(self):
        return self.slug.split("/")[0]

    def url(self, path=""):
        return f"https://github.com/{self.slug}{path}"

    # The end of a run

    def next_step(self, word):
        for key in ((self.script, word), ("*", word)):
            if key in NEXT_STEPS:
                return NEXT_STEPS[key].format(script=self.script)
        return ""

    def finish(self, word, lines):
        """Prints the result, runs the cleanups and the report, and exits."""
        self.finished = True
        if self.cancelled():
            word = "cancelled"
            lines = ["Olex cancelled it in Pipe."]
            self.status("🛑 Cancelled.")
        out = [f"result: {word}", *lines]
        nxt = self.next_step(word)
        if nxt:
            out.append(f"next: {nxt}")
        out.append(f"log: {self.log_file}")
        text = "\n".join(out)
        emit(text)
        self.log(text)
        if word == "done" and self.rounds_file:
            self.rounds_file.unlink(missing_ok=True)
        self.stop_light_helpers()
        for fn in reversed(self.cleanups):
            try:
                fn()
            except Exception:
                self.log(traceback.format_exc())
        self.end_record(word, lines)
        if self.report:
            try:
                self.report(text)
            except Exception:
                self.log(traceback.format_exc())
        self._log.close()
        sys.exit(EXIT_CODES.get(word, 3))

    def main(self, fn):
        """Runs a command's body: Finish ends it with its result, anything else fails it. A command
        Pipe started (PIPE_APP) always gets a run record, so Pipe shows it, whatever it is."""
        try:
            part_of_build = os.environ.get("PIPE_IN_BUILD")
            if os.environ.get("PIPE_APP") and not os.environ.get("PIPE_RUN_FILE") and not part_of_build:
                self.start_record(self.script.removeprefix("agent-"), ["Run"], window=False)
                self.step("Run")
            fn()
            raise Finish("done")
        except Finish as f:
            self.finish(f.word, f.lines)
        except KeyboardInterrupt:
            self.finish("cancelled", ["Interrupted."])
        except Exception:
            self.log(traceback.format_exc())
            self.finish("failed", [f"Unexpected error: {traceback.format_exc().strip().splitlines()[-1]}",
                                   "The traceback is in the log."])

    # Cancelling (PC runs: the Pipe app, or Ctrl+C in the console window)

    def cancelled(self):
        if self.cancel_seen:
            return True
        if self.cancel_file is not None and self.cancel_file.exists():
            self.cancel_seen = True
        return self.cancel_seen

    def check_cancel(self):
        if self.cancelled() and not self.finished:
            raise Finish("cancelled")

    def _watch_cancel(self):
        while not self.finished and not self.cancelled():
            time.sleep(CANCEL_POLL_SECONDS)
        if self.finished:
            return
        self.log("Cancel asked for: stopping the running step.")
        while not self.finished:
            child, grace = self.child, self.child_grace
            if child is not None:
                try:
                    child.wait(grace)
                except subprocess.TimeoutExpired:
                    kill_tree(child)
            time.sleep(CANCEL_POLL_SECONDS)

    # Hooks

    def run_hook(self, name, out_file, *args, env=None, step=None):
        """Runs .agents/hooks/<name> with bash, its output streamed to <out_file> and the log.
        On failure self.tail holds its last lines for the result. Returns True when it passed."""
        if self.mode == "pc":
            self.pc_limits()
        if step:
            self.step(step)
        out_file = Path(out_file)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        cmd = [self.bash, *hook_args([self.hooks / name, *args])]
        self.log("+ " + shlex.join(cmd))
        full_env = dict(os.environ)
        full_env.update(env or {})
        kwargs = {}
        if WINDOWS:
            kwargs["creationflags"] = self.priority
        else:
            kwargs["start_new_session"] = True
        lines = []
        with open(out_file, "w", encoding="utf-8", errors="replace") as f:
            self.child_grace = 0
            self.child = subprocess.Popen(cmd, cwd=str(self.repo), env=full_env, stdout=subprocess.PIPE,
                                          stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **kwargs)
            for raw in self.child.stdout:
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                if self.progress_line(step, line):
                    continue
                f.write(line + "\n")
                f.flush()
                self.log(line)
                lines.append(line)
                if len(lines) > 400:
                    del lines[:200]
            rc = self.child.wait()
            self.child = None
        self.tail = []
        self.end_parts(step, "cancelled" if self.cancelled() else "failed" if rc else "done")
        self.check_cancel()
        if rc != 0:
            self.log(f"(hook {name} exit {rc})")
            self.tail = [f"Last lines of {name}:"] + [f"  {l}" for l in lines[-TAIL_LINES:]]
            if step:
                self.step(step, "failed")
            return False
        if step:
            self.step(step, "done")
        return True

    def hook_output(self, out_file):
        return Path(out_file).read_text(encoding="utf-8", errors="replace").splitlines()

    # Failed rounds, per branch, counted in .git

    def count_rounds(self, branch):
        """Counts this script's failed rounds in a row on <branch>. Each script has its own count: a build
        that passes doesn't start the count of failed full checks over."""
        if branch:
            path = self.git("rev-parse", "--path-format=absolute", "--git-path",
                            f"{self.script}-failed-rounds-{branch.replace('/', '-')}", check=False)
            self.rounds_file = Path(path) if path else None

    def checks_failed(self, *lines):
        n = 0
        if self.rounds_file:
            try:
                n = int(self.rounds_file.read_text().strip() or 0)
            except (OSError, ValueError):
                n = 0
            n += 1
            self.rounds_file.write_text(f"{n}\n")
        if self.script == "agent-check" and self.on_main(self.sha or self.git("rev-parse", self.head)):
            raise Finish("main-broken", *lines)
        if n >= FAILED_ROUNDS_LIMIT:
            self.status(f"🧱 Failed {n} rounds in a row: stopped.")
            raise Finish("stuck", *lines, f"Failed {n} rounds in a row: tell Olex what keeps failing and stop.")
        raise Finish("checks-failed", *lines)

    # The repo's build settings

    def repo_settings(self):
        """The repo's build settings from origin/main (repo_settings.py), read once per run."""
        if self._repo_settings is None:
            import repo_settings
            self.git("fetch", "-q", "origin", "main", check=False)
            self._repo_settings = repo_settings.read(lambda *a, **k: self.git(*a, **k))
        return self._repo_settings

    def local_builds(self):
        """True if the repo's PC builds stay on the PC (.agents/hooks/local-builds on origin/main): no tag
        or pre-release, so GitHub knows nothing of such a build. Its CI builds are draft releases, without tags."""
        if self._local_builds is None:
            self.git("fetch", "-q", "origin", "main", check=False)
            self._local_builds = self.git_ok("cat-file", "-e", "origin/main:.agents/hooks/local-builds")
        return self._local_builds

    def pick_mode(self, branch, pc_state, kind="build"):
        """For "auto" (AGENTS.md step 3): where the repo's build settings say (repo_settings.py: the
        repo's own choice, else the one for every repo, else the PC). Returns "ci" when this run goes on in CI; otherwise ends the run."""
        where = repo_settings.where(self.repo_settings(), kind)
        if where == "ci" or (where == "pc-or-ci" and pc_state == "--pc-offline"):
            self.log(f"Build settings: {kind} {'in CI' if where == 'ci' else 'in CI while the PC is off'}.")
            return "ci"
        if pc_state not in ("--pc-online", "--pc-offline"):
            die('auto needs --pc-online or --pc-offline: the PC is online when your device list shows its folder with Remote Control state "served".')
        if pc_state == "--pc-online":
            cmd = f"bash .agents/{self.script} pc" + (f" {branch}" if branch else "")
            raise Finish("use-pc", f'This runs on the PC: hand the PC session "{cmd}".')
        raise Finish("pc-offline", "The PC is offline, so nothing ran.")
