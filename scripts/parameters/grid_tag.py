"""Call the case tops with a top grid `_grid` instead of `_top_grid`: "top" stood twice in their names, which made
muddled plate labels ("indent top_grid", now "top indent grid").

    blender -b --python scripts/parameters/grid_tag.py -- blender/Grip.blend

Run it with Combi Export, Orca 3MF and Blender Tracking enabled. It changes the tag in GripV's export presets and the
STL paths and names in its 3MF projects. The parameter `top grid` keeps its name.

Saving the file writes tracking.json and the preset JSON files again (the add-ons' save handlers).
"""
import os
import sys

import bpy

SCENE = "GripV"
OLD, NEW = "top_grid", "grid"


def export_tags(scene):
    from bl_ext.extensions.combi_export import data
    from bl_ext.extensions.combi_export.common import raw_edits
    changed = 0

    def rename(entry):
        nonlocal changed
        if isinstance(entry, dict):
            if entry.get("tag") == OLD:
                entry["tag"] = NEW
                changed += 1
            entry = list(entry.values())
        if isinstance(entry, list):
            for child in entry:
                rename(child)

    presets = data.copy_setup_to_dict(scene)["presets"]
    rename(presets)
    uids = [p.uid for p in scene.batch_stl_presets]
    with raw_edits():
        scene.batch_stl_presets.clear()
        for saved, uid in zip(presets, uids):
            new = scene.batch_stl_presets.add()
            data.paste_preset_from_dict(new, saved)
            new.uid = uid
    return changed


def print_plates(scene):
    changed = 0
    for project in scene.orca_reload.projects:
        for part in (part for plate in project.plates for part in plate.parts if OLD in part.path):
            part.path = part.path.replace(OLD, NEW)
            part.name = part.name.replace(OLD, NEW)
            changed += 1
    return changed


def main():
    path = os.path.abspath(sys.argv[sys.argv.index("--") + 1])
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    scene = bpy.data.scenes[SCENE]
    tags, parts = export_tags(scene), print_plates(scene)
    if not (tags and parts):
        raise SystemExit(f"{path}: {tags} tags and {parts} plate parts with {OLD!r}, nothing saved.")
    bpy.ops.wm.save_mainfile(filepath=path)
    print(f"{tags} tags and {parts} plate parts changed, saved {path}")


if __name__ == "__main__":
    main()
