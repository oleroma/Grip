"""agent-light and agent-on-the-go: the two switches for every PC run, each a file in the folder that
holds the repos (D:\\dev).

agent-light turns light builds on or off, for when Olex games or does other heavy work: every PC
build and check, in every repo, runs at idle priority on half the cores with small memory, and stops
its build daemons when it ends. Usage, on the PC: agent-light on | off | status

agent-on-the-go is for when Olex is away with the PC on battery: while it's on, in every repo, the PC only
installs, and an agent's PC build, check or publish ends "use-ci". Runs Olex starts in Pipe go on.
Usage, on the PC: agent-on-the-go on | off | status
"""

from base import Finish, die
from core import Ctx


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


def main_light(args):
    ctx = Ctx("agent-light")
    ctx.main(lambda: light(ctx, args))


def main_on_the_go(args):
    ctx = Ctx("agent-on-the-go")
    ctx.main(lambda: on_the_go(ctx, args))
