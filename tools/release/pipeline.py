"""The build of the pipeline (.agents/hooks/build): every controller's STLs, OrcaSlicer projects and
release zips, made right in the repo, so nothing is on the disk twice.

    python tools/release/pipeline.py build          what .agents/hooks/build runs
    python tools/release/pipeline.py build --steps stls       only that step, or several: stls,3mfs
    python tools/release/pipeline.py build case     only the STLs of parts with "case" in the name (words
                                                    as in the README), and only the 3MFs whose STLs or settings changed
    python tools/release/pipeline.py build --steps 3mfs,zips GripV_case_hollow     only the 3MFs with this in the name
    python tools/release/pipeline.py build --steps zips GripV-hollow               only the zips with this in the name

The words pick what the first step makes; the steps after it make what that changes. In CI a build has the same steps,
and a fourth one, release (.github/workflows/fallback.yml).

The steps (.agents/hooks/build-steps; the pipeline gives the one to run as BUILD_STEP):
  stls   exports every scene with Combi Export presets into orca_slicer/, where git shows the changes.
         It commits nothing.
  3mfs   builds the ticked OrcaSlicer projects from those STLs into build/3mf_builds/.
  zips   packs both into build/release/<controller>/, named ...-dev.zip.
stls and 3mfs run rebuild.py's steps in Blender on blender/Grip.blend, which is read and never saved. A
scene is skipped when nothing its last build was made from (SOURCES, the add-ons) changed since.

STLs replaced by hand are used as they are, with a note; only the stls step on its own exports over them.
A step stops when an earlier one is out of date, stopped half way, or misses files it made. A build also
stops when an add-on is behind its branch on GitHub.
Each step writes the list of its files, with their SHA-256, to build/lists/<step>.txt.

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
SOURCES = ("blender/", "tools/release/rebuild.py")  # a change here builds every scene again; so do project files
PROJECTS = "orca_slicer/"  # its .3mf files are the 3MFs' sources too
# In place of what a scene's STLs were built from: they come from an earlier CI build (ci_build.py start).
FROM_BUILD = "from build"
# {"files": {source: git blob}, "stls" and "3mfs": {scene: {"files", "addons": what it was built from}},
#  "made": {scene: [STLs its last export wrote], "3mfs": [3MFs the last build made]}}
STATE = "build/pipeline.json"
STEPS = ("stls", "3mfs", "zips")
CI_STEPS = (*STEPS, "release")   # release_zips.py publishes; a PC build never does
NAMES = {"stls": "STLs", "3mfs": "3MFs", "zips": "zips"}
ADDONS = {"stls": ("combi_export",), "3mfs": ("combi_export", "orca_3mf")}
CHECKED = ("combi_export", "orca_3mf", "grip_controls", "blender_tracking")   # the add-ons that must be up to date
TAG = "dev"
ZIPS = "Zips"


def progress(part, done, total, item=""):
    print(("progress: %s %d/%d %s" % (part, done, total, item)).rstrip(), flush=True)


def skipped(part):
    print("progress: %s skipped" % part, flush=True)


def load_state(repo):
    try:
        state = json.loads((repo / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    return {name: state.get(name, {}) for name in ("files", "stls", "3mfs", "made")}


def save_state(repo, state):
    path = repo / STATE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=1, sort_keys=True), encoding="utf-8")


def digest(*texts):
    return hashlib.sha1("\n".join(texts).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# What a build is made from, and what it made

def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True).stdout.decode("utf-8")


def is_source(path):
    return path.startswith(SOURCES) or (path.startswith(PROJECTS) and path.endswith(".3mf"))


def sources(repo):
    """{path: git blob} of the files the STLs and 3MFs are made from, as they are on the disk now."""
    files = {}
    for entry in git(repo, "ls-tree", "-r", "-z", "HEAD").split("\0"):
        if entry:
            info, path = entry.split("\t", 1)
            if is_source(path):
                files[path] = info.split()[2]
    # Changed, but not committed. Not asked about the STLs: git would read all of them.
    asked = (*SOURCES, ":(glob)" + PROJECTS + "**/*.3mf")
    for path in git(repo, "diff", "--name-only", "-z", "HEAD", "--", *asked).split("\0"):
        if is_source(path):
            if (repo / path).is_file():
                files[path] = git(repo, "hash-object", "--", path).strip()
            else:
                files.pop(path, None)
    return files


def remove_stale(repo, made, now):
    """Removes the files an earlier build made (made) and this one didn't (now): parts or projects that were
    renamed or left out, which would still go into the zips. Committed ones stay, for Olex to decide."""
    gone = [rel for rel in sorted(set(made) - set(now)) if (repo / rel).is_file()]
    for rel in gone:
        if git(repo, "ls-files", "--", rel):
            print("note: Nothing makes %s any more, but it's in git and goes into the zips: delete it if it's not needed" % rel, flush=True)
        else:
            (repo / rel).unlink()
            print("Removed %s: nothing makes it any more" % rel, flush=True)


def clear(paths):
    """Removes files of an earlier build, so one that isn't made again can't pass for a new one."""
    gone = [str(p) for p in paths if p.is_file()]
    for path in gone:
        os.remove(path)
    return gone


def names_of(files):
    return ", ".join(files[:5]) + (" ..." if len(files) > 5 else "")


def check_made(repo, step):
    """Why the files of an earlier step can't be used, or None. Changed ones can: it only says so."""
    changed = changed_since(repo, step)
    if changed is None:
        return ("The %s step stopped half way or never ran, so old and new %s may be mixed: run it (again) first."
                % (step, NAMES[step]))
    missing = [rel for rel in changed if not (repo / rel).is_file()]
    if missing:
        return "%d %s are missing: %s. Run the %s step again." % (len(missing), NAMES[step], names_of(missing), step)
    if changed:
        print("note: %d %s aren't the ones the %s step made; used as they are: %s" % (
            len(changed), NAMES[step], step, names_of(changed)), flush=True)
    return None


