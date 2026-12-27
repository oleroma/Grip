"""Small helpers every part of a run uses: how a run ends (Finish), and files, processes and output."""

import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import PurePath

WINDOWS = os.name == "nt"
# Result words that end a run with exit code 0 or 1; every other word exits 3.
EXIT_CODES = {"done": 0, "failed": 1}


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


def hook_args(args):
    """Arguments for a bash hook: paths with forward slashes, as the hooks match them (*/x.exe).
    On Windows str(Path) gives backslashes, and a hook's patterns then match nothing."""
    return [a.as_posix() if isinstance(a, PurePath) else str(a) for a in args]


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
