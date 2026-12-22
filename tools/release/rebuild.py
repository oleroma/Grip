"""Rebuild a controller's release after a change in Grip.blend, in one go:

1. export the STLs (Combi Export presets of the scene), all of them or only the
   parts whose name has one of the given words;
2. rebuild the ticked Orca projects (orca_3mf tab) whose STLs changed since
   their last rebuild, or whose 3MF is missing from build/3mf_builds/;
3. rebuild the release zips (build_release.py SCENE current). It never
   publishes: run build_release.py --publish --replace SCENE yourself;
4. with --bake, rebake the render case bakes of the variants whose case_top/case_bottom
   STLs changed (tools/render/grip_render.py -bake <variants>, which saves
   Grip.blend). Only variants that already have a bake are rebaked.

When Grip.blend is saved with "case bake" ticked (global parameters), it is
unticked for the export (not in the file), so the live case is exported.

Usage:
    python tools/release/rebuild.py GripV                  export every part
    python tools/release/rebuild.py GripV case             only parts with "case" in the name
    python tools/release/rebuild.py GripV case button      "case" or "button"
    python tools/release/rebuild.py GripV =L4 case_top     exactly "L4" (not "L4R4 ..."), and case_top
    python tools/release/rebuild.py GripV case --bake      and rebake the changed case bakes
    python tools/release/rebuild.py GripV --no-export      only 3MFs and zips (STLs already exported)
    python tools/release/rebuild.py GripV case --list      only list the parts the words pick, and stop

Options:
    --version V    version for the zips (default: current, the last published one)
    --no-zip       no release zips
    --bake         also rebake the render case bakes of variants whose case STLs changed
    --list         list the parts the words pick (per preset) and stop; nothing is exported
    --blend PATH   the .blend to read (default: blender/Grip.blend)

Run with plain Python: it starts Blender headless (BLENDER, else blender on PATH,
else the newest one in C:\\Program Files\\Blender Foundation) with this script.
Blender loads your enabled add-ons, so Combi Export and Orca 3MF must be on.
Grip.blend is read as saved and never saved, so save it before running.

Matching is by the part's object name (or its File Name in Combi Export),
any part of the name, case ignored. Files are compared by content, so a part
exported again with the same geometry changes nothing downstream.

Each project's 3MF is written as build/3mf_builds/<scene>/<project>.3mf,
replacing the last one (no numbered _001 copies). What each project was built
from is kept in build/3mf_builds/<scene>/stl_hashes.json.
"""
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
BLEND = os.path.join(REPO, "blender", "Grip.blend")
RECORD = "stl_hashes.json"   # in the scene's builds folder: {project: {stl path: sha1}}
BAKES = os.path.join(REPO, "build", "render", "bakes", "case")
BAKE_RECORD = os.path.join(BAKES, "bakes.json")        # grip_render.py's: {variant: {...}} of the baked variants
BAKE_HASHES = os.path.join(BAKES, RECORD)             # ours: {variant: {stl path: sha1}} at its last bake
RENDER = os.path.join(REPO, "tools", "render", "grip_render.py")
CASE_PARTS = ("case_top", "case_bottom")               # the baked objects, and their STL names' start
CASE_BAKE = "case bake"                                # the tick in the global parameters


# ---------------------------------------------------------------------------
# Plain helpers (no Blender), tested in test_rebuild.py

def parse_args(argv):
    """{scene, words, export, zip, bake, list, version, blend} from the command line."""
    import argparse
    p = argparse.ArgumentParser(description="Export STLs, rebuild changed 3MFs and the release zips.")
    p.add_argument("scene", help="the scene, for example GripV")
    p.add_argument("words", nargs="*", help="only parts whose name has one of these words (default: all)")
    p.add_argument("--no-export", dest="export", action="store_false", help="skip the STL export")
    p.add_argument("--no-zip", dest="zip", action="store_false", help="no release zips")
    p.add_argument("--bake", action="store_true", help="also rebake the render case bakes whose case STLs changed")
    p.add_argument("--list", action="store_true", help="only list the parts the words pick")
    p.add_argument("--version", default="current", help="version of the zips (default: %(default)s)")
    p.add_argument("--blend", default=BLEND, help="the .blend file (default: blender/Grip.blend)")
    return p.parse_args(argv)