def stale_projects(repo):
    """The built 3MFs with other STLs in them than there are now, from rebuild.py's records of what each
    project was built from."""
    import rebuild
    hashes, stale = {}, set()
    for path in (repo / "build" / "3mf_builds").rglob(rebuild.RECORD):
        for name, entry in rebuild.load_record(str(path)).items():
            if not any(path.parent.rglob(name)):
                continue
            for stl, was in rebuild.recorded_stls(entry).items():
                if stl not in hashes:
                    hashes[stl] = rebuild.file_hash(stl)
                if hashes[stl] != was:
                    stale.add(name)
    return sorted(stale)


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


def step_files(repo, step):
    """The files a step makes."""
    folder, pattern = {"stls": ("orca_slicer", "*.stl"), "3mfs": ("build/3mf_builds", "*.3mf"),
                       "zips": ("build/release", "*/*-%s.zip" % TAG)}[step]
    return sorted((repo / folder).glob(pattern) if step == "zips" else (repo / folder).rglob(pattern))


def remove_dev_zips(release):
    """Removes the last build's zips and their folders (...-dev), so none of a variant that is gone
    stays. Zips with a version are build_release.py's, and stay."""
    for path in release.glob("*/*-" + TAG):
        shutil.rmtree(path)
    clear(release.glob("*/*-%s.zip" % TAG))


def file_hash(path):
    sha = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            sha.update(block)
    return sha.hexdigest()


def list_path(repo, step):
    return repo / "build" / "lists" / (step + ".txt")


def write_list(repo, step):
    """lists/<step>.txt, "<SHA-256>  <path in the repo>" per file: what the step made, for the steps after
    it to check (and to publish, for the zips). A step that is running or stopped half way has none."""
    out = list_path(repo, step)
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = ["%s  %s" % (file_hash(path), path.relative_to(repo).as_posix()) for path in step_files(repo, step)]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("note: %d %s made" % (len(lines), NAMES[step]), flush=True)


