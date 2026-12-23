"""agent-publish, agent-light and agent-on-the-go.

agent-publish publishes main as it is now, when Olex asks: builds main's newest commit with every
part, publishes it as a pre-release on its build/<n> tag, and puts its files on the "latest" release.
  agent-publish auto --pc-online|--pc-offline   in the cloud, with main checked out
  agent-publish pc [--anyway]   on the PC, in D:\\dev\\<repo>: agent-build pc main --force --replace, then
                                update-latest; ends "use-ci" while on the go is on, without --anyway
  agent-publish ci    in the cloud, with main checked out: builds in CI (fallback.yml), then prune.yml

agent-light turns light builds on or off, for when Olex games or does other heavy work: every PC
build and check, in every repo, runs at idle priority on half the cores with small memory, and stops
its build daemons when it ends. Usage, on the PC: agent-light on | off | status

agent-on-the-go is for when Olex is away with the PC on battery: while it's on, in every repo, the PC only
installs, and an agent's PC build, check or publish ends "use-ci". Runs Olex starts in Pipe go on.
Usage, on the PC: agent-on-the-go on | off | status
"""

import json
import os
import subprocess
import sys
import time
from datetime import datetime

from build import PC_STEPS
from core import HANDED_ON_CANCEL_SECONDS, Ctx, Finish, die

UPLOAD_WAIT_TRIES = 60
UPLOAD_WAIT_SECONDS = 10


