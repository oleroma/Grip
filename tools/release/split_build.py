"""A build shared by many machines at once, in CI (.github/workflows/fallback.yml).

    python tools/release/split_build.py stls 3 20     machine 3 of 20: exports its share of the STLs
    python tools/release/split_build.py join stls     puts the shares of all machines together again
    python tools/release/split_build.py 3mfs 3 10     machine 3 of 10: builds its share of the 3MFs (after join stls)
    python tools/release/split_build.py join 3mfs     after it, everything is as pipeline.py leaves it after both steps
    python tools/release/split_build.py stls 3 20 cap_plate =L1    only the STLs these words pick (as in pipeline.py)
    python tools/release/split_build.py 3mfs 3 10 cap_plate =L1    after them: only the 3MFs whose STLs or settings changed
    python tools/release/split_build.py 3mfs 3 10 --named GripV_case_hollow     only the 3MFs with a word in their name

Every machine works out all shares by itself, the same way, from Grip.blend and build/times.json: the seconds each file
took in the last build ({"stls" and "3mfs": {file: seconds}}). The slowest go first, each to the machine with the least
to do so far. The STLs that one preset exports for one controller stay together, as they share calculations, unless
that is more than a machine's share: then each STL goes by itself. A file that is new gets a guess from its size.

A share is a folder, build/share/: its files where they belong in the repo, and build/shares/<step>-<n>.json, which
says what it made. Copied over the repo, the folders of all machines are what join needs. It stops when any file is
missing. It writes the new build/times.json too.

With words, or with only one of the two steps, the rest comes from an earlier build: ci_build.py start puts it in place
before the 3MFs are built, and before join.
"""
import json
import os
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pipeline  # noqa: E402
import rebuild  # noqa: E402

REPO = HERE.parent.parent
TIMES = "build/times.json"
SHARE = "build/share"     # what this machine made
SHARES = "build/shares"   # what every machine says about its share
BIG_GROUP = 1.5     # a group of files that takes this many times a machine's even share is taken apart
NAMED = "--named"   # before words that pick 3MFs by their own name
LFS_POINTER = b"version https://git-lfs"


# ---------------------------------------------------------------------------
# Who makes what

def file_size(path):
    """The size of a file, also of one git LFS hasn't downloaded; None when there is none."""
    if not path.is_file():
        return None
    with open(path, "rb") as f:
        start = f.read(200)
    return int(start.split(b"size ")[1].split()[0]) if start.startswith(LFS_POINTER) else path.stat().st_size


def expected(sizes, times):
    """{file: the seconds it will take}. sizes: {file: its size or None}; times: {file: seconds in the last build}."""
    known = [f for f in sizes if f in times and sizes[f]]
    rate = sum(times[f] for f in known) / sum(sizes[f] for f in known) if known else 1
    out = {f: times[f] if f in times else size * rate if size else None for f, size in sizes.items()}
    found = [seconds for seconds in out.values() if seconds is not None]
    average = sum(found) / len(found) if found else 1
    return {f: average if seconds is None else seconds for f, seconds in out.items()}


def split(groups, seconds, machines):
    """[[file]] for each machine. groups: the files that are best made together; seconds: from expected."""
    def total(files):
        return sum(seconds[f] for f in files)

    big = BIG_GROUP * sum(map(total, groups)) / machines
    units = [unit for group in groups for unit in ([group] if total(group) <= big else [[f] for f in group])]
    shares, loads = [[] for _ in range(machines)], [0.0] * machines
    for unit in sorted(units, key=lambda unit: (-total(unit), unit)):
        least = loads.index(min(loads))
        shares[least] += unit
        loads[least] += total(unit)
    return shares


def load_times(repo):
    try:
        return json.loads((repo / TIMES).read_text(encoding="utf-8"))
    except OSError:
        return {}


def pick(repo, step, groups, sizes, number, machines):
    """The files of machine <number>, from 1."""
    seconds = expected(sizes, load_times(repo).get(step, {}))
    mine = split(groups, seconds, machines)[number - 1]
    print("note: %d of %d %s, about %d s" % (len(mine), len(sizes), pipeline.NAMES[step], sum(seconds[f] for f in mine)),
          flush=True)
    return mine


# ---------------------------------------------------------------------------
# Inside Blender

