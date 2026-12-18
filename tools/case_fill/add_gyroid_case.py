"""Adds a gyroid indent case to every released variant of GripV and GripX in Grip.blend.

Run once, headless, from the repo root (pip install bpy==5.3.1):

    python tools/case_fill/add_gyroid_case.py [--blend blender/Grip.blend]

What it changes, nothing else:

1. Combi Export: in "Case standard" (GripV and GripX), case_top and case_bottom get a second body: `body type`
   standard or indent, with `fill type` Gyroid. The indent value has file tag and folder "gyroid", so every
   standard file gets a gyroid twin in a gyroid/ folder next to it. The reinforcers keep their one file.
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

PRESET = "Case standard"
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


def value(menu, tag=None, folder=None):
    return {"value_string": "", "value_menu": menu, "use_tag": tag is not None, "tag": tag or "",
            "use_dir": folder is not None, "dir_tag": folder or "", "use_sweep": False, "sweep_range": "",
            "sweep_start": "0", "sweep_step": "1", "sweep_count": "2"}


def global_node(nodegroups):
    """The override node of the global parameters in a nodegroups list, added first when missing."""
    for ng in nodegroups:
        if ng["group"] == GLOBAL:
            for node in ng["nodes"]:
                if node["name"] == GLOBAL_NODE:
                    return node
    node = {"name": GLOBAL_NODE, "sub_path": "", "tag": "", "inputs": []}
    nodegroups.insert(0, {"group": GLOBAL, "sub_path": "", "tag": "", "nodes": [node]})
    return node


def add_gyroid_values(data, scene):
    """Gives case_top and case_bottom of "Case standard" a second body: body type indent with fill type Gyroid,
    file tag and folder "gyroid". Set on the objects, so the reinforcers keep the preset's body and name."""
    presets = scene.batch_stl_presets
    index = [p.name for p in presets].index(PRESET)
    d = data.copy_preset_to_dict(presets[index])
    body = None
    for inp in global_node(d["nodegroups"])["inputs"]:
        if inp["name"] == "body type":
            body = inp["values"][0]
    standard = dict(body, value_menu="standard")  # GripV: tag * (case_top_standard_...); GripX: no tag
    for c in d["collections"]:
        if c["collection_name"] != "case":
            continue
        for o in c["objects"]:
            node = global_node(o["nodegroups"])
            if any(i["name"] == "body type" for i in node["inputs"]):
                print(scene.name, ": gyroid values are already there")
                return
            node["inputs"][:0] = [  # first, so gyroid comes right after the preset's tags in the name
                {"name": "body type", "override_type": "MENU",
                 "values": [standard, value("indent", TAG, TAG)]},
                {"name": "fill type", "override_type": "MENU", "values": [value("Gyroid")]},
            ]
    live = presets[index]
    for c_data, c in zip(d["collections"], live.collections):  # same order: only the case objects' overrides change
        if c.collection_name != "case":
            continue
        for o_data, o in zip(c_data["objects"], c.objects):
            o.nodegroups.clear()
            for ng in o_data["nodegroups"]:
                data.paste_ng_from_dict(o.nodegroups, ng)
    print(scene.name, ": added the gyroid body to", PRESET)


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
        add_gyroid_values(data, scene)
        add_plates(props, scene)
    bpy.ops.wm.save_mainfile()


if __name__ == "__main__":
    main()
