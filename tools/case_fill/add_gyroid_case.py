"""Adds a gyroid indent case to every released variant of GripV and GripX in Grip.blend.

Run once, headless, from the repo root (pip install bpy==5.3.1):

    python tools/case_fill/add_gyroid_case.py [--blend blender/Grip.blend]

What it changes, nothing else:

1. Combi Export: a preset "Case gyroid" right after "Case standard" in the GripV and GripX scenes. It is a copy of
   "Case standard" with `body type` = indent, `fill type` = Gyroid (file tag "gyroid") and `hollow top` off, writing
   into a gyroid/ folder next to the standard case files. The reinforcers are not exported again: the gyroid plates
   use the standard ones.
     GripV: case_standard/gyroid/case_top_gyroid[_stock_bumpers][_dpad_stick]_cap_knob.stl, case_bottom_gyroid[...].stl
     GripX: <style>_style/case/gyroid/case_bottom_<style>_gyroid.stl,
            <style>_style/case/gyroid/<holes>/case_top_<style>_gyroid[_dpad_stick]_cap_knob_<holes>.stl
2. Orca 3MF: every per-variant case project (the ticked ones, one per release zip) gets the gyroid case on new
   plates after its standard plates: GripV one plate "gyroid" (bottom + top), GripX one plate per stick hole shape
   ("gyroid/circle_holes", "gyroid/hexagonal_holes", bottom + top). Parts copy the standard parts' setup (up, turn,
   seam, Orca settings, reinforcer modifier); the next Build nests them on the plate.

Saving writes blender/GripV_preset.json, GripX_preset.json, *_preset_3mf.json and tracking.json again.
Running it twice changes nothing more.
"""

import argparse
import os
import sys

import bpy  # noqa: F401  (before addon_utils)
import addon_utils

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

NAME = "Case gyroid"
SOURCE = "Case standard"
TAG = "gyroid"
GLOBAL = "global"
GLOBAL_NODE = "global parameters [global parameters]"


def enable_addons():
    repos = bpy.context.preferences.extensions.repos
    if "grip_repo" not in {r.module for r in repos}:
        repos.new(name="grip_repo", module="grip_repo", custom_directory=os.path.join(REPO, "extensions"),
                  source="USER")
    for mod in ("combi_export", "blender_tracking", "grip_controls", "orca_3mf"):
        addon_utils.enable("bl_ext.grip_repo." + mod, default_set=True)
    return sys.modules["bl_ext.grip_repo.combi_export.data"], sys.modules["bl_ext.grip_repo.orca_3mf.props"]


def value(menu, tag=None):
    return {"value_string": "", "value_menu": menu, "use_tag": tag is not None, "tag": tag or "",
            "use_dir": False, "dir_tag": "", "use_sweep": False, "sweep_range": "", "sweep_start": "0",
            "sweep_step": "1", "sweep_count": "2"}


def set_input(node, name, kind, values):
    """Sets (or adds) the override `name` of a node dict to exactly these values."""
    for inp in node["inputs"]:
        if inp["name"] == name:
            inp["values"] = values
            return
    node["inputs"].append({"name": name, "override_type": kind, "values": values})


def drop_input(node, name):
    node["inputs"] = [i for i in node["inputs"] if i["name"] != name]


def global_node(nodegroups):
    for ng in nodegroups:
        if ng["group"] == GLOBAL:
            for node in ng["nodes"]:
                if node["name"] == GLOBAL_NODE:
                    return node
    node = {"name": GLOBAL_NODE, "sub_path": "", "tag": "", "inputs": []}
    nodegroups.insert(0, {"group": GLOBAL, "sub_path": "", "tag": "", "nodes": [node]})
    return node


def gyroid_preset(data, src, scene):
    """A dict of the gyroid preset, made from the standard one."""
    d = data.copy_preset_to_dict(src)
    d["name"] = NAME
    glob = global_node(d["nodegroups"])
    set_input(glob, "body type", "MENU", [value("indent")])   # no tag: the file says gyroid, not indent
    set_input(glob, "fill type", "MENU", [value("Gyroid", TAG)])  # after style, so GripX reads _dualsense_gyroid
    set_input(glob, "hollow top", "BOOLEAN", [value("False")])
    d["collections"] = [c for c in d["collections"] if c["collection_name"] == "case"]
    for c in d["collections"]:
        for o in c["objects"]:
            for ng in o["nodegroups"]:
                for node in ng["nodes"]:
                    if node["name"] == GLOBAL_NODE:
                        drop_input(node, "hollow top")  # set once, on the preset
    if scene.name == "GripV":
        d["preset_prefix"] = "case_standard/gyroid"
    else:
        for c in d["collections"]:
            c["sub_path"] = "case/gyroid"
    return d


