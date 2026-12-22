"""Starts Blender for a hook with the run's Blender settings (settings.py: threads, free RAM to wait
for, RAM to stop at, what Cycles renders on) and reports its memory to the run record:

  bash .agents/python blender <Blender arguments>

BLENDER names the program; without it, the "blender" on the PATH. Ends with Blender's exit code, or
1 when it was stopped for using too much memory. Blender can't be told to use less memory: under a
hard limit it crashes. So it starts only once enough is free, and is stopped above its limit. Programs
Blender starts, such as an add-on's second Blender, count with it."""

import ctypes
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from core import WINDOWS, kill_tree

RENDER_SETUP = Path(__file__).resolve().parent / "blender_render.py"
POLL_SECONDS = 1
WAIT_POLL_SECONDS = 5
MB = 1024 * 1024
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TH32CS_SNAPPROCESS = 0x2


class MemoryStatus(ctypes.Structure):
    _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
        (name, ctypes.c_ulonglong) for name in ("total", "free", "total_page", "free_page", "total_virtual",
                                                "free_virtual", "free_extended")]


class ProcessMemory(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + [
        (name, ctypes.c_size_t) for name in ("peak_working_set", "working_set", "peak_paged_pool", "paged_pool",
                                             "peak_nonpaged_pool", "nonpaged_pool", "pagefile", "peak_pagefile", "private")]


class ProcessEntry(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("usage", ctypes.c_ulong), ("pid", ctypes.c_ulong),
                ("heap", ctypes.c_size_t), ("module", ctypes.c_ulong), ("threads", ctypes.c_ulong),
                ("parent", ctypes.c_ulong), ("priority", ctypes.c_long), ("flags", ctypes.c_ulong),
                ("exe", ctypes.c_wchar * 260)]


def free_mb():
    """The PC's free RAM."""
    if WINDOWS:
        status = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return status.free // MB
    return proc_kb(Path("/proc/meminfo"), "MemAvailable") // 1024


def used_mb(pid):
    """The memory a process holds, the part Windows moved to disk included; 0 once it ended."""
    if not WINDOWS:
        return proc_kb(Path(f"/proc/{pid}/status"), "VmRSS") // 1024
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = ctypes.c_void_p
    handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return 0
    try:
        memory = ProcessMemory(size=ctypes.sizeof(ProcessMemory))
        ok = k32.K32GetProcessMemoryInfo(ctypes.c_void_p(handle), ctypes.byref(memory), memory.size)
        return memory.private // MB if ok else 0
    finally:
        k32.CloseHandle(ctypes.c_void_p(handle))


def parents():
    """{pid: parent's pid} of every running process."""
    if not WINDOWS:
        return {int(p.name): proc_kb(p / "status", "PPid") for p in Path("/proc").iterdir() if p.name.isdigit()}
    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snapshot = ctypes.c_void_p(k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0))
    found, entry = {}, ProcessEntry(size=ctypes.sizeof(ProcessEntry))
    try:
        more = k32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            found[entry.pid] = entry.parent
            more = k32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snapshot)
    return found


def tree_mb(pid):
    """The memory of a process and everything it started: an add-on may do its work in a second Blender."""
    children = {}
    for child, parent in parents().items():
        children.setdefault(parent, []).append(child)
    total, todo, seen = 0, [pid], set()
    while todo:
        current = todo.pop()
        if current not in seen:
            seen.add(current)
            total += used_mb(current)
            todo += children.get(current, [])
    return total


def proc_kb(path, key):
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return 0
    return next((int(line.split()[1]) for line in lines if line.startswith(key + ":")), 0)


def setting(name):
    value = os.environ.get(f"PIPE_BLENDER_{name}", "")
    return int(value) if value.isdigit() else 0


def render_args():
    """Runs blender_render.py in Blender before anything else, when a render setting is set."""
    if os.environ.get("PIPE_BLENDER_DEVICE", "file") == "file" and not setting("TILE"):
        return []
    return ["--python", str(RENDER_SETUP)]


def say(line):
    print(line, flush=True)


def wait_for_ram(needed):
    if not needed or free_mb() >= needed:
        return
    say(f"progress-note: ⏳ Waiting until {needed} MB of RAM is free.")
    while free_mb() < needed:
        time.sleep(WAIT_POLL_SECONDS)
    say("progress-note:")


def main(args):
    program = os.environ.get("BLENDER") or shutil.which("blender")
    if not program:
        print("Blender not found: put it on the PATH or set BLENDER.", file=sys.stderr)
        return 1
    wait_for_ram(setting("FREE_RAM"))
    limit = setting("MAX_RAM")
    threads = setting("THREADS")
    # Its own process group outside Windows, so kill_tree stops Blender and not this script.
    blender = subprocess.Popen([program, *(["--threads", str(threads)] if threads else []), *render_args(), *args],
                               stdin=subprocess.DEVNULL, start_new_session=not WINDOWS)
    stopped_at = 0
    ended = threading.Event()
    threading.Thread(target=lambda: (blender.wait(), ended.set()), daemon=True).start()
    while not ended.wait(POLL_SECONDS):
        used = tree_mb(blender.pid)
        if used:
            say(f"progress-ram: {used}")
        if limit and used > limit:
            stopped_at = used
            kill_tree(blender)
            break
    code = blender.wait()
    if stopped_at:
        say(f"Stopped Blender: it used {stopped_at} MB of RAM, above the {limit} MB set in Pipe's Build settings.")
        return 1
    return code
