"""Rebuild a controller's release after a change in Grip.blend, in one go:

1. export the STLs (Combi Export presets of the scene), all of them or only the
   parts whose name has one of the given words;
2. rebuild the ticked Orca projects (orca_3mf tab) whose STLs or settings in the
   tab changed since their last rebuild, or whose 3MF is missing from
   build/3mf_builds/;
3. rebuild the release zips (build_release.py SCENE current). It never
   publishes: run build_release.py --publish --replace SCENE yourself;
4. with --bake, rebake the render case bakes of the variants whose case_top/case_bottom
   STLs changed (tools/render/grip_render.py -bake <variants>, which saves
   Grip.blend). Only variants that already have a bake are rebaked.

It stops, before the zips, when a part wasn't exported or a 3MF wasn't built, and
names them: an older file of the same name would otherwise go into the zips.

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
any part of the name, case ignored. A word that is in no part's name picks
single STLs by their file or folder name instead: capacitive_plate only that file, not
capacitive_knob, and cap_plate every case top with a cap plate.
GripV/case is the word case, only for GripV. A path below orca_slicer/ picks exactly that STL
(GripV/parts/capacitive/capacitive_plate.stl), or with a / at its end every STL in that folder.
Files are compared by content, so a part exported again with the same geometry changes nothing downstream.

Each project's 3MF is written as build/3mf_builds/<scene>/<project>.3mf,
replacing the last one (no numbered _001 copies). What each project was built
from is kept in build/3mf_builds/<scene>/stl_hashes.json.
"""
import functools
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
STLS = "orca_slicer"
RECORD = "stl_hashes.json"   # in the scene's builds folder: {project: {"stls": {stl path: sha1}, "settings": sha1}}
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


def recorded_stls(entry):
    """{stl path: sha1} of a project in the record. Older records hold just that."""
    return entry.get("stls", {}) if "settings" in entry else entry


def needs_build(stls, settings, recorded, out_exists):
    """(True, why) when a project must be rebuilt: its 3MF is missing, it was never
    rebuilt by this script, or one of its STLs or its settings differ from the last rebuild.
    stls: {stl path: sha1 or None}; settings: settings_hash; recorded: the record's entry, or None."""
    if not out_exists:
        return True, "no 3MF yet"
    if recorded is None:
        return True, "first rebuild"
    was = recorded_stls(recorded)
    changed = sorted(os.path.basename(p) for p, h in stls.items() if was.get(key(p)) != h)
    gone = sorted(os.path.basename(p) for p in was if p not in {key(s) for s in stls})
    if changed or gone:
        return True, "changed: " + ", ".join(changed + gone)
    if recorded.get("settings") != settings:
        return True, "changed: settings in the Orca tab"
    return False, "unchanged"


def file_times(paths):
    """{path: when it was last written}, None for a missing file."""
    return {p: os.stat(p).st_mtime_ns if os.path.isfile(p) else None for p in paths}


def not_written(before):
    """The files of before (file_times) that nothing wrote since."""
    now = file_times(before)
    return sorted(p for p, was in before.items() if now[p] is None or now[p] == was)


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


def preset_files(scene, preset):
    """Every STL the preset writes with its parts ticked as they are now."""
    targets = addon_module("combi_export.targets")
    naming = addon_module("combi_export.naming")
    common = addon_module("combi_export.common")
    root, base = common.root_dir(scene), common.blend_dir()
    return {os.path.join(naming.export_dir(root, folders, base), name)
            for folders, name in targets.iter_export_files(scene, preset)}


def unused(words, names):
    """The words that match none of the names. names: [the names of one thing]."""
    return [w for w in words if not any(matches(its, [w]) for its in names)]


def is_path(word):
    """Whether a word is an STL's path below orca_slicer/ (GripV/parts/a.stl) or a folder's (GripV/parts/)."""
    return "/" in word and word.lower().endswith((".stl", "/"))