def relative(repo, path):
    return Path(path).resolve().relative_to(repo).as_posix()


def export_share(bpy, scenes, repo, number, machines, words):
    """Exports this machine's STLs. Returns ({scene: [every STL, or those the words pick]}, the STLs all machines make,
    {STL it made: seconds})."""
    places, groups, every = {}, {}, {}
    rebuild.check_words(scenes, words)
    for scene in scenes:
        split_words = rebuild.split_words(words, scene.name, rebuild.ticked_parts(scene))
        for index, preset in enumerate(scene.batch_stl_presets):
            for path, place, part, names in rebuild.tree_files(scene, preset):
                if words and not rebuild.picks(path, part, names, *split_words):
                    continue
                rel = relative(repo, path)
                if rel in places:
                    raise SystemExit("Two presets write %s" % rel)
                places[rel] = (scene, index, place)
                groups.setdefault((scene.name, index, rel.split("/")[1]), []).append(rel)
                every.setdefault(scene.name, []).append(rel)
    mine = pick(repo, "stls", list(groups.values()), {rel: file_size(repo / rel) for rel in places}, number, machines)
    took = {}
    for scene in scenes:
        for index in range(len(scene.batch_stl_presets)):
            files = [rel for rel in mine if places[rel][:2] == (scene, index)]
            if not files:
                continue
            before, started = rebuild.file_times([str(repo / rel) for rel in files]), time.time_ns()
            branch = json.dumps([places[rel][2] for rel in files])
            rebuild.export_preset(bpy, scene, index, branch=branch, branch_kind="FILES")
            missed = rebuild.not_written(before)
            if missed:
                raise SystemExit("Not exported (SKIPPED or FAILED above says why): %s" % pipeline.names_of(missed))
            for written, rel in sorted(((repo / rel).stat().st_mtime_ns, rel) for rel in files):
                took[rel] = max(0, written - started) / 1e9
                started = written
    return every, list(places), took


def build_share(bpy, scenes, repo, number, machines, words):
    """Builds this machine's 3MFs. Returns ({scene: [every 3MF]}, the 3MFs all machines make: with words only those whose
    STLs or settings changed, or after NAMED those the words pick, {3MF it made: seconds})."""
    named = words[1:] if words[:1] == [NAMED] else None
    props = rebuild.addon_module("orca_3mf.props")
    projects, sizes, every = {}, {}, {}
    for scene in scenes:
        for project in (p for p in scene.orca_reload.projects if p.use):
            rel = relative(repo, pipeline.project_files(rebuild, [scene], [project.name])[0])
            if rel in projects:
                raise SystemExit("Two ticked OrcaSlicer projects write %s" % rel)
            every.setdefault(scene.name, []).append(rel)
            if words and not (rebuild.project_changed(bpy, props, scene, project) if named is None
                              else rebuild.matches(rebuild.own_names(scene.name, Path(rel).stem), named)):
                continue
            projects[rel] = (scene, project.name)
            sizes[rel] = sum(file_size(Path(stl)) or 0 for stl in rebuild.project_stls(props, scene, project))
    lost = rebuild.unused(named or [], [rebuild.own_names(scene, Path(rel).stem) for scene, rels in every.items() for rel in rels])
    if lost:
        raise SystemExit("No 3MF has this in its name: %s" % ", ".join(lost))
    mine = pick(repo, "3mfs", [[rel] for rel in projects], sizes, number, machines)
    pipeline.clear(repo / rel for rel in mine)
    took = {}
    for rel in mine:
        (scene, name), started = projects[rel], time.time()
        if pipeline.build_projects(rebuild, bpy, scene, scene.name + " 3MFs", [name]):
            raise SystemExit("Not built: %s (the reason is above)" % name)
        took[rel] = time.time() - started
    return every, list(projects), took