def changed_since(repo, step):
    """The files on the step's list that were changed or removed since; None when it has no list."""
    try:
        was = list_path(repo, step).read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    entries = [line.split("  ", 1) for line in was if line]
    return [rel for sha, rel in entries if not (repo / rel).is_file() or file_hash(repo / rel) != sha]


# ---------------------------------------------------------------------------
# Outside Blender

def run_blender(rebuild, script, *args):
    """Runs a script on Grip.blend in Blender, without a window. Returns Blender's exit code."""
    blender = rebuild.find_blender()
    if not blender:
        raise SystemExit("Blender not found: put it on PATH or set BLENDER to blender.exe")
    starter = [sys.executable, "-B", str(REPO / ".agents" / "py"), "blender"]
    return subprocess.call(starter + ["-b", str(REPO / "blender" / "Grip.blend"), "--python-exit-code", "1",
                                      "--python", str(script), "--", *args], env=dict(os.environ, BLENDER=blender))


def build(steps, words):
    sys.path.insert(0, str(HERE))
    import rebuild
    state = load_state(REPO)
    state["files"] = sources(REPO)
    save_state(REPO, state)
    print("Steps: %s" % ", ".join(steps), flush=True)
    # Named 3MFs go next to those of the last build, so that one has to be whole
    for step in STEPS[:STEPS.index(steps[0]) + (words != [] and steps[0] == "3mfs")]:
        wrong = check_made(REPO, step)
        if wrong:
            return wrong
    clear([list_path(REPO, "zips")])

    in_blender = [s for s in steps if s != "zips"]
    if in_blender:
        code = run_blender(rebuild, HERE / "pipeline.py", ",".join(in_blender), *words)
        if "stls" in steps:
            changed = git(REPO, "status", "--porcelain", "-uall", "--", "orca_slicer").count(".stl")
            if not list_path(REPO, "stls").is_file():
                print("note: The STL export stopped half way: orca_slicer/ may mix old and new STLs. Run the stls step again.", flush=True)
            elif changed:
                print("note: git shows %d changed STLs in orca_slicer/: look at them, then commit them" % changed, flush=True)
        if code:
            return code
    return pack(check="3mfs" not in steps, words=words if steps[0] == "zips" else []) if "zips" in steps else 0


def pack(check, words=()):
    """The release zips of every controller, or of those with one of the words in their name. check: refuse STLs or 3MFs that are out of date. Not needed
    right after the 3mfs step, which an export of some parts (words) doesn't record."""
    import build_release
    state = load_state(REPO)
    for step in ("stls", "3mfs") if check else ():
        old = out_of_date(state, step)
        if old:
            return "No zips: the %s of %s are out of date. Run the %s step first." % (step, ", ".join(old), step)
    stale = stale_projects(REPO)
    if stale:
        print("note: %d 3MFs still have older STLs in them than orca_slicer/; run the 3mfs step to update them: %s" % (
            len(stale), names_of(stale)), flush=True)
    out = REPO / "build" / "release"
    releases = build_release.releases(build_release.load_scenes(str(REPO)))
    if words:
        import rebuild
        lost = rebuild.unused(words, [[r.id] for r in releases])
        if lost:
            return "No zip has this in its name: %s" % ", ".join(lost)
        releases = [r for r in releases if rebuild.matches([r.id], words)]
    else:
        remove_dev_zips(out)
    progress(ZIPS, 0, len(releases))
    for done, release in enumerate(releases):
        progress(ZIPS, done, len(releases), release.id)
        code = build_release.build(str(REPO), [release], str(out / release.scene.folder), TAG)
        if code:
            return code
    progress(ZIPS, len(releases), len(releases))
    write_list(REPO, "zips")
    print("note: Zips are in %s" % out, flush=True)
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


def main_branch(folder):
    """The add-on's main branch on GitHub, as git names it here (origin/main), or None."""
    named = git_out(folder, "rev-parse", "--abbrev-ref", "origin/HEAD")
    return next((b for b in (named, "origin/main", "origin/master")
                 if b and git_out(folder, "rev-parse", "--verify", "-q", b + "^{commit}")), None)