def split_words(words, scene_name, parts):
    """What the words pick in a scene: (the words that are in a part's name, the words for file and folder names and the
    paths). parts: the names of each ticked part. GripV/L1 is the word L1, only in the scene GripV."""
    own = []
    for word in words:
        controller, slash, rest = word.partition("/")
        if not slash or is_path(word):
            own.append(word)
        elif controller.lower() == scene_name.lower():
            own.append(rest)
    names = [w for w in own if "/" not in w and any(matches(part, [w]) for part in parts)]
    return names, [w for w in own if w not in names]


@functools.lru_cache(None)
def below_stls(path, repo):
    """An STL's path below orca_slicer/, in small letters."""
    return os.path.relpath(path, os.path.join(repo, STLS)).replace(os.sep, "/").lower()


def picks_file(path, names, file_words):
    """Whether one of split_words' second words picks an STL. names: its own name and its folders."""
    rel = below_stls(path, REPO)
    for word in file_words:
        if is_path(word):
            wanted = word.lower().removeprefix(STLS + "/")
            if rel.startswith(wanted) if wanted.endswith("/") else rel == wanted:
                return True
        elif matches(names, [word]):
            return True
    return False


def picks(path, part, names, words, file_words):
    """Whether the words pick an STL, by its part or by itself (split_words)."""
    return bool(words and matches(part, words)) or picks_file(path, names, file_words)


def check_words(scenes, words):
    """Stops when a word picks no STL of the scenes: a typing error, or a part that is gone or not ticked."""
    if not words:
        return
    files = [(scene, ticked_parts(scene), [entry for preset in scene.batch_stl_presets for entry in tree_files(scene, preset)])
             for scene in scenes]
    lost = []
    for word in dict.fromkeys(words):
        for scene, parts, entries in files:
            split = split_words([word], scene.name, parts)
            if any(split) and any(picks(path, part, names, *split) for path, _place, part, names in entries):
                break
        else:
            lost.append(word)
    if lost:
        raise SystemExit("No ticked part or STL in the Combi Export presets matches: %s" % ", ".join(lost[:20] + ["..."] * (len(lost) > 20)))


def ticked_parts(scene):
    """[(object name, File Name)] of every ticked part in the scene's presets."""
    return [(obj.name, obj.export_name) for preset in scene.batch_stl_presets for coll in preset.collections if coll.export
            for obj in coll.objects if obj.export]


def tree_files(scene, preset):
    """[(file, its place in Combi Export's tree, the names of its part, its own name and folders)] of every STL the
    preset writes with its parts ticked as they are now."""
    targets, common = addon_module("combi_export.targets"), addon_module("combi_export.common")
    naming, engine = addon_module("combi_export.naming"), addon_module("combi_export.engine")
    root, base = common.root_dir(scene), common.blend_dir()
    out = []
    for ovrs, items in targets.group_by_signature(targets.iter_export_objects(scene, preset)).values():
        for _combo, tags, paths in engine.generate_named_combinations(ovrs):
            for coll, obj, bl_obj in items:
                folders, name = targets.export_file_parts(preset, coll, obj, bl_obj, tags, paths)
                out.append((os.path.join(naming.export_dir(root, folders, base), name),
                            targets.tree_path(root, base, folders, name),
                            [obj.name, obj.export_name], [os.path.splitext(name)[0], *folders]))
    return out


def single_files(scene, preset, words, file_words):
    """{file: its place in Combi Export's tree} of the STLs that file_words pick, without those of the parts words pick."""
    if not file_words:
        return {}
    return {path: place for path, place, part, names in tree_files(scene, preset)
            if not (words and matches(part, words)) and picks_file(path, names, file_words)}


def export_preset(bpy, scene, index, **branch):
    preset = scene.batch_stl_presets[index]
    with bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0]):
        result = bpy.ops.export_scene.batch_stl_multi(preset_index=index, **branch)
    if 'FINISHED' not in result:
        raise SystemExit("Export of %s did not finish: %s" % (preset.name, result))


