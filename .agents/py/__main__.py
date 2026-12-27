"""The pipeline: python .agents/py <command> [args]. Agents run it through the bash scripts in
.agents/ (agent-build and so on), which find Python on any machine.

Commands: start, commit, build, check, install, merge, publish, light, on-the-go (the agent-* scripts), and
build-number, release-notes, update-latest, prune-releases, upload-build, watch, info,
repo-settings and blender (their helpers, what Pipe asks, and what a hook starts Blender with).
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
import publish  # noqa: E402
import releases  # noqa: E402
import repo_settings  # noqa: E402
import settings  # noqa: E402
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
    "light": publish.main_light,
    "on-the-go": publish.main_on_the_go,
    "build-number": releases.build_number,
    "release-notes": releases.release_notes,
    "ci-build-place": releases.ci_build_place,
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
