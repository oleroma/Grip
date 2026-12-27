"""The run record of a PC run, <root>/.pipe/runs/<id>.json, which the Pipe app shows live: its steps, their
progress, status lines and result. The format is the contract with Pipe: change both in step."""

import json
import os
import re
import subprocess
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

from base import WINDOWS, now_iso, write_json

CREATE_NEW_CONSOLE = 0x00000010
KEPT_RUN_RECORDS = 100
# What a hook prints to show how far its step is (.agents/docs/building.md, "Progress inside a step").
PROGRESS_LINE = re.compile(r"^progress: (?P<part>.+?) (?:(?P<done>\d+)/(?P<total>\d+)(?: (?P<item>.+))?|(?P<skipped>skipped))$")
RAM_LINE = re.compile(r"^progress-ram: (\d+)$")
NOTE_LINE = re.compile(r"^progress-note:\s*(.*)$")


def pipe_app():
    """The installed Pipe tray app, or None."""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return None
    exe = Path(base) / "Programs" / "Pipe" / "Pipe.exe"
    return exe if exe.exists() else None


class Records:
    """The part of a run (core.Ctx) that writes its record and shows it on the PC."""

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