def run_in_blender(bpy, step, number, machines, words):
    repo = Path(bpy.data.filepath).resolve().parent.parent
    scenes = [s for s in bpy.data.scenes if len(getattr(s, "batch_stl_presets", ()))]
    if not scenes:
        raise SystemExit("No scene with Combi Export presets in Grip.blend, or the add-on is not enabled in this Blender")
    pipeline.check_addons(rebuild)
    rebuild.use_live_case(bpy)
    every, todo, took = {"stls": export_share, "3mfs": build_share}[step](bpy, scenes, repo, number, machines, words)
    records = {}
    if step == "3mfs":
        # Without the entries of 3MFs that come from an earlier build, or from another machine
        made = {Path(rel).name for rel in took}
        records = {path.relative_to(repo).as_posix(): {name: entry for name, entry in rebuild.load_record(str(path)).items()
                                                       if name in made}
                   for path in (repo / "build" / "3mf_builds").rglob(rebuild.RECORD)}
    save_share(repo, step, number, {"machines": machines, "every": every, "todo": sorted(todo), "words": words,
                                    "seconds": took, "records": records,
                                    "addons": pipeline.addon_hash(rebuild, step)})


# ---------------------------------------------------------------------------
# The shares

def save_share(repo, step, number, about):
    """Moves the files this machine made to build/share/, with what join has to know about them."""
    shutil.rmtree(repo / SHARE, ignore_errors=True)
    for rel in about["seconds"]:
        target = repo / SHARE / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(repo / rel, target)
    path = repo / SHARE / SHARES / ("%s-%d.json" % (step, number))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(about), encoding="utf-8")


def join(repo, step):
    """Checks that the shares are the whole step, and writes what pipeline.py writes after it."""
    shares = [json.loads(path.read_text(encoding="utf-8")) for path in sorted((repo / SHARES).glob(step + "-*.json"))]
    if not shares or len(shares) != shares[0]["machines"]:
        raise SystemExit("Only %d machines finished their %s" % (len(shares), pipeline.NAMES[step]))
    every, todo, words, addons = same = [shares[0][key] for key in ("every", "todo", "words", "addons")]
    if any([share[key] for key in ("every", "todo", "words", "addons")] != same for share in shares):
        raise SystemExit("The machines didn't build the same thing")
    files = sorted(rel for rels in every.values() for rel in rels)
    made = sorted(rel for share in shares for rel in share["seconds"])
    if made != todo:
        raise SystemExit("%s made by no machine, or by two: %s" % (
            pipeline.NAMES[step], pipeline.names_of(sorted(set(made) ^ set(todo)) or made)))
    absent = [rel for rel in files if not (repo / rel).is_file() or is_pointer(repo / rel)]
    if absent:
        raise SystemExit("%d %s are missing: %s" % (len(absent), pipeline.NAMES[step], pipeline.names_of(absent)))

    state = pipeline.load_state(repo)
    state["files"] = pipeline.sources(repo)
    if not words:
        now = {"files": pipeline.built_from(state["files"], step), "addons": addons}
        state[step] = {scene: now for scene in every}
    if step == "3mfs":
        state["made"]["3mfs"] = files
    else:   # with words, next to those of the earlier build
        state["made"].update({scene: sorted({*rels, *(state["made"].get(scene, ()) if words else ())})
                              for scene, rels in every.items()})
    pipeline.save_state(repo, state)
    records = {}
    for share in shares:
        for rel, record in share["records"].items():
            records.setdefault(rel, rebuild.load_record(str(repo / rel)) if words else {}).update(record)
    for rel, record in records.items():
        rebuild.save_record(str(repo / rel), record)
    pipeline.write_list(repo, step)
    times = load_times(repo)
    new = {rel: round(seconds, 2) for share in shares for rel, seconds in share["seconds"].items()}
    times[step] = {**times.get(step, {}), **new} if words else new
    (repo / TIMES).write_text(json.dumps(times, indent=1, sort_keys=True), encoding="utf-8")


def is_pointer(path):
    with open(path, "rb") as f:
        return f.read(len(LFS_POINTER)) == LFS_POINTER


def main():
    try:
        import bpy
    except ImportError:
        args = sys.argv[1:]
        if args[:1] == ["join"] and args[1:] in (["stls"], ["3mfs"]):
            return join(REPO, args[1])
        if len(args) >= 3 and args[0] in ("stls", "3mfs") and 1 <= int(args[1]) <= int(args[2]):
            return pipeline.run_blender(rebuild, HERE / "split_build.py", *args)
        return __doc__
    step, number, machines, *words = sys.argv[sys.argv.index("--") + 1:]
    return run_in_blender(bpy, step, int(number), int(machines), words)


if __name__ == "__main__":
    sys.exit(main())