def matches(names, words):
    """True when no words are given, or any word is in any of the names (case ignored).
    A word starting with = must be the whole name: =stick picks stick, not dpad stick cap."""
    if not words:
        return True
    low = [n.lower() for n in names if n]
    for w in words:
        w = w.lower()
        if w.startswith("="):
            if w[1:] in low:
                return True
        elif any(w in n for n in low):
            return True
    return False


def file_hash(path):
    """sha1 of a file's content, or None when it is missing."""
    if not os.path.isfile(path):
        return None
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def key(path):
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def needs_build(stls, recorded, out_exists):
    """(True, why) when a project must be rebuilt: its 3MF is missing, it was never
    rebuilt by this script, or one of its STLs differs from the last rebuild.
    stls: {stl path: sha1 or None}; recorded: the record's entry, or None."""
    if not out_exists:
        return True, "no 3MF yet"
    if recorded is None:
        return True, "first rebuild"
    changed = sorted(os.path.basename(p) for p, h in stls.items() if recorded.get(key(p)) != h)
    gone = sorted(os.path.basename(p) for p in recorded if p not in {key(s) for s in stls})
    if changed or gone:
        return True, "changed: " + ", ".join(changed + gone)
    return False, "unchanged"


def stale_bakes(before, after, record):
    """The variants to rebake: their case STLs (after the export) differ from those of their last
    bake (record), or, with no record yet, from those before this run's export."""
    return sorted(v for v, now in after.items() if (record[v] if v in record else before.get(v)) != now)


def load_record(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_record(path, record):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=1, sort_keys=True)


def find_blender():
    """Blender to run this script in: BLENDER if set, else blender on PATH, else the newest install."""
    if os.environ.get("BLENDER"):
        return os.environ["BLENDER"]
    if shutil.which("blender"):
        return shutil.which("blender")
    found = glob.glob(r"C:\Program Files\Blender Foundation\Blender *\blender.exe")
    found.sort(key=lambda p: [int(n) for n in os.path.basename(os.path.dirname(p)).split()[-1].split(".")
                              if n.isdigit()])
    return found[-1] if found else None


# ---------------------------------------------------------------------------
# Inside Blender

def addon_module(suffix):
    """A loaded add-on module by the end of its name (orca_3mf.props), wherever it was installed from."""
    for name, mod in list(sys.modules.items()):
        if name == suffix or name.endswith("." + suffix):
            return mod
    return None


def export_stls(bpy, scene, words, list_only=False):
    """Exports every Combi Export preset of the scene that has a matching ticked part, with only the
    matching parts ticked (in memory: the .blend is not saved). Prints the parts picked per preset,
    and with list_only stops there. Returns the number of parts picked."""
    presets = scene.batch_stl_presets
    total = 0
    unticked = []   # ticked again at the end: the 3MF build asks the ticked parts which object an STL comes from
    for index, preset in enumerate(presets):
        names, skipped = [], []
        for coll in preset.collections:
            if not coll.export:
                continue
            keep = 0
            for obj in coll.objects:
                if not obj.export:
                    continue
                label = obj.name if obj.export_name in ("", obj.name) else "%s (file %s)" % (obj.name, obj.export_name)
                if matches([obj.name, obj.export_name], words):
                    keep += 1
                    names.append(label)
                else:
                    skipped.append(label)
                    obj.export = False
                    unticked.append(obj)
            if not keep:
                coll.export = False
                unticked.append(coll)
        picked = len(names)
        total += picked
        print("\n=== %s: %d of %d parts" % (preset.name, picked, picked + len(skipped)), flush=True)
        for n in names:
            print("  + " + n)
        if not picked or list_only:
            continue
        with bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0]):
            result = bpy.ops.export_scene.batch_stl_multi(preset_index=index)
        if 'FINISHED' not in result:
            raise SystemExit("Export of %s did not finish: %s" % (preset.name, result))
    for item in unticked:
        item.export = True
    if words and not total:
        raise SystemExit("No ticked part in the Combi Export presets of %s matches: %s"
                         % (scene.name, " ".join(words)))
    return total


