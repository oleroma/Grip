"""The build of the pipeline (.agents/hooks/build): every controller's STLs, OrcaSlicer projects and
release zips, made in a copy of the repo so the checkout never changes.

    python tools/release/pipeline.py build          what .agents/hooks/build runs
    python tools/release/pipeline.py build case     only the STLs of parts with "case" in the name
    python tools/release/pipeline.py take           copy the last build's STLs into orca_slicer/, to commit

The copy is build/pipeline/. A build
1. brings it up to date with the checked out files (only changed ones are copied);
2. runs Blender on its Grip.blend, with rebuild.py's steps for each scene with Combi Export presets:
   exports the STLs and builds the ticked OrcaSlicer projects. A scene is skipped when nothing its
   last build was made from (SOURCES, the two add-ons) changed since;
3. packs the zips into build/pipeline/build/release/<controller>/, named ...-dev.zip.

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
STATE = "pipeline.json"   # in the copy: {"files": {path: git blob}, "scenes": {scene: what it was built from}}
ADDONS = ("combi_export", "orca_3mf")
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
    return {"files": state.get("files", {}), "scenes": state.get("scenes", {})}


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


def built_from(files, addons):
    """What a scene's STLs and projects are made from, as one hash."""
    return digest(addons, *("%s %s" % item for item in sorted(files.items())
                            if item[0].startswith(SOURCES) or item[0].endswith(".3mf")))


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

def build(words):
    sys.path.insert(0, str(HERE))
    import rebuild
    files, state = tracked(REPO), load_state(COPY)
    copied = update_copy(REPO, COPY, files, state)
    save_state(COPY, state)
    print("Copied %d changed files to %s" % (copied, COPY), flush=True)

    blender = rebuild.find_blender()
    if not blender:
        return "Blender not found: put it on PATH or set BLENDER to blender.exe"
    starter = [sys.executable, "-B", str(REPO / ".agents" / "py"), "blender"]
    code = subprocess.call(starter + ["-b", str(COPY / "blender" / "Grip.blend"), "--python-exit-code", "1",
                                      "--python", str(HERE / "pipeline.py"), "--", *words],
                           env=dict(os.environ, BLENDER=blender))
    return code or pack()


def pack():
    """The release zips of every controller, from the copy's files."""
    import build_release
    out = COPY / "build" / "release"
    if out.exists():
        shutil.rmtree(out)  # only this script writes here: no zip of a variant that is gone stays
    scenes = build_release.load_scenes(str(COPY))
    releases = build_release.releases(scenes)
    progress(ZIPS, 0, len(releases))
    for done, release in enumerate(releases):
        progress(ZIPS, done, len(releases), release.id)
        code = build_release.build(str(COPY), [release], str(out / release.scene.folder), TAG)
        if code:
            return code
    progress(ZIPS, len(releases), len(releases))
    write_list(out)
    differ = changed_stls(REPO, COPY)
    if differ:
        print("%d STLs differ from the committed ones. To commit them: python tools/release/pipeline.py take" % len(differ))
    return 0


def write_list(out):
    """zips.txt: every zip with its SHA-256, the file the pipeline keeps and publishes for the build."""
    lines = []
    for sums in sorted(out.glob("*/SHA256SUMS.txt")):
        lines += ["%s  %s" % (line.split()[0], line.split()[1]) for line in sums.read_text().splitlines()]
    (out / "zips.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def take():
    differ = changed_stls(REPO, COPY)
    for rel in differ:
        (REPO / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(COPY / rel, REPO / rel)
        print(rel)
    print("%d STLs copied to orca_slicer/." % len(differ))
    return 0


# ---------------------------------------------------------------------------
# Inside Blender

def addon_hash(rebuild):
    """The hash of the two add-ons' code: Blender loads the installed ones, not the repo's."""
    parts = []
    for name in ADDONS:
        module = rebuild.addon_module(name)
        if module is None:
            raise SystemExit("The %s add-on is not enabled in this Blender" % name)
        for path in sorted(Path(module.__file__).parent.glob("*.py")):
            parts += [name, path.name, path.read_text(encoding="utf-8")]
    return digest(*parts)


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


def run_in_blender(bpy, words):
    copy = Path(bpy.data.filepath).resolve().parent.parent
    sys.path.insert(0, str(copy / "tools" / "release"))
    import rebuild
    state = load_state(copy)
    scenes = [s for s in bpy.data.scenes if len(getattr(s, "batch_stl_presets", ()))]
    if not scenes:
        raise SystemExit("No scene with Combi Export presets in Grip.blend, or the add-on is not enabled in this Blender")
    key = built_from(state["files"], addon_hash(rebuild))
    rebuild.use_live_case(bpy)
    todo = []
    for scene in scenes:
        stl, mf = scene.name + " STLs", scene.name + " 3MFs"
        if state["scenes"].get(scene.name) == key and not words:
            print("%s: nothing changed since its last build" % scene.name, flush=True)
            skipped(stl)
            skipped(mf)
            continue
        total = count_files(rebuild, scene, words)
        progress(stl, 0, total)
        progress(mf, 0, sum(p.use for p in scene.orca_reload.projects))
        todo.append((scene, stl, mf, total))
    for scene, stl, mf, total in todo:
        state["scenes"].pop(scene.name, None)
        save_state(copy, state)  # a build that stops half way is made again
        started = time.time()
        with ExportProgress(rebuild, stl, total):
            rebuild.export_stls(bpy, scene, words)
        progress(stl, total, total)
        if not words:
            for folder in getattr(rebuild, "controllers", lambda name: [name])(scene.name):
                for rel in remove_stale(copy, state["files"], folder, started):
                    print("Removed %s: no part writes it any more" % rel)
        # rebuild.py builds a project whose 3MF is missing. Its own check looks only at the STLs, not at the
        # settings and support marks in the .blend, and counts an old 3MF as built when the new one fails.
        clear(project_files(rebuild, [scene]))
        failed = build_projects(rebuild, bpy, scene, mf)
        if failed:
            raise SystemExit("Not built: %s (the reason is above)" % ", ".join(failed))
        if not words:
            state["scenes"][scene.name] = key
            save_state(copy, state)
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
            return build(words)
        if command == "take" and not words:
            return take()
        return __doc__
    return run_in_blender(bpy, sys.argv[sys.argv.index("--") + 1:])


if __name__ == "__main__":
    sys.exit(main())