def export_stls(bpy, scene, words, list_only=False):
    """Exports every Combi Export preset of the scene that has a matching ticked part, with only the
    matching parts ticked (in memory: the .blend is not saved). Prints the parts picked per preset,
    and with list_only stops there. Returns the number of parts picked. Stops when an STL wasn't
    written: Combi Export only logs a part that is empty or whose file is locked, and leaves its old STL."""
    presets = scene.batch_stl_presets
    everything = not words
    words, file_words = split_words(words, scene.name, ticked_parts(scene))
    total = 0
    failed = []
    unticked = []   # ticked again at the end: the 3MF build asks the ticked parts which object an STL comes from
    for index, preset in enumerate(presets):
        names, skipped = [], []
        files = single_files(scene, preset, words, file_words)
        before = file_times(files)
        for tree_path in () if list_only else files.values():
            export_preset(bpy, scene, index, branch=json.dumps(tree_path), branch_kind='FILE')
        failed += ["%s: %s" % (preset.name, os.path.relpath(p, REPO)) for p in not_written(before)]
        for coll in preset.collections:
            if not coll.export:
                continue
            if coll.collection_name and coll.collection_name not in bpy.data.collections:
                failed.append('%s: the collection "%s" is gone' % (preset.name, coll.collection_name))
            keep = 0
            for obj in coll.objects:
                if not obj.export:
                    continue
                label = obj.name if obj.export_name in ("", obj.name) else "%s (file %s)" % (obj.name, obj.export_name)
                if everything or words and matches([obj.name, obj.export_name], words):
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
        total += picked + len(files)
        print("\n=== %s: %d of %d parts" % (preset.name, picked, picked + len(skipped)), flush=True)
        for n in names + sorted("only " + os.path.basename(p) for p in files):
            print("  + " + n)
        if not picked or list_only:
            continue
        before = file_times(preset_files(scene, preset))
        export_preset(bpy, scene, index)
        failed += ["%s: %s" % (preset.name, os.path.relpath(p, REPO)) for p in not_written(before)]
    for item in unticked:
        item.export = True
    if failed and not list_only:
        raise SystemExit("Not exported (SKIPPED or FAILED above says why):\n  " + "\n  ".join(failed))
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


IN_THE_TAB_ONLY = ("mark", "mark_note")  # and the *_index of its lists: nothing of them is in the 3MF


def tab_values(data):
    """A project's values (props.json_dict) without those that only the tab shows."""
    if isinstance(data, dict):
        return {k: tab_values(v) for k, v in data.items() if k not in IN_THE_TAB_ONLY and not k.endswith("_index")}
    return [tab_values(v) for v in data] if isinstance(data, list) else data


def helper_shape(bpy, helper, seam):
    """What a seam or support helper marks, as text: moving or reshaping it changes the 3MF."""
    if seam:
        line, problem = addon_module("orca_3mf.blender_seams").seam_line(helper, bpy.context)
        return problem or repr(line.segments)
    faces, problem = addon_module("orca_3mf.blender_supports").support_faces(helper, bpy.context, True)
    return problem or repr([v.tolist() for v in (faces.points, faces.triangles, faces.states)])