def check_addon(name, folder, repo=REPO):
    """Prints which version of an add-on Blender loaded. Returns how many commits its checkout is
    behind its branch on GitHub, or behind the main branch when that has all of its commits (its branch
    was merged). 0 when it isn't a git checkout, GitHub can't be reached, or it is the copy in this repo
    (extensions/, as in a CI build): its commits are the repo's own."""
    commit = git_out(folder, "log", "-1", "--format=%h %cs %s")
    if commit is None:
        print("Add-on %s: %s (not a git checkout, so not checked)" % (name, folder), flush=True)
        return 0
    if git_out(folder, "rev-parse", "--show-toplevel") == git_out(repo, "rev-parse", "--show-toplevel"):
        print("note: Add-on %s: the copy in this repo" % name, flush=True)
        return 0
    notes = []
    if git_out(folder, "fetch", "-q", "origin") is None:
        notes.append("GitHub not reached, so maybe not the latest")
    behind = git_out(folder, "rev-list", "--count", "HEAD..@{u}")
    if behind is None:
        notes.append("its branch isn't on GitHub")
    elif behind != "0":
        notes.append("%s commits behind GitHub" % behind)
    main = main_branch(folder)
    if not int(behind or 0) and main and git_out(folder, "merge-base", "--is-ancestor", "HEAD", main) is not None:
        behind = git_out(folder, "rev-list", "--count", "HEAD.." + main)
        if behind != "0":
            notes.append("already merged, and %s commits behind %s" % (behind, main))
    if git_out(folder, "status", "--porcelain"):
        notes.append("with uncommitted changes")
    print("note: Add-on %s: %s, %s%s" % (name, git_out(folder, "branch", "--show-current") or "no branch", commit,
                                   "".join("; " + n for n in notes)), flush=True)
    return int(behind or 0)


def check_addons(rebuild):
    loaded = [(name, rebuild.addon_module(name)) for name in CHECKED]
    old = [name for name, module in loaded if module and check_addon(name, Path(module.__file__).resolve().parent)]
    if old:
        raise SystemExit("Not built: %s behind GitHub. Pull it (on its main branch if its own was merged), then "
                         "build again." % ", ".join(old))


def count_files(rebuild, scene, words):
    """How many STLs the export writes for the scene, with the parts the words pick."""
    targets = rebuild.addon_module("combi_export.targets")
    everything = not words
    words, file_words = rebuild.split_words(words, scene.name, rebuild.ticked_parts(scene))
    total = 0
    for preset in scene.batch_stl_presets:
        total += len(rebuild.single_files(scene, preset, words, file_words))
        if not everything and not words:
            continue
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


def build_projects(rebuild, bpy, scene, part, wanted):
    """Builds these OrcaSlicer projects of the scene one at a time: the support marks of many cases don't
    fit in memory together. Returns the names of those that failed."""
    ticked = [p.name for p in scene.orca_reload.projects if p.use]
    failed = []
    for done, name in enumerate(wanted):
        progress(part, done, len(wanted), name)
        for project in scene.orca_reload.projects:
            project.use = project.name == name
        failed += rebuild.build_3mfs(bpy, scene)[1]
    for project in scene.orca_reload.projects:
        project.use = project.name in ticked
    progress(part, len(wanted), len(wanted))
    return failed


def project_files(rebuild, scenes, names=None):
    """The 3MFs the scenes' ticked OrcaSlicer projects (or those with these names) are built as."""
    props = rebuild.addon_module("orca_3mf.props")
    return [Path(props.builds_dir(s, p), os.path.basename(props.project_path(s, p)))
            for s in scenes for p in s.orca_reload.projects if (p.use if names is None else p.name in names)]


