"""What only a PC run does: wait in line for the build lock, keep its priority low, and check out branches in
the repo's folder."""

import json
import os
import shlex
import subprocess
import sys
import time
import traceback

import settings
from base import EXIT_CODES, WINDOWS, Finish, die, emit, pid_alive, write_json

LOCK_POLL_SECONDS = 2
# How long a cancelled run waits for the branch's own scripts, which see the same cancel, to end the
# run themselves (stop their step, write the record, post on the PR) before it stops them.
HANDED_ON_CANCEL_SECONDS = 30

# Build daemons, by their command lines: Gradle, Kotlin, the C# compiler server and MSBuild nodes.
HELPER_MATCH = "GradleDaemon|KotlinCompileDaemon|VBCSCompiler|/nodeMode:|-nodeMode:"


class Pc:
    """The part of a run (core.Ctx) for the PC."""

    # On the go

    def stop_on_the_go(self, command, *lines):
        """Ends a PC run with use-ci while on the go is on (agent-on-the-go): the PC is on battery and only
        installs. <command> is the same run in CI. What Olex starts himself in Pipe goes on, and so does
        a part of a run that already started: the branch's own scripts, or the build inside a publish."""
        started = any(os.environ.get(v) for v in ("PIPE_APP", "PIPE_LOCKED", "PIPE_PART_OF_RUN"))
        if self.on_the_go_file.exists() and not started:
            raise Finish("use-ci", f'On the go is on, so the PC only installs. Run it in CI: "bash .agents/{command}".', *lines)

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
        # Under Git Bash the lock holds the bash shim's PID: ask bash.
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
        ticket ("order"). A run handed on after the checkout (PIPE_LOCKED) takes the lock over."""
        handed = os.environ.get("PIPE_LOCKED")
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

    # The repo's folder

    def checkout_branch(self, branch, over_changes=False):
        """Takes the lock, then checks out <branch> (fetched) in the repo. Stops when tracked files
        have changes. Also fast-forwards the local main. over_changes: a build with words goes on over
        changes when the folder is on the branch's newest commit already, because the build before it
        may have made them. Nothing is checked out then, so they stay as they are."""
        self.take_lock(branch)
        dirty = self.git("status", "--porcelain", "--untracked-files=no", check=False)
        if dirty and over_changes and self.git("rev-parse", "HEAD") == self.git("rev-parse", f"origin/{branch}"):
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
        ends with their result."""
        own = self.repo / ".agents" / "py"
        if not own.is_dir():
            die(f"{self.branch} is from before today's pipeline: merge main into it first.")
        env = dict(os.environ, PIPE_LOCKED=self.branch, PIPE_BRANCH=self.branch)
        cmd = [sys.executable, "-B", str(own), command, *args]
        self.log("Handing on to the branch's own scripts: " + shlex.join(cmd))
        os.environ["PIPE_HANDED_ON"] = "1"
        # The child reports on the PR and writes the record's end; this run only passes on its result.
        report, self.report = self.report, None
        self.child_grace = HANDED_ON_CANCEL_SECONDS
        self.child = subprocess.Popen(cmd, cwd=str(self.repo), env=env, stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        result, ended = "failed", False
        for raw in self.child.stdout:
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            emit(line)
            self.log(line)
            if line.startswith("result: "):
                result = line[len("result: "):]
                ended = True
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
        self.finished = True
        self.stop_light_helpers()
        for fn in reversed(self.cleanups):
            try:
                fn()
            except Exception:
                self.log(traceback.format_exc())
        self._log.close()
        sys.exit(rc if rc in (0, 1, 3) else EXIT_CODES.get(result, 3))