def project_stls(props, scene, project):
    """Every STL a project's ticked plates and parts read (parts and their modifiers)."""
    out = []
    for plate in project.plates:
        if not plate.use:
            continue
        for part in plate.parts:
            if not part.use:
                continue
            if part.path:
                out.append(props.part_path(scene, project, plate, part))
            for modifier in part.modifiers:
                if modifier.path:
                    out.append(props.part_path(scene, project, plate, modifier))
    return out


def build_3mfs(bpy, scene):
    """Rebuilds the ticked Orca projects whose STLs changed. Returns the names built."""
    props = addon_module("orca_3mf.props")
    if props is None or not hasattr(scene, "orca_reload"):
        raise SystemExit("The Orca 3MF add-on is not enabled in this Blender")
    settings = scene.orca_reload
    builds = props.builds_root(scene)
    record_path = os.path.join(builds, RECORD)
    record = load_record(record_path)

    def out_path(scene_, project):  # always <builds dir>/<project>.3mf, replacing the last build
        name = os.path.basename(props.project_path(scene_, project))
        return os.path.join(props.builds_dir(scene_, project), name)

    todo, hashes = [], {}
    print("\n=== 3MFs of %s" % scene.name, flush=True)
    for project in settings.projects:
        if not project.use:
            continue
        stls = {p: file_hash(p) for p in project_stls(props, scene, project)}
        missing = [os.path.basename(p) for p, h in stls.items() if h is None]
        if missing:
            print("  %-48s SKIPPED, missing STL: %s" % (project.name, ", ".join(missing)))
            continue
        go, why = needs_build(stls, record.get(project.name), os.path.isfile(out_path(scene, project)))
        print("  %-48s %s" % (project.name, why if go else "unchanged"))
        if go:
            todo.append(project)
            hashes[project.name] = {key(p): h for p, h in stls.items()}
        stem = os.path.splitext(os.path.basename(props.project_path(scene, project)))[0]
        old = glob.glob(os.path.join(props.builds_dir(scene, project), glob.escape(stem) + "_[0-9][0-9][0-9].3mf"))
        if old:
            print("  %-48s warning: numbered builds next to it go into the zips too: %s"
                  % ("", ", ".join(sorted(os.path.basename(o) for o in old))))
    if not todo:
        return []

    ticks = {p.name: p.use for p in settings.projects}
    for p in settings.projects:
        p.use = p in todo
    original = props.build_path
    props.build_path = out_path
    try:
        for project in todo:
            os.makedirs(props.builds_dir(scene, project), exist_ok=True)
        with bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0]):
            result = bpy.ops.orca_reload.build(index=-1)
    finally:
        props.build_path = original
        for p in settings.projects:
            p.use = ticks.get(p.name, p.use)
    if 'FINISHED' not in result:
        raise SystemExit("The 3MF build did not finish: %s" % result)
    built = []
    for project in todo:
        if os.path.isfile(out_path(scene, project)):
            record[project.name] = hashes[project.name]
            built.append(project.name)
        else:
            print("  %s: no 3MF written, see the build report" % project.name)
    save_record(record_path, record)
    report = bpy.data.texts.get("Orca build report")
    if report:
        print(report.as_string())
    return built


CONTROLLERS = {"GripX": ["GripX", "GripD"]}   # a scene that exports more than one controller


def controllers(scene_name):
    return CONTROLLERS.get(scene_name, [scene_name])


def release(scene_name, version):
    """build_release.py CONTROLLER ... VERSION (zips only, never published here)."""
    sys.path.insert(0, HERE)
    import build_release
    names = controllers(scene_name)
    print("\n=== Release zips of %s" % ", ".join(names), flush=True)
    return build_release.main(names + [version])


def case_stls(scene_name):
    """{variant: {case STL path: sha1}} for the variants of the scene that have a render case bake.
    A variant's case STLs are the case_top/case_bottom files its release zip would take."""
    import itertools
    sys.path.insert(0, HERE)
    import build_release
    out = {}
    for name in controllers(scene_name):
        out.update(_case_stls(build_release, name))
    return out


