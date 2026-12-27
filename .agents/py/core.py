"""Shared helpers for the pipeline commands (the Python port of the old lib.sh).

A command ends by printing "result: <word>", a short summary, a "next:" line and its log. Status
lines for Olex ("status: ...") show as they happen. Everything else, including each command run and
its output, goes to the command's log in build/logs/.

On the PC, a run also keeps a run record, <root>/.pipe/runs/<id>.json (root is the folder that
holds the repos, D:\\dev): its steps, status lines and result. The Pipe tray app shows these live
and cancels a run by making <id>.cancel next to it.
"""

import fnmatch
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
from datetime import datetime, timezone
from pathlib import Path, PurePath

import releases

WINDOWS = os.name == "nt"
CREATE_NEW_CONSOLE = 0x00000010
CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200

# Result words that end a run with exit code 0 or 1; every other word exits 3.
EXIT_CODES = {"done": 0, "failed": 1}
FAILED_ROUNDS_LIMIT = 3
TAIL_LINES = 30
KEPT_RUN_RECORDS = 100
LOCK_POLL_SECONDS = 2
CANCEL_POLL_SECONDS = 1
# How long a cancelled run waits for the branch's own scripts, which see the same cancel, to end the
# run themselves (stop their step, write the record, post on the PR) before it stops them.
HANDED_ON_CANCEL_SECONDS = 30
# How long a cancelled run lets a command (git, gh, adb) finish, so git isn't stopped halfway.
COMMAND_CANCEL_SECONDS = 15
KEPT_LOGS = 100  # per script
# What a hook prints to show how far its step is (.agents/docs/building.md, "Progress inside a step").
PROGRESS_LINE = re.compile(r"^progress: (?P<part>.+?) (?:(?P<done>\d+)/(?P<total>\d+)(?: (?P<item>.+))?|(?P<skipped>skipped))$")
RAM_LINE = re.compile(r"^progress-ram: (\d+)$")
NOTE_LINE = re.compile(r"^progress-note:\s*(.*)$")
LOG_NAME = re.compile(r"-\d{8}-\d{6}\.(log|txt)$")

# Build daemons, by their command lines: Gradle, Kotlin, the C# compiler server and MSBuild nodes.
HELPER_MATCH = "GradleDaemon|KotlinCompileDaemon|VBCSCompiler|/nodeMode:|-nodeMode:"

# Files no build uses (see .agents/docs/pipeline.md): fnmatch patterns, where * also matches "/".
PIPELINE_PATTERNS = (".agents/*", ".github/workflows/*", "*.md", "docs/*", ".gitignore",
                     ".gitattributes", ".claude/*", ".gitstat/*", "LICENSE*")

