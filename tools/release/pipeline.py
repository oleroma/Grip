"""The build of the pipeline (.agents/hooks/build): every controller's STLs, OrcaSlicer projects and
release zips, made in a copy of the repo, so a build that fails leaves the checkout as it was.

    python tools/release/pipeline.py build          what .agents/hooks/build runs
    python tools/release/pipeline.py build --steps stls       only that step, or several: stls,3mfs
    python tools/release/pipeline.py build case     only the STLs of parts with "case" in the name
    python tools/release/pipeline.py take           copy the last build's STLs into orca_slicer/ again

The copy is build/pipeline/. A build
1. brings it up to date with the checked out files (only changed ones are copied);
2. runs Blender on its Grip.blend, with rebuild.py's steps for each scene with Combi Export presets:
   exports the STLs and builds the ticked OrcaSlicer projects. A scene is skipped when nothing its
   last build was made from (SOURCES, the add-ons) changed since;
3. packs the zips into build/release/<controller>/, named ...-dev.zip.
The finished STLs that differ are copied to the repo's orca_slicer/, where git shows them as changes to
commit, and the 3MFs to build/3mf_builds/, so build/pipeline/ is only the build's work folder.

The steps are stls, 3mfs and zips (.agents/hooks/build-steps); the pipeline gives the one to run as
BUILD_STEP. A step stops when an earlier one is out of date, or its files aren't the ones it made. A build also stops when an add-on is behind its branch on GitHub.
Each step writes the list of its files, with their SHA-256, to build/pipeline/build/lists/<step>.txt.

Blender runs through the pipeline's own starter (.agents/python blender), so Pipe's Blender settings
apply, and "progress:" lines tell Pipe how far each part is.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
COPY = REPO / "build" / "pipeline"
COPIED = ("blender/", "orca_slicer/", "variants/", "tools/", "LICENSE")  # what the copy holds of the repo
SOURCES = ("blender/", "tools/release/rebuild.py")  # a change here builds every scene again; so do project files
# In the copy: {"files": {path: git blob}, "stls" and "3mfs": {scene: {"files", "addons": what it was built from}}}
STATE = "pipeline.json"
STEPS = ("stls", "3mfs", "zips")
NAMES = {"stls": "STLs", "3mfs": "3MFs", "zips": "zips"}
ADDONS = {"stls": ("combi_export",), "3mfs": ("combi_export", "orca_3mf")}
CHECKED = ("combi_export", "orca_3mf", "grip_controls", "blender_tracking")   # the add-ons that must be up to date
TAG = "dev"
ZIPS = "Zips"


def progress(part, done, total, item=""):
    print(("progress: %s %d/%d %s" % (part, done, total, item)).rstrip(), flush=True)


def skipped(part):
    print("progress: %s skipped" % part, flush=True)


def load_state(copy):
    try:
        state = json.loads((copy / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    return {name: state.get(name, {}) for name in ("files", "stls", "3mfs")}


def save_state(copy, state):
    copy.mkdir(parents=True, exist_ok=True)
    (copy / STATE).write_text(json.dumps(state, indent=1, sort_keys=True), encoding="utf-8")


def digest(*texts):
    return hashlib.sha1("\n".join(texts).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# The copy

def tracked(repo):
    """{path: git blob} of the committed files the copy holds."""
    out = subprocess.run(["git", "-C", str(repo), "ls-tree", "-r", "-z", "HEAD"], capture_output=True, check=True).stdout
    files = {}
    for entry in out.decode("utf-8").split("\0"):
        if entry:
            info, path = entry.split("\t", 1)
            if path.startswith(COPIED):
                files[path] = info.split()[2]
    return files


def update_copy(repo, copy, files, state):
    """Copies the files whose committed version changed since the last build, and removes those that are
    gone. An STL the last build exported stays until its committed version changes. Returns the number copied."""
    have, copied = state["files"], 0
    for path in sorted(set(have) - set(files)):
        (copy / path).unlink(missing_ok=True)
        del have[path]
    for path, blob in files.items():
        target = copy / path
        if have.get(path) == blob and target.is_file():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(repo / path, target)
        have[path] = blob
        copied += 1
    return copied


def remove_stale(copy, files, folder, since):
    """Removes the STLs of a scene's folder that are neither committed nor written since: parts that
    were renamed or left out, which would still go into the zips."""
    gone = []
    for stl in sorted((copy / "orca_slicer" / folder).rglob("*.stl")):
        rel = stl.relative_to(copy).as_posix()
        if rel not in files and stl.stat().st_mtime < since:
            stl.unlink()
            gone.append(rel)
    return gone


def clear(paths):
    """Removes files of an earlier build, so one that isn't made again can't pass for a new one."""
    gone = [str(p) for p in paths if p.is_file()]
    for path in gone:
        os.remove(path)
    return gone


def forget_changed(copy, state, steps):
    """Forgets what a step was built from when its files aren't the ones it made any more, so running it
    again really makes them again instead of skipping them as unchanged."""
    for step in steps:
        if state.get(step) and changed_since(copy, step) != []:
            state[step] = {}
            save_state(copy, state)
            print("The %s changed since the %s step made them: all are made again" % (NAMES[step], step), flush=True)


def built_from(files, step):
    """What a scene's STLs or 3MFs are made from in the repo, as one hash."""
    return digest(*("%s %s" % item for item in sorted(files.items())
                    if item[0].startswith(SOURCES) or (step == "3mfs" and item[0].endswith(".3mf"))))


