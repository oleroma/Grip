"""watch <run record>: the console window a PC run opens when the Pipe app isn't installed. Shows
the run's log live; Ctrl+C cancels the run. Closes 10 s after the run ends."""

import json
import time
from pathlib import Path

CLOSE_AFTER_SECONDS = 10
POLL_SECONDS = 0.5


def main(args):
    record = Path(args[0])
    cancel = record.with_suffix(".cancel")
    data = {}
    for _ in range(20):
        try:
            data = json.loads(record.read_text(encoding="utf-8"))
            break
        except (OSError, json.JSONDecodeError):
            time.sleep(POLL_SECONDS)
    print(f"\x1b]0;{data.get('kind', 'build').capitalize()}: {data.get('repo', '')}\x07", end="")
    print("Ctrl+C cancels it.\n", flush=True)
    log = None
    pos = 0
    while True:
        try:
            data = json.loads(record.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
        try:
            path = Path(data.get("log", ""))
            if path != log:
                log, pos = path, 0
            with open(log, encoding="utf-8", errors="replace") as f:
                f.seek(pos)
                chunk = f.read()
                pos = f.tell()
            if chunk:
                print(chunk, end="", flush=True)
            if data.get("state") not in ("running", "waiting", None):
                print(f"\nresult: {data.get('result')}\nThis window closes in {CLOSE_AFTER_SECONDS} s.", flush=True)
                time.sleep(CLOSE_AFTER_SECONDS)
                return 0
            time.sleep(POLL_SECONDS)
        except KeyboardInterrupt:
            cancel.write_text("")
            print("\nCancelling...", flush=True)
        except OSError:
            time.sleep(POLL_SECONDS)
