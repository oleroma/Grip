"""PC build profiles: how hard a PC run may use Olex's PC. Two profiles, normal and light (light
while agent-light is on), kept in <root>/.pipe/settings.json, which Pipe's ⚙️ Settings writes. A
repo overrides single values in its own .agents/pipe.json ("profiles", set on its Build settings
page in Pipe); the rest follow the PC's. Missing values take the defaults below, so a PC with no
settings file builds as before.

settings.json:
  {"profiles": {"normal": {...}, "light": {...}}}
A profile:
  priority      "below-normal" | "idle" | "normal"
  cores         how many cores the run may use: 0 = all, otherwise a count (CPU affinity for
                the whole run, plus Cargo's and Gradle's worker counts)
  gradle_heap   Gradle daemon heap in MB, 0 = the repo's own setting
  kotlin_heap   Kotlin daemon heap in MB, 0 = the repo's own setting
  keep_daemons  false = the build daemons this run started stop when it ends
  blender_threads   how many threads Blender uses, 0 = as many as cores
  blender_free_ram  Blender starts once this many MB of RAM are free, 0 = right away
  blender_max_ram   Blender is stopped, and the build fails, above this many MB, 0 = no limit
  blender_device    what Cycles renders on: "file" (as the .blend file says) | "cpu" | "gpu" | "gpu+cpu"
  blender_tile      Cycles' tile size in pixels (smaller needs less graphics memory), 0 = the file's
The blender_ ones apply to a hook that starts Blender with blender.py.
"""

import json
import os
from pathlib import Path

PRIORITIES = {"normal": 0x00000020, "below-normal": 0x00004000, "idle": 0x00000040}
PRIORITY_NAMES = {"normal": "Normal", "below-normal": "BelowNormal", "idle": "Idle"}
COUNTS = ("cores", "gradle_heap", "kotlin_heap", "blender_threads", "blender_free_ram", "blender_max_ram",
          "blender_tile")
KEYS = ("priority", *COUNTS, "blender_device", "keep_daemons")
BLENDER_DEVICES = ("file", "cpu", "gpu", "gpu+cpu")


def defaults(cores):
    half = max(1, cores // 2)
    blender = {"blender_threads": 0, "blender_free_ram": 0, "blender_max_ram": 0,
               "blender_device": "file", "blender_tile": 0}
    return {
        "normal": {"priority": "below-normal", "cores": 0, "gradle_heap": 0, "kotlin_heap": 0, "keep_daemons": True, **blender},
        "light": {"priority": "idle", "cores": half, "gradle_heap": 1536, "kotlin_heap": 1024, "keep_daemons": False, **blender},
    }


def path(root):
    return Path(root) / ".pipe" / "settings.json"


def read(root):
    try:
        data = json.loads(path(root).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def clean_profiles(data):
    """A {"normal": {...}, "light": {...}} with only known keys and values of the right type."""
    out = {}
    for name in ("normal", "light"):
        layer = (data or {}).get(name) if isinstance(data, dict) else None
        if not isinstance(layer, dict):
            continue
        good = {}
        for k, v in layer.items():
            if k == "priority" and v in PRIORITIES:
                good[k] = v
            elif k == "blender_device" and v in BLENDER_DEVICES:
                good[k] = v
            elif k == "keep_daemons" and isinstance(v, bool):
                good[k] = v
            elif k in COUNTS and isinstance(v, int) and not isinstance(v, bool) and v >= 0:
                good[k] = v
        if good:
            out[name] = {k: good[k] for k in KEYS if k in good}
    return out


def profile(root, repo_profiles, light, cores=None):
    """The profile a run uses: the PC's, with the repo's own overrides (pipe.json "profiles") on
    top, every key filled in and bad values replaced by the defaults."""
    cores = cores or os.cpu_count() or 2
    name = "light" if light else "normal"
    base = defaults(cores)[name]
    data = read(root)
    out = dict(base)
    for layer in ((data.get("profiles") or {}).get(name), (repo_profiles or {}).get(name)):
        if isinstance(layer, dict):
            out.update({k: v for k, v in layer.items() if k in KEYS})
    if out["priority"] not in PRIORITIES:
        out["priority"] = base["priority"]
    if out["blender_device"] not in BLENDER_DEVICES:
        out["blender_device"] = base["blender_device"]
    for k in COUNTS:
        if not isinstance(out[k], int) or isinstance(out[k], bool) or out[k] < 0:
            out[k] = base[k]
    out["cores"] = min(out["cores"], cores)
    out["keep_daemons"] = bool(out["keep_daemons"])
    out["name"] = name
    return out


def describe(p, cores):
    parts = [p["priority"].replace("-", " ") + " priority",
             f"{p['cores']} of {cores} cores" if p["cores"] else "all cores"]
    if p["gradle_heap"] or p["kotlin_heap"]:
        parts.append("Gradle " + (f"{p['gradle_heap']} MB" if p["gradle_heap"] else "default") +
                     ", Kotlin " + (f"{p['kotlin_heap']} MB" if p["kotlin_heap"] else "default"))
    parts.append("daemons kept" if p["keep_daemons"] else "daemons stopped after")
    return ", ".join(parts)


def env(p):
    """The environment a run gets for its profile."""
    out = {"PIPE_BLENDER_THREADS": str(p["blender_threads"] or p["cores"]),
           "PIPE_BLENDER_FREE_RAM": str(p["blender_free_ram"]),
           "PIPE_BLENDER_MAX_RAM": str(p["blender_max_ram"]),
           "PIPE_BLENDER_DEVICE": p["blender_device"],
           "PIPE_BLENDER_TILE": str(p["blender_tile"])}
    if p["cores"]:
        out["CARGO_BUILD_JOBS"] = str(p["cores"])
    opts = []
    if p["cores"]:
        opts.append(f"-Dorg.gradle.workers.max={p['cores']}")
    if p["gradle_heap"]:
        opts.append(f"-Dorg.gradle.jvmargs=-Xmx{p['gradle_heap']}m")
    if p["kotlin_heap"]:
        opts.append(f"-Dkotlin.daemon.jvm.options=-Xmx{p['kotlin_heap']}m")
    if opts:
        out["GRADLE_OPTS"] = (os.environ.get("GRADLE_OPTS", "") + " " + " ".join(opts)).strip()
    return out