def out_of_date(state, step, addons=None):
    """The scenes whose <step> was built from other files (or, when given, other add-ons) than now;
    ["every scene"] when it was never built."""
    files = built_from(state["files"], step)
    return sorted(scene for scene, was in state[step].items()
                  if was.get("files") != files or addons not in (None, was.get("addons"))) if state[step] else ["every scene"]


def parse_steps(text):
    """The steps in "stls,3mfs", in the order they run; all of them for no text."""
    names = [n.strip().lower() for n in text.split(",") if n.strip()]
    wrong = [n for n in names if n not in STEPS]
    if wrong:
        raise SystemExit("No step %s: the steps are %s" % (", ".join(wrong), ", ".join(STEPS)))
    return [s for s in STEPS if s in names] if names else list(STEPS)


def step_files(copy, step):
    """The files a step makes. The zips are in the repo, the others in its copy."""
    if step == "zips":
        return sorted((repo_of(copy) / "build" / "release").glob("*/*-%s.zip" % TAG))
    folder, pattern = {"stls": ("orca_slicer", "*.stl"), "3mfs": ("build/3mf_builds", "*.3mf")}[step]
    return sorted((copy / folder).rglob(pattern))


def repo_of(copy):
    """The repo a copy (<repo>/build/pipeline) belongs to."""
    return copy.parent.parent


def hand_over_stls(copy):
    """Copies the exported STLs that differ to the repo's orca_slicer/, where git shows them as changes.
    It commits nothing. Returns their paths below the repo."""
    repo = repo_of(copy)
    differ = changed_stls(repo, copy)
    for rel in differ:
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(copy / rel, repo / rel)
    print("note: %d changed STLs copied to %s%s" % (
        len(differ), repo / "orca_slicer", ": commit and push them before the next build" if differ else ""), flush=True)
    return differ


def hand_over_3mfs(copy):
    """Copies the built 3MFs to the repo's own build/3mf_builds/, with rebuild.py's record of what they
    were built from: it names the copy's STLs, so rebuild.py doesn't take them for its own builds."""
    source, target = copy / "build" / "3mf_builds", repo_of(copy) / "build" / "3mf_builds"
    for path in [*step_files(copy, "3mfs"), *source.rglob("stl_hashes.json")]:
        to = target / path.relative_to(source)
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, to)
    print("note: 3MFs are in %s" % target, flush=True)


def remove_dev_zips(release):
    """Removes the last build's zips and their folders (...-dev), so none of a variant that is gone
    stays. Zips with a version are build_release.py's, and stay."""
    for path in release.glob("*/*-" + TAG):
        shutil.rmtree(path)
    clear(release.glob("*/*-%s.zip" % TAG))


def file_list(copy, step):
    """The step's files as lines "<SHA-256>  <path in the copy, or in the repo for the zips>"."""
    lines, root = [], repo_of(copy) if step == "zips" else copy
    for path in step_files(copy, step):
        sha = hashlib.sha256()
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                sha.update(block)
        lines.append("%s  %s" % (sha.hexdigest(), path.relative_to(root).as_posix()))
    return lines


def list_path(copy, step):
    return copy / "build" / "lists" / (step + ".txt")


def write_list(copy, step):
    """lists/<step>.txt: what the step made, for the steps after it to check (and to publish, for the zips)."""
    out = list_path(copy, step)
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = file_list(copy, step)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("note: %d %s made" % (len(lines), NAMES[step]), flush=True)