def read_record(c):
    """Takes over the run record as the build inside this publish, or its upload, left it."""
    try:
        c.record = json.loads(c.record_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        c.log("Couldn't read the run record again.")


def wait_for_upload(c, n):
    """Waits until build <n>'s files are on GitHub: the upload may still run in the background. False
    when it failed or never came."""
    for _ in range(UPLOAD_WAIT_TRIES):
        if c.has_files(n):
            return True
        read_record(c)
        if any(s["name"] == "Publish" and s["state"] == "failed" for s in c.record["steps"]):
            return False
        time.sleep(UPLOAD_WAIT_SECONDS)
    return False


def publish(c, args):
    anyway = "--anyway" in args
    args = [a for a in args if a != "--anyway"]
    mode = args[0] if args else ""
    usage = "Usage: agent-publish auto --pc-online|--pc-offline | agent-publish pc [--anyway] | agent-publish ci"
    if not (c.hooks / "build").exists():
        raise Finish("no-build", "This repo has no build to publish (no .agents/hooks/build).")
    if c.local_builds():
        raise Finish("local-only", "This repo's builds stay on the PC (.agents/hooks/local-builds), so there's nothing to publish.",
                     "Its releases are a separate step of its own: see its README.")
    if mode == "auto":
        mode = c.pick_mode("", args[1] if len(args) > 1 else "", "publish")
        c.mode = mode
    latest = c.url("/releases/tag/latest")
    if mode == "pc":
        if not anyway:
            c.stop_on_the_go("agent-publish ci")
        # agent-build's own PC build of main. --replace: Olex asked for main, also when another open
        # feature has the newest build. Its status lines show here as they come. Both keep one run
        # record: the build fills it in, and PIPE_PART_OF_RUN leaves its end to this run.
        c.branch = "main"
        c.start_record("build", PC_STEPS)
        out = c.build_dir / "logs" / f"publish-build-{datetime.now().strftime('%Y%m%d-%H%M%S')}.txt"
        word = ""
        with open(out, "w", encoding="utf-8") as f:
            p = subprocess.Popen([sys.executable, "-B", str(c.agents_dir / "py"), "build", "pc", "main", "--force", "--replace"],
                                 env=dict(os.environ, PIPE_PART_OF_RUN=str(os.getpid())),
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            c.child_grace = HANDED_ON_CANCEL_SECONDS
            c.child = p
            for raw in p.stdout:
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                f.write(line + "\n")
                if line.startswith("status: "):
                    print(line, flush=True)
                if line.startswith("result: "):
                    word = line[len("result: "):]
            p.wait()
            c.child = None
        read_record(c)
        if word != "done":
            die(f'The PC build of main ended "{word or "without a result"}": see {out}.')
        c.git("fetch", "-q", "origin", "main")
        sha = c.git("rev-parse", "origin/main")
        n = c.newest_build_tag(sha)
        if not n:
            die(f"The PC build of main passed but no build/<n> tag is on main's commit (see {out}).")
        uploaded = wait_for_upload(c, n)
        read_record(c)
        c.record.pop("background", None)
        c.step("Publish", "done" if uploaded else "failed")
        if not uploaded:
            c.status(f"❌ Main's build {n} isn't published: its files didn't get to GitHub.")
            die(f"Build {n} of main is made, but its files aren't on GitHub, so the latest release stays as it was.",
                f"The upload's log is {c.build_dir}/logs/upload-build-*.log. Run agent-publish again.")
        c.record["steps"].append({"name": "Latest release", "state": "pending"})
        c.step("Latest release")
        if not c.run([sys.executable, "-B", str(c.agents_dir / "py"), "update-latest"]).ok:
            die(f"Published build {n}, but updating the latest release failed.")
        if (c.api(f"repos/{c.slug}") or {}).get("private"):
            # As after any PC build of a private repo (upload-build), whose prune.yml runs only by hand.
            c.run([sys.executable, "-B", str(c.agents_dir / "py"), "prune-releases"])
        c.status(f"📦 Main published as build {n} with every part: [latest release]({latest})")
        raise Finish("done", f"Published main as build {n}: {c.url(f'/releases/tag/build/{n}')}", f"Latest release: {latest}")
    if mode != "ci":
        die(usage)
    # CI builds main as pushed: nothing needs checking out.
    c.git("fetch", "-q", "origin", "main")
    c.branch = "main"
    c.head = "origin/main"
    sha = c.git("rev-parse", c.head)
    ok, run_id, url = c.run_fallback()
    if not ok:
        c.status(f"❌{c.what_emoji()} Publishing main failed in CI: [CI run]({url})")
        die(f"The CI build of main failed: {url}", f"Failed: {c.failed_steps(run_id)}")
    n = c.newest_build_tag(sha)
    if not n:
        die(f"The CI run passed but no build/<n> tag is on main's commit: {url}")
    if not c.gh("workflow", "run", "prune.yml", "-R", c.slug, "--ref", "main").ok:
        die(f"Published build {n}, but couldn't start prune.yml to update the latest release.")
    c.status(f"📦 Main published as build {n} with every part; the [latest release]({latest}) updates in a minute.")
    raise Finish("done", f"Published main as build {n}: {c.url(f'/releases/tag/build/{n}')}",
                 f"prune.yml is updating the latest release: {latest}")


def light(c, args):
    what = args[0] if args else "status"
    if what == "on":
        c.light_file.write_text("")
        c.status("🪶 Light builds on: idle priority, half the cores, small memory, no daemons left running.")
    elif what == "off":
        c.light_file.unlink(missing_ok=True)
        c.status("🏎️ Full builds on: below normal priority, every core.")
    elif what != "status":
        die("Usage: agent-light on | off | status")
    mode = "Light builds are on" if c.light_file.exists() else "Full builds are on"
    raise Finish("done", f"{mode} (a running build keeps its settings until it ends).")


def on_the_go(c, args):
    what = args[0] if args else "status"
    if what == "on":
        c.on_the_go_file.write_text("")
        c.status("🔋 On the go: the PC only installs, builds and checks run in CI.")
    elif what == "off":
        c.on_the_go_file.unlink(missing_ok=True)
        c.status("🔌 On the go is off: the PC builds again.")
    elif what != "status":
        die("Usage: agent-on-the-go on | off | status")
    raise Finish("done", f"On the go is {'on' if c.on_the_go_file.exists() else 'off'} (a run already going or waiting on the PC goes on).")


def main_publish(args):
    ctx = Ctx("agent-publish")
    ctx.main(lambda: publish(ctx, args))


def main_light(args):
    ctx = Ctx("agent-light")
    ctx.main(lambda: light(ctx, args))


def main_on_the_go(args):
    ctx = Ctx("agent-on-the-go")
    ctx.main(lambda: on_the_go(ctx, args))
