"""agent-install: installs a build made by agent-build pc, which runs this itself after building.
Run it on its own to install without building.

Usage: agent-install [<version>-<commit> | <n>]   on the PC, in D:\\dev\\<repo>
  no argument: the newest build; <version>-<commit>: that build from build/builds/;
  <n>: build n (a CI build too), downloaded from its build/<n> pre-release if not in build/builds/;
  a build of an open feature also checks out that feature's branch in the repo, as a PC build does.
Installs each APK on the phone (in place, never a downgrade), then runs the repo's install hook, if
it has one, for the other build files. For each APK it couldn't install it prints
"phone-away: <path>", so agent-build can say the phone gets it from the pre-release. It ends
"failed" when an install or the install hook failed; no phone connected is not a failure.
"""

import os
import re
import shutil
import subprocess

from core import Ctx, Finish, die

STEPS = ["Find the build", "Install"]
VERSION_RE = re.compile(r"^[A-Za-z0-9._+-]+$")
RECONNECT_WAIT_SECONDS = 20


class Install:
    def __init__(self, c, args):
        self.c = c
        self.build_id = args[0] if args else ""
        self.notes = []
        self.failed = False

    def show_branch(self, sha):
        """Checks out, in the repo, the open feature branch whose build is <sha>, as a PC build does.
        Skipped, with a note, while a PC build or check has the lock or tracked files have changes."""
        c = self.c
        prs = c.api(f"repos/{c.slug}/commits/{sha}/pulls") or []
        branch = next((p["head"]["ref"] for p in prs if p.get("state") == "open" and p["base"]["ref"] == "main"), "")
        if not branch:
            return
        c.drop_dead_lock()
        try:
            fd = os.open(str(c.lock_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{c.lock_pid} {c.repo.name} {branch}\n".encode())
            os.close(fd)
        except FileExistsError:
            self.notes.append(f"{branch} not checked out: a PC build or check is running.")
            return
        try:
            if c.git("status", "--porcelain", "--untracked-files=no", check=False):
                self.notes.append(f"{branch} not checked out: {c.repo} has changes.")
                return
            if c.git_ok("fetch", "origin", branch) and c.checkout_pushed(branch):
                c.git("fetch", "-q", "origin", "main:main", check=False)
                c.status(f"🖥️ {branch} checked out on the PC.")
            else:
                self.notes.append(f"Couldn't check out {branch}.")
        finally:
            c.release_lock()

    def find(self):
        c = self.c
        builds = c.build_dir / "builds"
        if not self.build_id:
            newest = builds / ".newest-build"
            if not newest.exists():
                die("No build to install yet: run agent-build pc first.")
            self.build_id = newest.read_text().splitlines()[0].strip()
        n = self.build_id.removeprefix("build/")
        if n.isdigit() and not c.local_builds():
            rel = c.release(n)
            if not rel:
                die(f"No build/{n} pre-release.")
            title = rel.get("name") or ""
            # The title becomes a folder name: without "/" it stays inside build/builds/.
            if not VERSION_RE.match(title):
                die(f"build/{n} has an odd title: {title}")
            commit = c.api(f"repos/{c.slug}/commits/build/{n}") or {}
            sha = commit.get("sha", "")
            if not sha:
                die(f"Couldn't find the commit of build/{n}.")
            self.build_id = f"{title}-{sha[:7]}"
            folder = builds / self.build_id
            if not folder.is_dir():
                folder.mkdir(parents=True)
                if not c.gh("release", "download", f"build/{n}", "-R", c.slug, "-D", str(folder)).ok:
                    shutil.rmtree(folder, ignore_errors=True)
                    die(f"Couldn't download the files of build/{n}.")
            self.show_branch(sha)
        folder = builds / self.build_id
        if not folder.is_dir():
            have = " ".join(sorted(p.name for p in builds.iterdir())) if builds.is_dir() else ""
            die(f"No build {self.build_id} in build/builds/. Builds there: {have}")
        paths = sorted(p for p in folder.iterdir() if p.is_file())
        if not paths:
            die(f"Build {self.build_id} has no build files.")
        return paths

    # The phone

    def adb(self, *args):
        return self.c.run(["adb", *args], env={"MSYS_NO_PATHCONV": "1"})

    def notify(self, title, text):
        self.adb("shell", f"cmd notification post -t '{title}' agent-install '{text}'")

    def install_apk(self, apk):
        """Returns (note, away)."""
        title = apk.name.removesuffix(".apk")
        if not shutil.which("adb"):
            return "Not installed: adb not found.", True
        # A tab ends the device name, which may hold spaces.
        ids = [line.split("\t")[0] for line in self.adb("devices").out.splitlines()[1:]
               if line.split("\t")[-1:] == ["device"]]
        if not ids:
            return "Not installed: no phone connected.", True
        if len(ids) > 1:
            # One phone can be listed twice (on USB and wireless): use the first when every entry is it.
            serials = {self.adb("-s", d, "shell", "getprop", "ro.serialno").out.strip() for d in ids}
            if len(serials) != 1 or not next(iter(serials)):
                return "Not installed: more than one device connected.", True
            os.environ["ANDROID_SERIAL"] = ids[0]
        self.adb("shell", "cmd vibrator_manager synced oneshot 200")
        self.notify(title, "Installing now")
        # -r keeps app data. Without -d, adb refuses a downgrade instead of wiping data.
        out = self.adb("install", "-r", str(apk))
        text = out.out + out.err
        if "Success" not in text and "Failure [" not in text:
            # No answer from the package manager: the link dropped (wireless adb). Wait once.
            self.c.log(f"The install got no answer; waiting up to {RECONNECT_WAIT_SECONDS} s for the phone and trying once more.")
            try:
                subprocess.run(["adb", "wait-for-device"], timeout=RECONNECT_WAIT_SECONDS, capture_output=True)
            except subprocess.TimeoutExpired:
                pass
            out = self.adb("install", "-r", str(apk))
            text = out.out + out.err
        if "Success" in text:
            self.notify(title, "Install complete")
            return "Installed on the phone.", False
        self.notify(title, "Install failed")
        self.failed = True
        if "VERSION_DOWNGRADE" in text:
            return "Not installed: it's a downgrade, which would wipe app data.", False
        m = re.search(r".*(Failure|Error|offline|not found).*", text)
        return f"Install failed: {m.group(0).strip() if m else 'no answer from the phone (see the log)'}", True

    def run(self):
        c = self.c
        c.mode = "pc"
        if not os.environ.get("PIPE_IN_BUILD"):
            c.start_record("install", STEPS, window=False)
            c.step("Find the build")
        paths = self.find()
        import repo_settings
        rs = c.repo_settings()
        skipped = [p for p in paths if not repo_settings.installs(rs, p.name)]
        if skipped:
            paths = [p for p in paths if p not in skipped]
            self.notes += [f"{p.name}: not installed (install is off in the build settings)." for p in skipped]
        c.set_record(version=self.build_id)
        c.step("Install")
        has_hook = (c.hooks / "install").exists()
        for p in paths:
            if p.name.endswith(".apk"):
                note, away = self.install_apk(p)
                self.notes.append(f"{p.name}: {note}")
                if away:
                    c.out(f"phone-away: {p}")
            elif not has_hook:
                self.notes.append(f"{p.name}: not an APK, ask Olex whether to install it.")
        if has_hook and paths:
            out = c.build_dir / "logs" / "install-output.txt"
            if not c.run_hook("install", out, self.build_id, *paths):
                self.notes.append("The install hook failed; see the log.")
                self.failed = True
            self.notes += [line[len("note: "):] for line in c.hook_output(out) if line.startswith("note: ")]
        if self.failed:
            c.status(f"❌ Install of build {self.build_id} failed.")
            raise Finish("failed", f"Install of build {self.build_id} failed:", *self.notes)
        if any("Installed on the phone" in n for n in self.notes):
            c.status(f"📲 Build {self.build_id} installed on the phone.")
        raise Finish("done", f"Installed build {self.build_id}:", *self.notes)


def main(args):
    ctx = Ctx("agent-install")
    ctx.main(lambda: Install(ctx, args).run())