def changed_since(copy, step):
    """The step's files that were changed, added or removed since it ended; None when it has no list."""
    try:
        was = list_path(copy, step).read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    return sorted({line.split("  ", 1)[1] for line in set(was) ^ set(file_list(copy, step))})


def changed_stls(repo, copy):
    """The copy's STLs that differ from the repo's (path below the repo)."""
    out = []
    for stl in sorted((copy / "orca_slicer").rglob("*.stl")):
        rel = stl.relative_to(copy)
        old = repo / rel
        if not old.is_file() or old.stat().st_size != stl.stat().st_size or old.read_bytes() != stl.read_bytes():
            out.append(rel.as_posix())
    return out


# ---------------------------------------------------------------------------
# Outside Blender

def build(steps, words):
    sys.path.insert(0, str(HERE))
    import rebuild
    if words and "stls" not in steps:
        return "Words pick the STLs to export: they need the stls step"
    files, state = tracked(REPO), load_state(COPY)
    copied = update_copy(REPO, COPY, files, state)
    save_state(COPY, state)
    print("Steps: %s. Copied %d changed files to %s" % (", ".join(steps), copied, COPY), flush=True)
    for step in STEPS[:STEPS.index(steps[0])]:
        changed = changed_since(COPY, step)
        if changed is None:
            return "No list of the %s in %s: run the %s step first." % (NAMES[step], COPY, step)
        if changed:
            return "%d %s changed since the %s step made them: %s. Run that step again." % (
                len(changed), NAMES[step], step, ", ".join(changed[:5]) + (" ..." if len(changed) > 5 else ""))
    forget_changed(COPY, state, steps)
    clear(list_path(COPY, step) for step in STEPS[STEPS.index(steps[0]):])

    in_blender = [s for s in steps if s != "zips"]
    if in_blender:
        blender = rebuild.find_blender()
        if not blender:
            return "Blender not found: put it on PATH or set BLENDER to blender.exe"
        starter = [sys.executable, "-B", str(REPO / ".agents" / "py"), "blender"]
        code = subprocess.call(starter + ["-b", str(COPY / "blender" / "Grip.blend"), "--python-exit-code", "1",
                                          "--python", str(HERE / "pipeline.py"), "--", ",".join(in_blender), *words],
                               env=dict(os.environ, BLENDER=blender))
        if code:
            return code
        if "stls" in steps:
            write_list(COPY, "stls")
            hand_over_stls(COPY)
        if "3mfs" in steps:
            write_list(COPY, "3mfs")
            hand_over_3mfs(COPY)
    return pack(check="3mfs" not in steps) if "zips" in steps else 0


def pack(check):
    """The release zips of every controller, from the copy's files. check: refuse STLs or 3MFs that are
    out of date. Not needed right after the 3mfs step, which an export of some parts (words) doesn't record."""
    import build_release
    state = load_state(COPY)
    for step in ("stls", "3mfs") if check else ():
        old = out_of_date(state, step)
        if old:
            return "No zips: the %s of %s are out of date. Run the %s step first." % (step, ", ".join(old), step)
    out = REPO / "build" / "release"
    remove_dev_zips(out)
    scenes = build_release.load_scenes(str(COPY))
    releases = build_release.releases(scenes)
    progress(ZIPS, 0, len(releases))
    for done, release in enumerate(releases):
        progress(ZIPS, done, len(releases), release.id)
        code = build_release.build(str(COPY), [release], str(out / release.scene.folder), TAG)
        if code:
            return code
    progress(ZIPS, len(releases), len(releases))
    write_list(COPY, "zips")
    print("note: Zips are in %s" % out, flush=True)
    return 0


def take():
    for rel in hand_over_stls(COPY):
        print(rel)
    return 0


# ---------------------------------------------------------------------------
# Inside Blender

def addon_hash(rebuild, step):
    """The hash of the step's add-ons' code: Blender loads the installed ones, not the repo's."""
    parts = []
    for name in ADDONS[step]:
        module = rebuild.addon_module(name)
        if module is None:
            raise SystemExit("The %s add-on is not enabled in this Blender" % name)
        for path in sorted(Path(module.__file__).parent.glob("*.py")):
            parts += [name, path.name, path.read_text(encoding="utf-8")]
    return digest(*parts)


def git_out(folder, *args):
    """git's output in a folder, or None when it failed."""
    r = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                       env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    return r.stdout.strip() if r.returncode == 0 else None