def settings_hash(bpy, props, scene, project):
    """sha1 of everything but the STLs that a project's 3MF is made from: the project in the Orca tab with the
    setup of its parts' objects, the seam and support helpers, and the 3MF its settings were taken from."""
    setups, helpers = {}, {}
    for plate in project.plates:
        for part in plate.parts:
            if part.source is not None:
                setups[part.source.name] = tab_values(props.json_dict(part.source.orca_reload_setup))
            setup = props.setup(part)
            for helper, seam in ((setup.seam, True), (setup.support, False)):
                if helper is not None and (helper.name, seam) not in helpers:
                    helpers[helper.name, seam] = helper_shape(bpy, helper, seam)
    tab = scene.orca_reload
    text = json.dumps([tab_values(props.json_dict(project)), project.profiles, setups,
                       sorted((name, seam, shape) for (name, seam), shape in helpers.items()),
                       tab.seam_width, tab.snap_distance,
                       file_hash(props.absolute(project.template)) if project.template else None], sort_keys=True)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def project_changed(bpy, props, scene, project):
    """Whether build_3mfs would build a project again."""
    out = os.path.join(props.builds_dir(scene, project), os.path.basename(props.project_path(scene, project)))
    recorded = load_record(os.path.join(props.builds_root(scene), RECORD)).get(project.name)
    stls = {p: file_hash(p) for p in project_stls(props, scene, project)}
    return needs_build(stls, settings_hash(bpy, props, scene, project), recorded, os.path.isfile(out))[0]


def build_3mfs(bpy, scene):
    """Rebuilds the ticked Orca projects whose STLs or settings changed. Returns (the names built, the names
    that should have been but weren't)."""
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

    todo, made_from, failed = [], {}, []
    print("\n=== 3MFs of %s" % scene.name, flush=True)
    for project in settings.projects:
        if not project.use:
            continue
        stls = {p: file_hash(p) for p in project_stls(props, scene, project)}
        missing = [os.path.basename(p) for p, h in stls.items() if h is None]
        if missing:
            print("  %-48s NOT BUILT, missing STL: %s" % (project.name, ", ".join(missing)))
            failed.append(project.name)
            continue
        settings_now = settings_hash(bpy, props, scene, project)
        go, why = needs_build(stls, settings_now, record.get(project.name), os.path.isfile(out_path(scene, project)))
        print("  %-48s %s" % (project.name, why if go else "unchanged"))
        if go:
            todo.append(project)
            made_from[project.name] = {"stls": {key(p): h for p, h in stls.items()}, "settings": settings_now}
        stem = os.path.splitext(os.path.basename(props.project_path(scene, project)))[0]
        old = glob.glob(os.path.join(props.builds_dir(scene, project), glob.escape(stem) + "_[0-9][0-9][0-9].3mf"))
        if old:
            print("  %-48s warning: numbered builds next to it go into the zips too: %s"
                  % ("", ", ".join(sorted(os.path.basename(o) for o in old))))
    if not todo:
        return [], failed

    ticks = {p.name: p.use for p in settings.projects}
    for p in settings.projects:
        p.use = p in todo
    original = props.build_path
    props.build_path = out_path
    try:
        for project in todo:
            os.makedirs(props.builds_dir(scene, project), exist_ok=True)
            if os.path.isfile(out_path(scene, project)):  # so an old one can't pass for the new one
                os.remove(out_path(scene, project))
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
            record[project.name] = made_from[project.name]
            built.append(project.name)
        else:
            print("  %s: no 3MF written, see the build report" % project.name)
            record.pop(project.name, None)
            failed.append(project.name)
    save_record(record_path, record)
    report = bpy.data.texts.get("Orca build report")
    if report:
        print(report.as_string())
    return built, failed


def release(scene_name, version):
    """build_release.py SCENE VERSION (zips only, never published here)."""
    sys.path.insert(0, HERE)
    import build_release
    print("\n=== Release zips of %s" % scene_name, flush=True)
    return build_release.main([scene_name, version])


def case_stls(scene_name):
    """{variant: {case STL path: sha1}} for the variants of the scene that have a render case bake.
    A variant's case STLs are the case_top/case_bottom files its release zip would take."""
    import itertools
    sys.path.insert(0, HERE)
    import build_release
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
        check_words([scene], args.words)
        export_stls(bpy, scene, args.words)
    built, failed = build_3mfs(bpy, scene)
    print("\n3MFs rebuilt: %s" % (", ".join(built) if built else "none"), flush=True)
    if failed:
        raise SystemExit("3MFs not built, so no zips: %s (the reason is above)" % ", ".join(failed))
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