def _case_stls(build_release, scene_name):
    import itertools
    baked = [v for v in load_record(BAKE_RECORD) if v.startswith(scene_name + "-")]
    if not baked:
        return {}
    scene = next((s for s in build_release.load_scenes(REPO) if s.folder == scene_name), None)
    if scene is None:
        return {}
    out = {}
    for combo in itertools.product(*[[(g, w) for w in words] for g, words in scene.groups]):
        release = build_release.Release(scene, list(combo))  # also the skipped ones (hollow)
        if release.id in baked:
            paths = [scene.path(REPO, rel) for rel in release.files
                     if rel.rsplit("/", 1)[-1].lower().startswith(CASE_PARTS)]
            out[release.id] = {key(p): file_hash(p) for p in paths}
    return out


def rebake(bpy, variants):
    """grip_render.py -bake <variants> in its own Blender (it opens and saves Grip.blend)."""
    print("\n=== Rebake case: %s" % ", ".join(variants), flush=True)
    return subprocess.call([bpy.app.binary_path, "-b", "--python-exit-code", "1", "--python", RENDER, "--",
                            "-bake"] + variants)


def use_live_case(bpy):
    """Unticks "case bake" (in memory, the file is not saved), so the export reads the live case,
    not old bakes. The export worker's copy of the file is saved from this state, so it gets it too."""
    group = bpy.data.node_groups.get("global")
    node = group.nodes.get("global parameters") if group else None
    if node and CASE_BAKE in node.inputs and node.inputs[CASE_BAKE].default_value:
        node.inputs[CASE_BAKE].default_value = False
        print('"case bake" was ticked in Grip.blend: unticked for this export (the file is not changed)')


def run_in_blender(bpy, argv):
    args = parse_args(argv)
    if os.path.normcase(os.path.abspath(bpy.data.filepath or "")) != os.path.normcase(os.path.abspath(args.blend)):
        bpy.ops.wm.open_mainfile(filepath=args.blend)
    scene = bpy.data.scenes.get(args.scene)
    if scene is None:
        raise SystemExit("No scene %s in %s; there are: %s"
                         % (args.scene, args.blend, ", ".join(s.name for s in bpy.data.scenes)))
    if args.list:
        export_stls(bpy, scene, args.words, list_only=True)
        return 0
    use_live_case(bpy)
    case_before = case_stls(args.scene)
    if args.export:
        if not hasattr(scene, "batch_stl_presets"):
            raise SystemExit("The Combi Export add-on is not enabled in this Blender")
        export_stls(bpy, scene, args.words)
    built = build_3mfs(bpy, scene)
    print("\n3MFs rebuilt: %s" % (", ".join(built) if built else "none"), flush=True)
    code = release(args.scene, args.version) if args.zip else 0
    record = load_record(BAKE_HASHES)
    if code or not args.bake:  # keep what the bakes were made from, so a later run still rebakes
        for v, hashes in case_before.items():
            record.setdefault(v, hashes)
        save_record(BAKE_HASHES, record)
        return code
    case_after = case_stls(args.scene)
    stale = stale_bakes(case_before, case_after, record)
    if stale:
        code = rebake(bpy, stale)
        if code:
            print("Rebake failed; the bakes of %s are out of date" % ", ".join(stale))
            for v in stale:
                record[v] = {}  # matches nothing: the next run rebakes it
            save_record(BAKE_HASHES, record)
            return code
    print("\nCase bakes rebaked: %s" % (", ".join(stale) if stale else "none"), flush=True)
    for v, hashes in case_after.items():
        if v in stale or v not in record:
            record[v] = hashes
    save_record(BAKE_HASHES, record)
    return 0


def main():
    try:
        import bpy
    except ImportError:   # plain Python: start Blender headless with this script
        argv = sys.argv[1:]
        if any(a in ("-h", "--help") for a in argv):
            print(__doc__)
            return 0
        args = parse_args(argv)  # fail early on a bad command line
        blender = find_blender()
        if not blender:
            return "Blender not found: put it on PATH or set BLENDER to blender.exe"
        return subprocess.call([blender, "-b", os.path.abspath(args.blend), "--python-exit-code", "1",
                                "--python", os.path.abspath(__file__), "--"] + argv)
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    return run_in_blender(bpy, argv)


if __name__ == "__main__":
    sys.exit(main())