def check_addon(name, folder):
    """Prints which version of an add-on Blender loaded. Returns how many commits its checkout is
    behind its branch on GitHub (0 when it isn't a git checkout, or GitHub can't be reached)."""
    commit = git_out(folder, "log", "-1", "--format=%h %cs %s")
    if commit is None:
        print("Add-on %s: %s (not a git checkout, so not checked)" % (name, folder), flush=True)
        return 0
    notes = []
    if git_out(folder, "fetch", "-q", "origin") is None:
        notes.append("GitHub not reached, so maybe not the latest")
    behind = git_out(folder, "rev-list", "--count", "HEAD..@{u}")
    if behind is None:
        notes.append("its branch isn't on GitHub")
    elif behind != "0":
        notes.append("%s commits behind GitHub" % behind)
    if git_out(folder, "status", "--porcelain"):
        notes.append("with uncommitted changes")
    print("note: Add-on %s: %s, %s%s" % (name, git_out(folder, "branch", "--show-current") or "no branch", commit,
                                   "".join("; " + n for n in notes)), flush=True)
    return int(behind or 0)


def check_addons(rebuild):
    loaded = [(name, rebuild.addon_module(name)) for name in CHECKED]
    old = [name for name, module in loaded if module and check_addon(name, Path(module.__file__).resolve().parent)]
    if old:
        raise SystemExit("Not built: %s behind GitHub. Pull it, then build again." % ", ".join(old))


def count_files(rebuild, scene, words):
    """How many STLs the export writes for the scene, with the parts the words pick."""
    targets = rebuild.addon_module("combi_export.targets")
    total = 0
    for preset in scene.batch_stl_presets:
        for ovrs, items in targets.group_by_signature(targets.iter_export_objects(scene, preset)).values():
            picked = sum(rebuild.matches([obj.name, obj.export_name], words) for _coll, obj, _bl in items)
            total += picked * sum(1 for _ in targets.generate_named_combinations(ovrs)) if picked else 0
    return total


class ExportProgress:
    """Counts the STLs as Combi Export writes them: those of its worker process from the lines it prints,
    the others as they are written. Hands Pipe's thread count to the worker, which doesn't get it otherwise."""

    def __init__(self, rebuild, part, total):
        self.part, self.total, self.done, self.item = part, total, 0, ""
        operator = rebuild.addon_module("combi_export.export_operator")
        self.patches = [(operator.WorkerOutput, "read_lines", self.read_lines(operator.WorkerOutput.read_lines)),
                        (operator, "export_object_stl", self.export_object_stl(operator.export_object_stl)),
                        (operator, "worker_args", self.worker_args(operator.worker_args))]

    def step(self, name):
        self.done += 1
        progress(self.part, min(self.done, self.total), self.total, name)

    def read_lines(self, original):
        def read(output, *args, **kwargs):
            lines = original(output, *args, **kwargs)
            for line in lines:
                if line.startswith("BATCH_STL_PROGRESS:"):
                    self.step(self.item)
                elif " | Permutation " in line:
                    self.item = line.split(" | ")[2]
            return lines
        return read

    def export_object_stl(self, original):
        def export(path, *args, **kwargs):
            result = original(path, *args, **kwargs)
            self.step(os.path.basename(path))
            return result
        return export

    def worker_args(self, original):
        threads = os.environ.get("PIPE_BLENDER_THREADS", "0")

        def args(*rest):
            command = original(*rest)
            return command if threads == "0" else [command[0], "--threads", threads, *command[1:]]
        return args

    def __enter__(self):
        self.originals = [(owner, name, getattr(owner, name)) for owner, name, _ in self.patches]
        for owner, name, new in self.patches:
            setattr(owner, name, new)

    def __exit__(self, *_):
        for owner, name, old in self.originals:
            setattr(owner, name, old)


def build_projects(rebuild, bpy, scene, part):
    """Builds the scene's ticked OrcaSlicer projects one at a time: the support marks of many cases don't
    fit in memory together. Returns the names of those that failed."""
    wanted = [p.name for p in scene.orca_reload.projects if p.use]
    failed = []
    for done, name in enumerate(wanted):
        progress(part, done, len(wanted), name)
        for project in scene.orca_reload.projects:
            project.use = project.name == name
        if name not in rebuild.build_3mfs(bpy, scene):
            failed.append(name)
    for project in scene.orca_reload.projects:
        project.use = project.name in wanted
    progress(part, len(wanted), len(wanted))
    return failed


