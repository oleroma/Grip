"""The pipeline: python .agents/py <command> [args]. Agents run it through the bash scripts in
.agents/ (agent-build and so on), which find Python on any machine.

Which file does what:
  branch.py         start, commit, merge: a feature branch's life. park: the PC's folder back on main
  build.py          build
  check.py          check: the full checks
  install.py        install
  publish.py        publish: main on the "latest" release
  switches.py       light, on-the-go
  parts.py          parts: the apps a branch changed
  releases.py       build-number, release-notes, ci-build-place, ci-mark, update-latest, prune-releases, upload-build
  repo_settings.py  repo-settings: a repo's own settings (.agents/pipe.json)
  settings.py       the PC's build profiles
  info.py           info: what Pipe shows before a run
  watch.py          watch: the console window of a PC run without Pipe
  blender.py        blender: how a hook starts Blender (blender_render.py runs inside it)
All of them run on core.py (Ctx, one run of a command), put together from records.py (the run record Pipe
shows), pc.py (the build line, priority and the PC's folders), github.py (builds, PRs and CI runs) and
changes.py (what a branch changed).
"""

import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
for stream in (sys.stdout, sys.stderr):
    # Status lines carry emoji: a Windows console would otherwise print them in its code page.
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

# Every module is read now, before a run checks out another commit under it.
import blender  # noqa: E402
import branch  # noqa: E402
import build  # noqa: E402
import check  # noqa: E402
import info  # noqa: E402
import install  # noqa: E402
import parts  # noqa: E402
import publish  # noqa: E402
import releases  # noqa: E402
import repo_settings  # noqa: E402
import settings  # noqa: E402, F401
import switches  # noqa: E402
import watch  # noqa: E402

COMMANDS = {
    "start": branch.main_start,
    "commit": branch.main_commit,
    "merge": branch.main_merge,
    "park": branch.main_park,
    "build": build.main,
    "check": check.main,
    "install": install.main,
    "publish": publish.main_publish,
    "light": switches.main_light,
    "on-the-go": switches.main_on_the_go,
    "parts": parts.main,
    "build-number": releases.build_number,
    "release-notes": releases.release_notes,
    "ci-build-place": releases.ci_build_place,
    "ci-mark": releases.ci_mark,
    "update-latest": releases.update_latest,
    "prune-releases": releases.prune_releases,
    "upload-build": releases.upload_build,
    "watch": watch.main,
    "info": info.main,
    "repo-settings": repo_settings.main,
    "blender": blender.main,
}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(f"Usage: python .agents/py <{'|'.join(COMMANDS)}> [args]", file=sys.stderr)
        return 2
    return COMMANDS[sys.argv[1]](sys.argv[2:]) or 0


if __name__ == "__main__":
    sys.exit(main())