def export_scene(rebuild, bpy, scene, words, repo, state):
    """Exports a scene's STLs and removes those of its last export that no part writes any more."""
    part, total = scene.name + " STLs", count_files(rebuild, scene, words)
    started = time.time()
    with ExportProgress(rebuild, part, total):
        rebuild.export_stls(bpy, scene, words)
    progress(part, total, total)
    written = [stl.relative_to(repo).as_posix() for stl in (repo / "orca_slicer" / scene.name).rglob("*.stl")
               if stl.stat().st_mtime >= started]
    before = state["made"].get(scene.name, [])
    if not words:
        remove_stale(repo, before, written)
    state["made"][scene.name] = sorted({*written, *(before if words else ())})


def run_in_blender(bpy, steps, words):
    repo = Path(bpy.data.filepath).resolve().parent.parent
    sys.path.insert(0, str(HERE))
    import rebuild
    state = load_state(repo)
    scenes = [s for s in bpy.data.scenes if len(getattr(s, "batch_stl_presets", ()))]
    if not scenes:
        raise SystemExit("No scene with Combi Export presets in Grip.blend, or the add-on is not enabled in this Blender")
    check_addons(rebuild)
    names = [s.name for s in scenes]
    for step in ADDONS:  # a scene that is gone doesn't count as out of date
        state[step] = {name: was for name, was in state[step].items() if name in names}
    now = {step: {"files": built_from(state["files"], step), "addons": addon_hash(rebuild, step)} for step in ADDONS}
    if "stls" not in steps:
        old = [name for name in names if state["stls"].get(name) not in (now["stls"], FROM_BUILD)]
        if old:
            raise SystemExit("No 3MFs: the STLs of %s are out of date. Run the stls step first." % ", ".join(old))
    if "3mfs" in steps:
        paths = [os.path.normcase(p) for p in project_files(rebuild, scenes)]
        twice = sorted({os.path.basename(p) for p in paths if paths.count(p) > 1})
        if twice:
            raise SystemExit("Two ticked OrcaSlicer projects write the same 3MF: %s" % ", ".join(twice))
    rebuild.use_live_case(bpy)
    if "stls" in steps:
        make_stls(rebuild, bpy, scenes, words, repo, state, now["stls"], again=steps == ["stls"])
    if "3mfs" in steps:
        if words and "stls" not in steps:
            make_named_3mfs(rebuild, bpy, scenes, words, repo)
        else:
            make_3mfs(rebuild, bpy, scenes, words, repo, state, now["3mfs"])
    return 0


def make_named_3mfs(rebuild, bpy, scenes, names, repo):
    """Builds the 3MFs with one of the names in theirs, next to the others of the last build."""
    todo = []
    lost = rebuild.unused(names, [[path.stem] for path in project_files(rebuild, scenes)])
    if lost:
        raise SystemExit("No 3MF has this in its name: %s" % ", ".join(lost))
    for scene in scenes:
        wanted = [p.name for p in scene.orca_reload.projects if p.use
                  and rebuild.matches([path.stem for path in project_files(rebuild, [scene], [p.name])], names)]
        if wanted:
            progress(scene.name + " 3MFs", 0, len(wanted))
            todo.append((scene, wanted))
        else:
            skipped(scene.name + " 3MFs")
    clear([list_path(repo, "3mfs")])
    for scene, wanted in todo:
        clear(project_files(rebuild, [scene], wanted))
        failed = build_projects(rebuild, bpy, scene, scene.name + " 3MFs", wanted)
        if failed:
            raise SystemExit("Not built: %s (the reason is above)" % ", ".join(failed))
    write_list(repo, "3mfs")