def project_files(rebuild, scenes, ticked=False):
    """The 3MFs the scenes' OrcaSlicer projects (only the ticked ones) are built as."""
    props = rebuild.addon_module("orca_3mf.props")
    return [Path(props.builds_dir(s, p), os.path.basename(props.project_path(s, p)))
            for s in scenes for p in s.orca_reload.projects if p.use or not ticked]


def export_scene(rebuild, bpy, scene, words, copy, state):
    """Exports a scene's STLs and removes those no part writes any more."""
    part, total = scene.name + " STLs", count_files(rebuild, scene, words)
    started = time.time()
    with ExportProgress(rebuild, part, total):
        rebuild.export_stls(bpy, scene, words)
    progress(part, total, total)
    if not words:
        for folder in getattr(rebuild, "controllers", lambda name: [name])(scene.name):
            for rel in remove_stale(copy, state["files"], folder, started):
                print("Removed %s: no part writes it any more" % rel)


def run_in_blender(bpy, steps, words):
    copy = Path(bpy.data.filepath).resolve().parent.parent
    sys.path.insert(0, str(copy / "tools" / "release"))
    import rebuild
    state = load_state(copy)
    scenes = [s for s in bpy.data.scenes if len(getattr(s, "batch_stl_presets", ()))]
    if not scenes:
        raise SystemExit("No scene with Combi Export presets in Grip.blend, or the add-on is not enabled in this Blender")
    check_addons(rebuild)
    names = [s.name for s in scenes]
    for step in ADDONS:  # a scene that is gone doesn't count as out of date
        state[step] = {name: was for name, was in state[step].items() if name in names}
    now = {step: {"files": built_from(state["files"], step), "addons": addon_hash(rebuild, step)} for step in ADDONS}
    if "stls" not in steps:
        old = [name for name in names if state["stls"].get(name) != now["stls"]]
        if old:
            raise SystemExit("No 3MFs: the STLs of %s are out of date. Run the stls step first." % ", ".join(old))
    if "3mfs" in steps:
        paths = [os.path.normcase(p) for p in project_files(rebuild, scenes, ticked=True)]
        twice = sorted({os.path.basename(p) for p in paths if paths.count(p) > 1})
        if twice:
            raise SystemExit("Two ticked OrcaSlicer projects write the same 3MF: %s" % ", ".join(twice))
    rebuild.use_live_case(bpy)
    todo = []
    for step in steps:
        for scene in scenes:
            part = scene.name + (" STLs" if step == "stls" else " 3MFs")
            again = step == "3mfs" and ("stls", scene) in todo
            if state[step].get(scene.name) == now[step] and not words and not again:
                print("%s: nothing changed since the last build" % part, flush=True)
                skipped(part)
                continue
            progress(part, 0, count_files(rebuild, scene, words) if step == "stls" else sum(p.use for p in scene.orca_reload.projects))
            todo.append((step, scene))
    for step, scene in todo:
        state[step].pop(scene.name, None)
        if step == "stls":
            state["3mfs"].pop(scene.name, None)  # made from the old STLs
        save_state(copy, state)  # a build that stops half way is made again
        if step == "stls":
            export_scene(rebuild, bpy, scene, words, copy, state)
        else:
            # rebuild.py builds a project whose 3MF is missing. Its own check looks only at the STLs, not at the
            # settings and support marks in the .blend, and counts an old 3MF as built when the new one fails.
            clear(project_files(rebuild, [scene]))
            failed = build_projects(rebuild, bpy, scene, scene.name + " 3MFs")
            if failed:
                raise SystemExit("Not built: %s (the reason is above)" % ", ".join(failed))
        if not words:
            state[step][scene.name] = now[step]
        save_state(copy, state)
    if "3mfs" in steps:
        ticked = {os.path.normcase(p) for p in project_files(rebuild, scenes, ticked=True)}
        for path in clear(p for p in (copy / "build" / "3mf_builds").rglob("*.3mf") if os.path.normcase(p) not in ticked):
            print("Removed %s: no ticked project makes it" % path)
    return 0


def main():
    try:
        import bpy
    except ImportError:
        command, words = (sys.argv[1:2] or [""])[0], sys.argv[2:]
        if command == "build":
            steps = os.environ.get("BUILD_STEP", "")
            if words[:1] == ["--steps"]:
                steps, words = (words[1:2] or [""])[0], words[2:]
            return build(parse_steps(steps), words)
        if command == "take" and not words:
            return take()
        return __doc__
    steps, *words = sys.argv[sys.argv.index("--") + 1:]
    return run_in_blender(bpy, parse_steps(steps), words)


if __name__ == "__main__":
    sys.exit(main())