NEXT_STEPS = {
    ("*", "failed"): "Read the log, explain to Olex, stop.",
    ("agent-start", "other-agent"): "Another feature holds the repo. If your task changes only files no build uses, run agent-start --continue <name>. Otherwise make no branch or edits: work out the task, ask Olex what you need, then whether to wait for that feature to merge or send the task to its thread.",
    ("*", "checks-failed"): "Fix it, commit (agent-commit), and run the same build or check again.",
    ("*", "cancelled"): "Olex stopped it in Pipe: wait for him.",
    ("*", "other-build"): "Tell Olex which build of which feature it would replace. If he says go on, build again with --replace.",
    ("*", "workflow-change"): "Olex tests pipeline changes himself: tell him what changed and how to test it, and don't run it. agent-merge accepts it without a build.",
    ("*", "conflicts"): "Resolve them, then run {script} again.",
    ("agent-merge", "needs-testing"): "Ask Olex with a decision card: build and test again (recommended), or merge now. Build: step 3, and agent-merge again once he says it works. Merge now: agent-merge --unbuilt.",
    ("agent-merge", "not-built"): "Ask Olex with a decision card: build and check first (recommended), or merge now. Build: step 3. Merge now, or he already said so: agent-merge --unbuilt.",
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



def hook_args(args):
    """Arguments for a bash hook: paths with forward slashes, as the hooks match them (*/x.exe).
    On Windows str(Path) gives backslashes, and a hook's patterns then match nothing."""
    return [a.as_posix() if isinstance(a, PurePath) else str(a) for a in args]

class Finish(Exception):
    """Ends the command with a result word and summary lines."""

    def __init__(self, word, *lines):
        super().__init__(word)
        self.word = word
        self.lines = [str(line) for line in lines if line is not None and line != ""]


def die(*lines):
    raise Finish("failed", *lines)


class Cmd:
    """A finished command: its exit code and output."""

    def __init__(self, rc, out, err):
        self.rc = rc
        self.out = out
        self.err = err

    @property
    def ok(self):
        return self.rc == 0


def emit(text):
    """Prints a line for the agent; a reader that went away never fails the run."""
    try:
        print(text, flush=True)
    except (BrokenPipeError, OSError):
        pass


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def pid_alive(pid):
    """True while the process with this (native) id runs."""
    if pid <= 0:
        return False
    if WINDOWS:
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def write_json(path, data):
    """Writes a JSON file whole, so a reader never sees half of it. Retries while the Pipe app
    has the file open (Windows refuses the swap for a moment)."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    for _ in range(20):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.05)
    tmp.unlink(missing_ok=True)


class Ctx:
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
        # The id this run writes into the build lock: the bash shim's PID under Git Bash, so old
        # bash pipelines in other repos see the lock holder alive while this run lasts.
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
        """A line on the command's own output (not a status line), as agent-install's phone-away."""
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
        url = re.sub(r"\.git$", "", url)
        m = re.search(r"[:/]([^/:]+/[^/]+)$", url)
        return m.group(1) if m else ""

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

    # Run records, for the Pipe app (PC runs only)

    def start_record(self, kind, steps, window=True):
        """Starts this run's record in <root>/.pipe/runs/, with its steps not started yet, and shows
        it on the PC (open_window). A run handed on to the branch's own scripts (PIPE_RUN_FILE)
        keeps the record it started."""
        runs = self.root / ".pipe" / "runs"
        runs.mkdir(parents=True, exist_ok=True)
        inherited = os.environ.get("PIPE_RUN_FILE")
        if inherited and Path(inherited).exists():
            self.record_file = Path(inherited)
            try:
                self.record = json.loads(self.record_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                self.record = None
        if self.record is None:
            rid = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{self.repo.name}-{os.getpid()}"
            self.record_file = runs / f"{rid}.json"
            self.record = {"id": rid, "repo": self.repo.name, "kind": kind, "status": [],
                           "started": now_iso(), "summary": [], "links": []}
            self.prune_records(runs)
            opened = False
        else:
            opened = True
        if not inherited or "command" not in self.record:
            # What Pipe's "Run again" runs: the script and the arguments this run started with.
            # Not --anyway: a run Olex starts in Pipe goes on without it.
            self.record["command"] = [self.script, *(a for a in sys.argv[2:] if a != "--anyway")]
            self.record["launch"] = os.environ.get("PIPE_LAUNCH_ID", "")
        self.record.update({
            "kind": kind, "pid": os.getpid(), "state": "running", "branch": self.branch or self.record.get("branch", ""),
            "slug": self.slug, "log": str(self.log_file), "light": self.light_file.exists(),
        })
        names = [s["name"] for s in self.record.get("steps", [])]
        if names != list(steps):
            self.record["steps"] = [{"name": s, "state": "pending"} for s in steps]
        self.cancel_file = self.record_file.with_suffix(".cancel")
        os.environ["PIPE_RUN_FILE"] = str(self.record_file)
        self.save_record()
        threading.Thread(target=self._watch_cancel, daemon=True).start()
        if window and not opened:
            # Also when the old bash agent-build handed this run on (AGENT_LOCKED).
            self.open_window()

    def prune_records(self, runs):
        files = sorted(runs.glob("*.json"))
        for old in files[:-KEPT_RUN_RECORDS]:
            old.unlink(missing_ok=True)
            old.with_suffix(".cancel").unlink(missing_ok=True)

    def save_record(self):
        if self.record is None:
            return
        self.record["updated"] = now_iso()
        try:
            write_json(self.record_file, self.record)
        except OSError:
            self.log(traceback.format_exc())

    def set_record(self, **fields):
        if self.record is not None:
            self.record.update(fields)
            self.save_record()

    def link(self, text, url):
        if self.record is not None and {"text": text, "url": url} not in self.record["links"]:
            self.record["links"].append({"text": text, "url": url})
            self.save_record()

    def step(self, name, state="running"):
        """Marks step <name> as <state>; starting one ends the step that was running."""
        if self.record is None:
            return
        for s in self.record["steps"]:
            if s["state"] == "running" and s["name"] != name and state == "running":
                s["state"] = "done"
                s["ended"] = now_iso()
            if s["name"] == name:
                s["state"] = state
                if state == "running":
                    s["started"] = now_iso()
                    s.pop("ended", None)
                elif state in ("done", "failed", "skipped", "cancelled"):
                    s.setdefault("started", now_iso())
                    s["ended"] = now_iso()
        self.record["step"] = name if state == "running" else self.record.get("step")
        self.save_record()

    def progress_line(self, step, line):
        """Puts a hook's progress line in step <step> of the record. True for a memory line, which
        comes every second and stays out of the log."""
        ram, note, progress = RAM_LINE.match(line), NOTE_LINE.match(line), PROGRESS_LINE.match(line)
        entry = next((s for s in (self.record or {}).get("steps", []) if s["name"] == step), None)
        if entry is None or not (ram or note or progress):
            return bool(ram)
        parts = entry.setdefault("parts", [])
        if note:
            entry["note"] = note[1]
            if note[1]:
                self.status(note[1])
        elif ram:
            entry["ram_mb"] = int(ram[1])
            for part in parts:
                if part["state"] == "running":
                    part["peak_mb"] = max(part.get("peak_mb", 0), entry["ram_mb"])
        else:
            self._part_progress(parts, progress)
        self.save_record()
        return bool(ram)

    def _part_progress(self, parts, progress):
        part = next((p for p in parts if p["name"] == progress["part"]), None)
        if part is None:
            part = {"name": progress["part"], "done": 0, "total": 0, "state": "pending"}
            parts.append(part)
        if progress["skipped"]:
            part.update(state="skipped", item="")
            return
        part.update(done=int(progress["done"]), total=int(progress["total"]), item=progress["item"] or "")
        if part["state"] == "pending" and (part["done"] or part["item"]):
            part.update(state="running", started=now_iso())
        if part["state"] == "running" and part["done"] >= part["total"]:
            part.update(state="done", ended=now_iso(), item="")

    def end_parts(self, step, state):
        """Ends what a step's hook left running, once the hook ended."""
        for entry in (self.record or {}).get("steps", []):
            if entry["name"] != step:
                continue
            entry.pop("ram_mb", None)
            entry.pop("note", None)
            for part in entry.get("parts", []):
                if part["state"] == "running":
                    part.update(state=state, ended=now_iso())

    def end_record(self, word, lines):
        if self.record is None:
            return
        end_state = {"done": "done", "cancelled": "cancelled"}.get(word, "failed")
        for s in self.record["steps"]:
            # A step still going in the background (the upload) ends on its own.
            if s["state"] == "running" and s["name"] != self.record.get("background"):
                s["state"] = end_state
                s["ended"] = now_iso()
        part_of = os.environ.get("PIPE_PART_OF_RUN")
        if part_of:
            # The build inside a publish: the record goes on, and the publish (this pid) ends it.
            self.record.update({"state": "running", "pid": int(part_of)})
        else:
            self.record.update({"state": word, "result": word, "summary": lines, "ended": now_iso()})
        if os.environ.get("PIPE_HANDED_ON"):
            # A run that handed on to the branch's own scripts: the child wrote the end.
            return
        self.save_record()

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

    # Light builds and priority (PC)

    def pc_limits(self):
        """A PC run never gets in Olex's way. It runs with the profile from settings.py: normal, or
        light while agent-light is on (by default "below normal" priority with every core, and idle
        priority on half the cores with small Gradle and Kotlin heaps). The cores limit is CPU
        affinity, which every program the run starts inherits. Build daemons already running get the
        run's priority; without keep_daemons, the daemons this run started stop when it ends."""
        if self.priority:
            return
        if not WINDOWS:
            self.priority = -1
            return
        import settings
        cores = os.cpu_count() or 2
        light = self.light_file.exists()
        p = settings.profile(self.root, self.repo_settings().get("profiles"), light, cores)
        os.environ.update(settings.env(p))
        self.light = light
        if light:
            self.set_record(light=True)
        self.set_record(profile=p)
        text = settings.describe(p, cores)
        if light:
            self.status(f"🪶 Light build: {text}. agent-light off for full builds.")
        else:
            self.log(f"Normal build: {text}.")
        if not p["keep_daemons"]:
            self.helpers_before = set(self.helper_pids())
        self.priority = settings.PRIORITIES[p["priority"]]
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            k32.SetPriorityClass(k32.GetCurrentProcess(), self.priority)
            if p["cores"] and p["cores"] < cores:
                k32.SetProcessAffinityMask(k32.GetCurrentProcess(), ctypes.c_size_t((1 << p["cores"]) - 1))
        except Exception:
            self.log("Couldn't set this run's priority or cores.")
        ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match '" + HELPER_MATCH +
              "' } | ForEach-Object { try { (Get-Process -Id $_.ProcessId -ErrorAction Stop).PriorityClass = '" +
              settings.PRIORITY_NAMES[p["priority"]] + "' } catch {} }")
        self.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps])

    def helper_pids(self):
        if not WINDOWS:
            return []
        ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match '" + HELPER_MATCH +
              "' } | ForEach-Object { $_.ProcessId }")
        r = self.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps])
        return [int(x) for x in r.out.split() if x.strip().isdigit()]

    def stop_light_helpers(self):
        if self.helpers_before is None:
            return
        n = 0
        for pid in self.helper_pids():
            if pid not in self.helpers_before and self.run(["taskkill", "/F", "/PID", str(pid)]).ok:
                n += 1
        self.helpers_before = None
        self.log(f"Stopped {n} build daemons this run started.")

    # The build lock: one PC build or check at a time, across all repos

    def lock_owner(self):
        try:
            return self.lock_file.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def lock_holder_alive(self, pid):
        # Under Git Bash the lock holds the bash shim's PID (old bash runs hold their own): ask bash.
        if WINDOWS and os.environ.get("PIPE_SHIM_PID"):
            return self.run([self.bash, "-c", f"kill -0 {pid}"], log_output=False).ok
        return pid_alive(pid)

    def drop_dead_lock(self):
        """Removes the build lock when the run that holds it is gone. True if it removed one."""
        owner = self.lock_owner()
        pid = owner.split(" ")[0]
        if not pid.isdigit() or self.lock_holder_alive(int(pid)):
            return False
        if self.lock_owner() == owner:
            self.lock_file.unlink(missing_ok=True)
        return True

    def take_lock(self, what):
        """Waits its turn for the build lock (D:\\dev\\.build-lock, "<PID> <repo> <branch>") and takes
        it. Waiting runs line up first come, first served: each holds a ticket in
        <root>/.pipe/queue/, and only the first ticket takes the lock when it's free. Pipe can move a
        ticket ("order"). Old bash pipelines take the free lock without a ticket. A run handed on
        after the checkout (PIPE_LOCKED) takes the lock over."""
        # AGENT_LOCKED: the old bash agent-build took the lock and checked out this branch.
        handed = os.environ.get("PIPE_LOCKED") or os.environ.get("AGENT_LOCKED")
        line = f"{self.lock_pid} {self.repo.name} {handed or what}"
        if handed:
            self.lock_file.write_text(line + "\n", encoding="utf-8")
            self.cleanups.append(self.release_lock)
            self.step("Queue", "done")
            return
        self.step("Queue")
        queue = self.root / ".pipe" / "queue"
        queue.mkdir(parents=True, exist_ok=True)
        now = time.time()
        ticket = queue / f"{time.time_ns()}-{self.lock_pid}.json"
        write_json(ticket, {"pid": self.lock_pid, "repo": self.repo.name, "what": what, "order": now,
                            "run": self.record_file.stem if self.record_file else ""})
        self.cleanups.append(lambda: ticket.unlink(missing_ok=True))
        shown = ""
        while True:
            line_up = self.queue_line(queue)
            place = line_up.index(ticket) + 1 if ticket in line_up else 1
            if place == 1:
                try:
                    fd = os.open(str(self.lock_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                    os.write(fd, (line + "\n").encode())
                    os.close(fd)
                    break
                except FileExistsError:
                    pass
            if self.drop_dead_lock():
                continue
            owner = self.lock_owner()
            building = owner.split(" ", 1)[1] if " " in owner else owner
            ahead = place - 1
            now_shown = f"{building}|{ahead}"
            if now_shown != shown:
                waiting = building or "the run ahead"
                more = f" ({ahead} run{'s' if ahead != 1 else ''} ahead in line)" if ahead else ""
                if building:
                    self.status(f"⏳ Waiting: {building} is building{more}.")
                else:
                    self.status(f"⏳ Waiting in line{more}.")
                self.set_record(state="waiting", waiting_for=waiting, queue_place=place)
                shown = now_shown
            self.check_cancel()
            time.sleep(LOCK_POLL_SECONDS)
        ticket.unlink(missing_ok=True)
        self.set_record(state="running", waiting_for="", queue_place=0)
        self.step("Queue", "done")
        self.cleanups.append(self.release_lock)

    def queue_line(self, queue):
        """The waiting runs' tickets in their order; tickets of runs that died are removed."""
        tickets = []
        for f in queue.glob("*.json"):
            try:
                t = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            pid = t.get("pid")
            if isinstance(pid, int) and pid != self.lock_pid and not self.lock_holder_alive(pid):
                f.unlink(missing_ok=True)
                continue
            order = t.get("order")
            tickets.append((order if isinstance(order, (int, float)) else 0, f.name, f))
        return [f for _, _, f in sorted(tickets)]

    def release_lock(self):
        owner = self.lock_owner()
        if owner.split(" ")[0] == str(self.lock_pid):
            self.lock_file.unlink(missing_ok=True)

    # The window that shows a PC run live

    def open_window(self):
        """Shows the run on the PC: in the Pipe tray app when it's installed (it's started if it
        isn't running), else in a console window that tails the log, where Ctrl+C cancels."""
        if not WINDOWS:
            return
        app = pipe_app()
        if app:
            if not self.run(["tasklist", "/FI", "IMAGENAME eq Pipe.exe", "/NH"]).out.count("Pipe.exe"):
                # Started by Explorer, outside the Claude app's package redirect.
                self.run(["explorer.exe", str(app)])
            return
        try:
            subprocess.Popen([sys.executable, "-B", str(self.agents_dir / "py"), "watch", str(self.record_file)],
                             creationflags=CREATE_NEW_CONSOLE)
        except OSError:
            self.log("Couldn't open the console window.")

    # Git and GitHub facts

    def own_prs(self):
        """The open PRs into main from this repo's own branches, or None when GitHub didn't answer. In a
        public repo anyone can open one from a fork, with any branch name: those aren't Olex's."""
        prs = self.api(f"repos/{self.slug}/pulls?base=main&state=open&per_page=100")
        return [p for p in prs if own_pr(p, self.slug)] if isinstance(prs, list) else None

    def pr_number(self, branch):
        prs = self.api(f"repos/{self.slug}/pulls?head={self.owner}:{branch}&base=main&state=open")
        return str(prs[0]["number"]) if prs else ""

    def pr_ready(self, n):
        pr = self.api(f"repos/{self.slug}/pulls/{n}")
        if not pr or not pr.get("draft"):
            return
        if self.api(f"repos/{self.slug}/pulls/{n}/ccr/ready_for_review", method="POST") is None:
            self.gh("pr", "ready", n, "-R", self.slug)

    def build_tags(self):
        """[(n, sha)] of every build/<n> tag on GitHub, newest first. A repo whose PC builds stay on the PC
        has no tags: its CI builds are drafts."""
        if self.local_builds():
            return sorted(((n, d["target_commitish"]) for n, d in self.drafts().items()), reverse=True)
        out = self.git("ls-remote", "--tags", "origin", "refs/tags/build/*", check=False)
        tags = []
        for line in out.splitlines():
            m = re.match(r"^([0-9a-f]+)\s+refs/tags/build/([0-9]+)$", line)
            if m:
                tags.append((int(m.group(2)), m.group(1)))
        return sorted(tags, reverse=True)

    def known_tags(self):
        """build_tags, asked once per run: for questions about builds that were there when it started."""
        if self._tags is None:
            self._tags = self.build_tags()
        return self._tags

    def newest_build_tag(self, sha):
        for n, s in self.build_tags():
            if s == sha:
                return str(n)
        return ""

    def drafts(self):
        """{n: release} of the draft releases named build/<n>. GitHub shows drafts only to who can push."""
        rels = self.api(f"repos/{self.slug}/releases?per_page=100")
        return releases.draft_builds(rels if isinstance(rels, list) else [])

    def release(self, n):
        if self.local_builds():
            return self.drafts().get(int(n))
        rel = self.api(f"repos/{self.slug}/releases/tags/build/{n}")
        return rel or (releases.artifact_builds(self.slug) or {}).get(int(n))

    def download_build(self, n, folder):
        """Downloads the files of build <n>, from its release or its artifact. True when it worked."""
        rel = self.release(n) or {}
        if rel.get("artifact"):
            return self.gh("run", "download", rel["run"], "-R", self.slug, "-n", rel["assets"][0]["name"], "-D", str(folder)).ok
        return self.gh("release", "download", f"build/{n}", "-R", self.slug, "-D", str(folder)).ok

    def published_build(self, sha):
        """True if a build of <sha> was published: a build/<n> tag on it whose pre-release or artifact has files."""
        return any(s == sha and self.has_files(n) for n, s in self.known_tags())

    def has_files(self, n):
        return bool((self.release(n) or {}).get("assets"))

    def published_numbers(self):
        """The numbers of the newest builds that have files, or None when GitHub didn't answer. A build
        that failed isn't one: it leaves only its tag, since the number is claimed before the build."""
        rels = self.api(f"repos/{self.slug}/releases?per_page=100")
        artifacts = releases.artifact_builds(self.slug)
        if not isinstance(rels, list) or artifacts is None:
            return None
        return set(artifacts) | {int(r["tag_name"].removeprefix("build/")) for r in rels
                if re.match(r"^build/\d+$", r["tag_name"]) and r.get("assets")}

    def main_build(self):
        """The commit of the newest published build of main itself (agent-publish), or ""."""
        first = set(self.git("rev-list", "--first-parent", "-n", "200", "origin/main", check=False).split())
        seen = set()
        for _, sha in self.known_tags():
            if sha in seen:
                continue
            seen.add(sha)
            if sha in first and self.published_build(sha):
                return sha
        return ""

    def build_url(self, n, rel):
        """The page of build <n>. A draft has no tag, so GitHub gives its page another address; an
        artifact's page is its CI run."""
        return rel["html_url"] if rel.get("draft") or rel.get("artifact") else self.url(f"/releases/tag/build/{n}")

    def release_lines(self, n):
        rel = self.release(n) or {}
        lines = [f"Published build {rel.get('name', n)}: {self.build_url(n, rel)}"]
        for a in rel.get("assets", []):
            lines.append(f"{a['name']}: direct download link {a['browser_download_url']}")
        return lines

    def checked(self, sha):
        st = self.api(f"repos/{self.slug}/commits/{sha}/status") or {}
        return any(s.get("context") == "full-check" and s.get("state") == "success" for s in st.get("statuses", []))

    def mark_checked(self, sha, description):
        return self.api(f"repos/{self.slug}/statuses/{sha}", method="POST",
                        fields={"state": "success", "context": "full-check", "description": description}) is not None

    def report_pr(self, what, text):
        """Posts a PC run's result on the branch's open PR, also when the branch got new commits
        meanwhile, so the thread agent watching that PR wakes up even when the Remote Control report
        never reaches it. Without a known branch, it's the PR whose head is this commit."""
        sha = self.sha or self.git("rev-parse", "HEAD", check=False)
        prs = self.own_prs() or []
        pr = next((p["number"] for p in prs if self.branch and p["head"]["ref"] == self.branch), None)
        if pr is None:
            pr = next((p["number"] for p in prs if p["head"]["sha"] == sha), None)
        if pr is None:
            return
        body = f"{what} of {sha[:7]} finished:\n\n```\n{text}\n```\n\n_Posted by {self.script} pc._"
        self.api(f"repos/{self.slug}/issues/{pr}/comments", method="POST", fields={"body": body})

    # Branches and changes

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
        base = self.git("merge-base", self.head, "origin/main", check=False)
        if not base:
            return []
        out = self.git("log", "--first-parent", "--no-merges", "--format=", "--name-only", f"{base}..{self.head}", check=False)
        return sorted({line for line in out.splitlines() if line.strip()})

    def only_pipeline_changes(self):
        changes = self.branch_changes()
        return bool(changes) and all(pipeline_file(f) for f in changes), changes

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
        if not (self.hooks / "parts").exists():
            return []
        r = self.run([self.bash, str(self.hooks / "parts")])
        return [p.strip() for p in r.out.splitlines() if p.strip()]

    def what_emoji(self):
        """🤖 an Android APK, 🪟 Windows files, both when the branch builds both."""
        parts = self.parts()
        if not parts:
            return "🤖" if (self.repo / "gradlew").exists() else "🪟"
        return ("🤖" if "apk" in parts else "") + ("🪟" if any(p != "apk" for p in parts) else "")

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

    # Failed rounds, per branch, counted in .git

    def count_rounds(self, branch):
        if branch:
            path = self.git("rev-parse", "--path-format=absolute", "--git-path",
                            f"agent-failed-rounds-{branch.replace('/', '-')}", check=False)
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
        if n >= FAILED_ROUNDS_LIMIT:
            self.status(f"🧱 Failed {n} rounds in a row: stopped.")
            raise Finish("stuck", *lines, f"Failed {n} rounds in a row: tell Olex what keeps failing and stop.")
        raise Finish("checks-failed", *lines)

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
        import repo_settings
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

    def stop_on_the_go(self, command, *lines):
        """Ends a PC run with use-ci while on the go is on (agent-on-the-go): the PC is on battery and only
        installs. <command> is the same run in CI. What Olex starts himself in Pipe goes on, and so does
        a part of a run that already started: the branch's own scripts, or the build inside a publish."""
        started = any(os.environ.get(v) for v in ("PIPE_APP", "PIPE_LOCKED", "PIPE_PART_OF_RUN"))
        if self.on_the_go_file.exists() and not started:
            raise Finish("use-ci", f'On the go is on, so the PC only installs. Run it in CI: "bash .agents/{command}".', *lines)

    # CI builds

    def wait_main_cache(self):
        for i in range(60):
            r = self.gh("run", "list", "-R", self.slug, "--workflow", "cache.yml", "--branch", "main",
                        "--limit", "5", "--json", "status")
            try:
                running = [x for x in json.loads(r.out or "[]") if x.get("status") != "completed"]
            except json.JSONDecodeError:
                running = []
            if not running:
                return
            if i == 0:
                self.status("⏳ Waiting for main's cache run to finish first (up to 30 min).")
            time.sleep(30)

    def find_run(self, workflow, branch, match, event=None):
        for _ in range(30):
            time.sleep(4)
            args = ["run", "list", "-R", self.slug, "--workflow", workflow, "--branch", branch, "--limit", "10",
                    "--json", "databaseId,headSha,createdAt"]
            if event:
                args += ["--event", event]
            try:
                runs = json.loads(self.gh(*args).out or "[]")
            except json.JSONDecodeError:
                runs = []
            for r in runs:
                if match(r):
                    return str(r["databaseId"])
        return ""

    def wait_run(self, run_id, on_poll=None, every=15):
        """Waits for a workflow run to end; returns True if it passed."""
        url = self.url(f"/actions/runs/{run_id}")
        while True:
            time.sleep(every)
            if on_poll:
                on_poll()
            st = self.api_retry(f"repos/{self.slug}/actions/runs/{run_id}")
            if st is None:
                die(f"Lost contact with GitHub while the run was going: {url} (the run goes on).")
            if st.get("status") == "completed":
                return st.get("conclusion") == "success"

    def run_fallback(self, checks=False):
        """Runs fallback.yml on self.branch and waits for it. Returns (passed, run id, url)."""
        sha = self.git("rev-parse", self.head)
        self.wait_main_cache()
        since = datetime.fromtimestamp(time.time() - 60, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.gh("workflow", "run", "fallback.yml", "-R", self.slug, "--ref", self.branch, "-f",
                f"checks={'true' if checks else 'false'}", check=True)
        run_id = self.find_run("fallback.yml", self.branch,
                               lambda r: r["headSha"] == sha and r["createdAt"] >= since, event="workflow_dispatch")
        if not run_id:
            die("Started the fallback workflow but couldn't find its run.")
        url = self.url(f"/actions/runs/{run_id}")
        if checks:
            self.status(f"🔎 Running the full checks in CI: [CI run]({url})")
        else:
            self.status(f"🔨☁️{self.what_emoji()} Building in CI: [CI run]({url})")
        published = [False]

        def poll():
            if published[0] or not self.fallback_published(run_id):
                return
            n = self.newest_build_tag(sha)
            if n and self.has_files(n):
                published[0] = True
                self.status(f"📦 Build {n} published: [build {n}]({self.build_url(n, self.release(n) or {})})")
                for line in self.release_lines(n):
                    self.out(line)

        return self.wait_run(run_id, None if checks else poll), run_id, url

    def run_jobs(self, run_id):
        return (self.api(f"repos/{self.slug}/actions/runs/{run_id}/jobs") or {}).get("jobs", [])

    def fallback_published(self, run_id):
        """True once every job's "Publish" steps have ended well. A job may have two, a release for when
        GitHub refused the artifact, so a skipped one doesn't count."""
        jobs = [j for j in self.run_jobs(run_id) if j.get("conclusion") != "skipped"]
        publish = []
        for j in jobs:
            steps = j.get("steps") or []
            if not steps and j.get("status") != "completed":
                return False
            publish += [s for s in steps if s["name"].startswith("Publish") and s.get("conclusion") != "skipped"]
        return bool(publish) and all(p.get("conclusion") == "success" for p in publish)

    def failed_steps(self, run_id):
        out = []
        for j in self.run_jobs(run_id):
            if j.get("conclusion") == "failure":
                steps = [s["name"] for s in j.get("steps") or [] if s.get("conclusion") == "failure"]
                out.append(f"{j['name']}: {', '.join(steps)}")
        return "; ".join(out) or "(see the run)"

    def ci_tail(self, run_id):
        self.tail = []
        for j in self.run_jobs(run_id):
            if j.get("conclusion") != "failure":
                continue
            r = self.gh("api", f"repos/{self.slug}/actions/jobs/{j['id']}/logs")
            lines = []
            for line in r.out.splitlines():
                line = re.sub(r"^\ufeff", "", line)
                line = re.sub(r"^[0-9T:.-]+Z ", "", line)
                if line.startswith("##[error]"):
                    lines.append(line)
                    break
                if not re.match(r"^##\[(group|endgroup)\]", line):
                    lines.append(line)
            self.tail += [f"Last lines of failed job {j['id']}:"] + [f"  {l}" for l in lines[-31:]]

    # PC checkouts

    def checkout_branch(self, branch, step=False):
        """Takes the lock, then checks out <branch> (fetched) in the repo. Stops when tracked files
        have changes. Also fast-forwards the local main. step: a single build step goes on over
        changes when the folder is on the branch's newest commit already, because the step before it
        may have made them. Nothing is checked out then, so they stay as they are."""
        self.take_lock(branch)
        dirty = self.git("status", "--porcelain", "--untracked-files=no", check=False)
        if dirty and step and self.git("rev-parse", "HEAD") == self.git("rev-parse", f"origin/{branch}"):
            n = len(dirty.splitlines())
            self.status(f"⚠️ Building with {n} uncommitted file{'s' if n > 1 else ''} in the folder.")
            return
        if dirty:
            die(f"{self.repo} has changes, so the branch isn't checked out over them:", dirty, "Ask Olex what to do with them.")
        self.git("worktree", "prune", check=False)
        if not self.checkout_pushed(branch):
            die(f"Couldn't check out {branch} in {self.repo}.")
        self.git("fetch", "-q", "origin", "main:main", check=False)

    def checkout_pushed(self, branch):
        """Puts the folder on origin/<branch>. When it's on the local <branch> already and that only has
        to catch up, it stays on it, so whoever works there can go on committing."""
        if self.git("symbolic-ref", "-q", "--short", "HEAD", check=False) == branch \
                and self.git_ok("merge", "-q", "--ff-only", f"origin/{branch}") \
                and self.git("rev-parse", "HEAD") == self.git("rev-parse", f"origin/{branch}"):
            return True
        return self.git_ok("checkout", "--detach", f"origin/{branch}")

    def back_to_main(self, lock=True):
        """Puts the repo's checkout back on an up-to-date main once what it holds is merged, so the
        folder (and every tool that reads it) shows main again. Leaves it alone when it holds work
        that isn't on main, has changes, or (with lock) a build holds the build lock. Returns a line
        saying what it did or why not."""
        self.git("fetch", "-q", "origin", "main", check=False)
        if not self.git_ok("rev-parse", "-q", "--verify", "origin/main"):
            return "Couldn't fetch main."
        if not self.git_ok("merge-base", "--is-ancestor", "HEAD", "origin/main"):
            return "The checkout holds work that isn't on main yet, so it stays."
        if self.git("status", "--porcelain", "--untracked-files=no", check=False):
            return f"{self.repo} has changes, so it stays where it is."
        if lock:
            try:
                fd = os.open(str(self.lock_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, f"{self.lock_pid} {self.repo.name} main\n".encode())
                os.close(fd)
            except FileExistsError:
                return "A build is running, so the checkout stays for now."
            except OSError as e:
                return f"Couldn't take the build lock: {e}"
        try:
            if self.git("symbolic-ref", "-q", "--short", "HEAD", check=False) == "main":
                ok = self.git_ok("merge", "-q", "--ff-only", "origin/main")
            else:
                # Moves the local main up to origin/main only when that's a fast-forward.
                self.git("fetch", "-q", ".", "origin/main:main", check=False)
                ok = self.git_ok("checkout", "-q", "main")
            same = self.git("rev-parse", "HEAD", check=False) == self.git("rev-parse", "origin/main", check=False)
        finally:
            if lock:
                self.release_lock()
        if not ok:
            return "Couldn't switch the checkout to main."
        if not same:
            return "Switched to main, but the local main has commits that aren't on GitHub."
        return f"{self.repo.name} is back on main ({self.git('rev-parse', '--short', 'HEAD', check=False)})."

    def hand_on(self, command, *args):
        """After checking out a branch, runs that branch's own scripts for the rest of the run and
        ends with their result. A branch from before the Python pipeline runs its bash scripts."""
        own = self.repo / ".agents" / "py"
        env = dict(os.environ)
        env["PIPE_LOCKED"] = self.branch
        env["PIPE_BRANCH"] = self.branch
        if own.is_dir():
            cmd = [sys.executable, "-B", str(own), command, *args]
        else:
            env["AGENT_LOCKED"] = self.branch
            env["AGENT_BRANCH"] = self.branch
            cmd = [self.bash, str(self.repo / ".agents" / f"agent-{command}"), *args]
        self.log("Handing on to the branch's own scripts: " + shlex.join(cmd))
        os.environ["PIPE_HANDED_ON"] = "1"
        # The child reports on the PR and writes the record's end; this run only passes on its result.
        report, self.report = self.report, None
        self.child_grace = HANDED_ON_CANCEL_SECONDS if own.is_dir() else 0
        self.child = subprocess.Popen(cmd, cwd=str(self.repo), env=env, stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        result, lines, ended = "failed", [], False
        for raw in self.child.stdout:
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            emit(line)
            self.log(line)
            if line.startswith("result: "):
                result = line[len("result: "):]
                lines = []
                ended = True
            else:
                lines.append(line)
        rc = self.child.wait()
        self.child = None
        if not ended:
            # It was stopped before it could end the run: end it here, on the record as it left it.
            os.environ.pop("PIPE_HANDED_ON", None)
            self.report = report
            try:
                self.record = json.loads(self.record_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            self.finish("failed", ["The branch's own scripts stopped without a result (see the log)."])
        if not own.is_dir():
            # The bash scripts don't know the run record: end it here.
            os.environ.pop("PIPE_HANDED_ON", None)
            self.end_record(result.split(" ")[0], lines)
        self.finished = True
        self.stop_light_helpers()
        for fn in reversed(self.cleanups):
            try:
                fn()
            except Exception:
                self.log(traceback.format_exc())
        self._log.close()
        sys.exit(rc if rc in (0, 1, 3) else EXIT_CODES.get(result, 3))


def own_pr(pr, slug):
    """True for a PR from the repo's own branch, not from a fork (whose repo can be deleted: null)."""
    return ((pr["head"].get("repo") or {}).get("full_name") or "").lower() == slug.lower()


def pipeline_file(path):
    return any(fnmatch.fnmatchcase(path, p) for p in PIPELINE_PATTERNS)


def kill_tree(proc):
    """Stops a process and everything it started, Windows programs (Gradle, cargo) included."""
    try:
        if WINDOWS:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
        else:
            import signal
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        pass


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


def pipe_app():
    """The installed Pipe tray app, or None."""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return None
    exe = Path(base) / "Programs" / "Pipe" / "Pipe.exe"
    return exe if exe.exists() else None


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