def make_stls(rebuild, bpy, scenes, words, repo, state, now, again):
    """again: export over STLs that aren't the ones the last export made, instead of keeping them."""
    changed = changed_since(repo, "stls")
    if changed is None and (state["stls"] or state["made"]):
        print("note: The last STL export stopped half way: what it didn't finish is exported again.", flush=True)
    if changed and (again or not all((repo / rel).is_file() for rel in changed)):
        state["stls"] = {}
    rebuild.check_words(scenes, words)
    counts = {scene.name: count_files(rebuild, scene, words) for scene in scenes}
    todo = []
    for scene in scenes:
        if words and not counts[scene.name]:
            print("%s STLs: no part matches %s" % (scene.name, " ".join(words)), flush=True)
            skipped(scene.name + " STLs")
        elif state["stls"].get(scene.name) == now and not words:
            print("%s STLs: nothing changed since the last build" % scene.name, flush=True)
            skipped(scene.name + " STLs")
        else:
            progress(scene.name + " STLs", 0, counts[scene.name])
            todo.append(scene)
    folders = tuple("orca_slicer/%s/" % scene.name for scene in todo)
    over = [rel for rel in changed or () if rel.startswith(folders)]
    kept = [rel for rel in changed or () if rel not in over]
    for files, what in ((over, "exported again over them"), (kept, "used as they are")):
        if files and not words:
            print("note: %d STLs aren't the ones the last export made; %s: %s" % (len(files), what, names_of(files)), flush=True)
    if not todo and changed is not None:
        return
    clear([list_path(repo, "stls")])  # back once all are exported: without it, the next run knows this one stopped
    for scene in todo:
        state["stls"].pop(scene.name, None)
        state["3mfs"].pop(scene.name, None)  # made from the old STLs
        save_state(repo, state)
        export_scene(rebuild, bpy, scene, words, repo, state)
        if not words:
            state["stls"][scene.name] = now
        save_state(repo, state)
    write_list(repo, "stls")


def make_3mfs(rebuild, bpy, scenes, words, repo, state, now):
    changed, todo = changed_since(repo, "3mfs"), []
    stale, redo = stale_projects(repo), {(repo / rel).resolve() for rel in changed or ()}
    for scene in scenes:
        wanted = [p.name for p in scene.orca_reload.projects if p.use]
        # The projects whose STLs were replaced since, or whose 3MF was changed or is gone.
        again = [n for n in wanted if n in stale or any(not p.is_file() or p.resolve() in redo
                                                        for p in project_files(rebuild, [scene], [n]))]
        if state["3mfs"].get(scene.name) == now:  # an export of the scene, also of some parts, takes this out
            wanted = again
        if wanted:
            progress(scene.name + " 3MFs", 0, len(wanted))
            todo.append((scene, wanted, again if words else wanted))
        else:
            print("%s 3MFs: nothing changed since the last build" % scene.name, flush=True)
            skipped(scene.name + " 3MFs")
    if todo:
        clear([list_path(repo, "3mfs")])
    for scene, wanted, again in todo:
        state["3mfs"].pop(scene.name, None)
        save_state(repo, state)  # a build that stops half way is made again
        # rebuild.py builds a project whose 3MF is missing. Its own check doesn't see a new add-on version.
        # With words it decides about the others itself, from their settings in the Orca tab.
        clear(project_files(rebuild, [scene], again))
        failed = build_projects(rebuild, bpy, scene, scene.name + " 3MFs", wanted)
        if failed:
            raise SystemExit("Not built: %s (the reason is above)" % ", ".join(failed))
        if not words:
            state["3mfs"][scene.name] = now
        save_state(repo, state)
    made = sorted(p.resolve().relative_to(repo).as_posix() for p in project_files(rebuild, scenes))
    remove_stale(repo, state["made"].get("3mfs", []), made)
    state["made"]["3mfs"] = made
    save_state(repo, state)
    other = sorted({p.relative_to(repo).as_posix() for p in step_files(repo, "3mfs")} - set(made))
    if other:
        print("note: %d 3MFs in build/3mf_builds/ aren't from this build, and go into the zips too: %s" % (
            len(other), names_of(other)), flush=True)
    if todo or changed is None:
        write_list(repo, "3mfs")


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
        return __doc__
    steps, *words = sys.argv[sys.argv.index("--") + 1:]
    return run_in_blender(bpy, parse_steps(steps), words)


if __name__ == "__main__":
    sys.exit(main())
