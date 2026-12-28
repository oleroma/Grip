"""A repo's build settings: .agents/pipe.json on main, which Olex sets in Pipe (Pipe commits it to
main itself; AGENTS.md allows that one file). Always read from origin/main, so a feature branch made
before a change still follows it.

pipe.json:
  {"build": "pc" | "ci" | "pc-or-ci",       where agent-build auto builds
   "checks": "pc" | "ci" | "pc-or-ci",      where agent-check auto runs the full checks
   "publish": "pc" | "ci" | "pc-or-ci",     where agent-publish auto builds main
   "follow": {"build": ..., ...},           the same three, as set for every repo in Pipe's ⚙️ Settings
   "merge": "check-first" | "free",         check-first: the full checks have to pass before agent-merge
                                            merges; free: it needs no build or checks and doesn't ask;
                                            without it, it merges and the full checks run after
   "ci_builds": "releases",                 CI publishes each phone build as a pre-release; without it, it
                                            keeps the build as an artifact (set in Pipe on the phone)
   "targets": {"oryx-win.exe": {"install": false}, ...},
   "profiles": {"normal": {...}, "light": {...}}}
"profiles" overrides single values of the PC build profiles for this repo (settings.py has the
keys); everything else follows the PC's profiles from Pipe's ⚙️ Settings.
"build", "checks" and "publish" are this repo's own choice (its Build settings page in Pipe); a kind
without one follows "follow", which Pipe writes into every repo's pipe.json when the setting for
every repo changes (each repo, in CI or a cloud session, can read only its own files); then the PC.
A target is a build file by its name without the version. "install": false keeps it out of
agent-install (it's still built and published).

Build speed settings (rust-lld, Gradle's configuration cache) live in each repo's own Cargo and
Gradle config, so every build has them, on the PC and in CI.

Commands, for Pipe: repo-settings get      prints {"settings", "targets", "sha"} as JSON
                    repo-settings set      reads the repo's own settings as JSON on stdin, commits them
                                           ("follow" and "ci_builds" are kept as they are)
                    repo-settings follow   reads {"build": ..., ...} for every repo on stdin, commits
                                           it as "follow" when it changed
"""

import base64
import json
import re
import sys
from pathlib import Path

import releases
import settings as pc_settings

WHERE = ("pc", "ci", "pc-or-ci")
KINDS = ("build", "checks", "publish")
MERGE = {"check-first": "full checks before a merge", "free": "merge without a build or checks"}
PATH = ".agents/pipe.json"


def target_name(filename):
    """oryx-win-0.1.0-270.exe -> oryx-win.exe, gyrophone-0.1.523.apk -> gyrophone.apk."""
    stem, dot, ext = filename.rpartition(".")
    if not dot:
        stem, ext = filename, ""
    stem = re.sub(r"[-_]?v?\d+(\.\d+)+([-+][0-9A-Za-z]+)?$", "", stem)
    return stem + (dot + ext if dot else "")


def clean(data):
    """Only the known keys and values; anything else is dropped."""
    out = {}
    if not isinstance(data, dict):
        return out
    for k in KINDS:
        if data.get(k) in WHERE:
            out[k] = data[k]
    if data.get("merge") in MERGE:
        out["merge"] = data["merge"]
    if data.get("ci_builds") == "releases":
        out["ci_builds"] = "releases"
    follow = clean_follow(data.get("follow"))
    if follow:
        out["follow"] = follow
    targets = {}
    for name, t in (data.get("targets") or {}).items():
        if isinstance(name, str) and isinstance(t, dict) and t.get("install") is False:
            targets[name] = {"install": False}
    if targets:
        out["targets"] = dict(sorted(targets.items()))
    profiles = pc_settings.clean_profiles(data.get("profiles"))
    if profiles:
        out["profiles"] = profiles
    return out


def clean_follow(data):
    """The setting for every repo, without the PC values (the PC is what an unset kind means)."""
    if not isinstance(data, dict):
        return {}
    return {k: data[k] for k in KINDS if data.get(k) in WHERE and data[k] != "pc"}


def read(git):
    """The settings on origin/main; git is a function running git and returning its output."""
    text = git("show", f"origin/main:{PATH}", check=False)
    try:
        return clean(json.loads(text)) if text else {}
    except ValueError:
        return {}


def where(settings, kind):
    """The repo's own choice, else the one for every repo, else the PC."""
    return settings.get(kind) or (settings.get("follow") or {}).get(kind) or "pc"