def add_preset(data, scene):
    presets = scene.batch_stl_presets
    names = [p.name for p in presets]
    if NAME in names:
        print(scene.name, ": preset", NAME, "is already there")
        return
    src = presets[names.index(SOURCE)]
    d = gyroid_preset(data, src, scene)
    new = presets.add()
    data.paste_preset_from_dict(new, d)
    presets.move(len(presets) - 1, names.index(SOURCE) + 1)
    data.ensure_preset_uids(scene)
    print(scene.name, ": added preset", NAME)


def gyroid_name(scene, path):
    """The gyroid file of a standard case file name."""
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    if scene.name == "GripV":
        return name.replace("_standard", "_" + TAG, 1)
    for style in ("dualsense", "xbox"):
        if "_%s" % style in name:
            return name.replace("_%s" % style, "_%s_%s" % (style, TAG), 1)
    raise ValueError(name)


def case_projects(scene):
    """The ticked case projects: one per release zip."""
    word = "_case_standard" if scene.name == "GripV" else "_case_"  # GripV's hollow is not released
    return [p for p in scene.orca_reload.projects if p.use and word in p.name]


def part_copy(props, part, path, modifier_up):
    """A dict of a new part like `part` (a dict of props.to_dict), reading `path`, unplaced, its modifiers one or
    more folders up."""
    d = dict(part)
    d.pop("source", None)
    d["path"] = path
    d["name"] = ""
    d["mark"], d["mark_note"] = "NONE", ""
    d["instances"] = [{"placed": False, "x": 0.0, "y": 0.0, "turn": 0.0}]
    d["instance_index"] = 0
    d["modifiers"] = [dict(m, path=modifier_up + m["path"]) for m in part["modifiers"]]
    return d


def add_plate(props, project, name, parts, gap, meta):
    plate = project.plates.add()
    plate.name = name
    plate.use = True
    plate.gap = gap
    plate.orca_meta = meta
    for d in parts:
        props.from_dict(plate.parts.add(), d)


def add_plates(props, scene):
    for project in case_projects(scene):
        # read everything first: adding a plate moves the plates in memory
        plates = [props.to_dict(p) for p in project.plates]
        if any(p["name"].startswith(TAG) for p in plates):
            print(scene.name, project.name, ": gyroid plates are already there")
            continue
        meta, gap = plates[0]["orca_meta"], plates[0]["gap"]
        new = []
        if scene.name == "GripV":
            new.append((TAG, [part_copy(props, part, gyroid_name(scene, part["path"]), "../")
                              for plate in plates for part in plate["parts"]]))
        else:
            bottom = [part for plate in plates if plate["name"] == "case" for part in plate["parts"]]
            for plate in plates:
                if plate["name"] == "case":
                    continue
                parts = [part_copy(props, part, "../" + gyroid_name(scene, part["path"]), "../../")
                         for part in bottom]
                parts += [part_copy(props, part, gyroid_name(scene, part["path"]), "../../" + plate["name"] + "/")
                          for part in plate["parts"]]
                new.append((TAG + "/" + plate["name"], parts))  # gyroid/circle_holes
        for name, parts in new:
            add_plate(props, project, name, parts, gap, meta)
        project.plate_index = len(project.plates) - 1
        print(scene.name, project.name, ": added plates", ", ".join(n for n, _ in new))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", default=os.path.join(REPO, "blender", "Grip.blend"))
    a = ap.parse_args(argv)
    data, props = enable_addons()
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(a.blend), load_ui=True)  # keep the workspaces
    for name in ("GripV", "GripX"):
        scene = bpy.data.scenes[name]
        add_preset(data, scene)
        add_plates(props, scene)
    bpy.ops.wm.save_mainfile()


if __name__ == "__main__":
    main()