def installs(settings, filename):
    return ((settings.get("targets") or {}).get(target_name(filename)) or {}).get("install", True)


def _describe(old, new):
    parts = []
    for k in KINDS:
        if old.get(k) != new.get(k):
            parts.append(f"{k} on {new[k]}" if k in new else f"{k} follows every repo's setting")
        elif k not in new and where(old, k) != where(new, k):
            parts.append(f"{k} on {where(new, k)} (every repo's setting)")
    if old.get("merge") != new.get("merge"):
        parts.append(MERGE.get(new.get("merge"), "full checks after a merge"))
    for name in ("normal", "light"):
        a, b = (old.get("profiles") or {}).get(name, {}), (new.get("profiles") or {}).get(name, {})
        for k in pc_settings.KEYS:
            if a.get(k) != b.get(k):
                parts.append(f"{name} {k.replace('_', ' ')} " + (str(b[k]).lower() if k in b else "follows the PC"))
    for name in sorted(set((old.get("targets") or {})) | set((new.get("targets") or {}))):
        a, b = installs(old, name), installs(new, name)
        if a != b:
            parts.append(f"{'install' if b else "don't install"} {name}")
    return ", ".join(parts) or "no change"


def on_main(slug):
    """pipe.json on main as GitHub gives it, {} when the repo has none, None when GitHub didn't answer.
    The folder is listed first: a file that isn't there and no answer look the same."""
    folder, _, name = PATH.rpartition("/")
    files = releases.api(f"repos/{slug}/contents/{folder}?ref=main")
    if not isinstance(files, list):
        return None
    if not any(f["name"] == name for f in files):
        return {}
    return releases.api(f"repos/{slug}/contents/{PATH}?ref=main")


def saved(current):
    """The settings in on_main's answer, or None when GitHub didn't answer."""
    if current is None:
        return None
    try:
        return clean(json.loads(base64.b64decode(current["content"]).decode("utf-8")))
    except (ValueError, KeyError):
        return {}


def main(args):
    s = releases.slug()
    cmd = args[0] if args else ""
    current = on_main(s)
    if current is None:
        # Without this, no answer would look like a repo with no settings, and saving would wipe them.
        error = "Couldn't read the build settings from GitHub (is gh signed in?)."
        print(json.dumps({"error": error}) if cmd == "get" else f"result: failed\n{error}")
        return 0 if cmd == "get" else 1
    sha = current.get("sha", "")
    old = saved(current)
    if cmd == "get":
        rels = releases.api(f"repos/{s}/releases?per_page=10") or []
        names = set()
        for r in rels:
            if re.match(r"^(build/\d+|latest)$", r.get("tag_name", "")) and r.get("assets"):
                names |= {target_name(a["name"]) for a in r["assets"]}
        releases.sh("git", "fetch", "-q", "origin", "main", quiet=True)
        rc, _ = releases.sh("git", "cat-file", "-e", f"origin/main:.agents/py/{Path(__file__).name}", quiet=True)
        print(json.dumps({"settings": old, "targets": sorted(names | set(old.get("targets") or {})), "sha": sha, "applies": rc == 0,
                          "profile_keys": pc_settings.KEYS}))
        return 0
    if cmd in ("set", "follow"):
        try:
            given = json.loads(sys.stdin.read())
        except ValueError:
            print("result: failed\nThe settings weren't valid JSON.")
            return 1
        if cmd == "set":
            new = clean({**(given if isinstance(given, dict) else {}), "follow": old.get("follow"),
                         "ci_builds": old.get("ci_builds")})
        else:
            new = clean({**old, "follow": given})
        if new == old:
            print("result: done\nNo change.")
            return 0
        body = json.dumps(new, indent=2) + "\n"
        fields = {"message": f"Build settings from Pipe: {_describe(old, new)}", "branch": "main",
                  "content": base64.b64encode(body.encode("utf-8")).decode("ascii")}
        if sha:
            fields["sha"] = sha
        answer = releases.api(f"repos/{s}/contents/{PATH}", method="PUT", fields=fields)
        if not isinstance(answer, dict) or "commit" not in answer:
            print("result: failed\nCouldn't commit the settings to main (is gh signed in, and main unprotected?).")
            return 1
        print(f"result: done\nCommitted to main: {fields['message']}.")
        return 0
    print("Usage: repo-settings get | set | follow (JSON on stdin)", file=sys.stderr)
    return 2
