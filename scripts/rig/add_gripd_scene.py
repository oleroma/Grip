"""Scene and workspace GripD, like GripX's (Olex, 2026-12-20): grip_controls sets the variant from the scene
shown, so GripD gets a scene of its own. It links the same collections as the GripX scene (nothing is copied) and
has no export presets: GripX's presets still export GripD. The workspace is a copy of GripX's, pinned to GripD,
right after the GripX rig tab.

    python add_gripd_scene.py <Grip.blend>
"""
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "tools", "case_rig"))
from add_rig_workspaces import WorkspaceDNA  # noqa: E402

SRC, NEW = "GripX", "GripD"


def copy_layers(a, b):
    for ca in a.children:
        cb = b.children.get(ca.name)
        if cb is not None:
            cb.exclude, cb.hide_viewport, cb.holdout, cb.indirect_only = \
                ca.exclude, ca.hide_viewport, ca.holdout, ca.indirect_only
            copy_layers(ca, cb)


def main(blend):
    bpy.ops.wm.open_mainfile(filepath=blend, load_ui=True)
    window = bpy.context.window_manager.windows[0]
    home_ws, home_scene = window.workspace, window.scene
    dna = WorkspaceDNA(home_ws)
    src = bpy.data.scenes[SRC]
    scene = bpy.data.scenes.new(NEW)
    for attr in ("system", "scale_length", "length_unit"):
        setattr(scene.unit_settings, attr, getattr(src.unit_settings, attr))
    scene.world = src.world
    for c in src.collection.children:
        scene.collection.children.link(c)
    for ob in src.collection.objects:
        scene.collection.objects.link(ob)
    window.scene = scene                          # a new scene's view layer gets its collections once shown
    vl, svl = scene.view_layers[0], src.view_layers[0]
    copy_layers(svl.layer_collection, vl.layer_collection)
    for ob in svl.objects:
        if ob.name in vl.objects:
            vl.objects[ob.name].hide_set(ob.hide_get(view_layer=svl), view_layer=vl)
    if svl.objects.active is not None and svl.objects.active.name in vl.objects:
        vl.objects.active = vl.objects[svl.objects.active.name]
    src_ws = bpy.data.workspaces[SRC]
    window.workspace = src_ws
    before = set(bpy.data.workspaces)
    with bpy.context.temp_override(window=window, workspace=src_ws):
        bpy.ops.workspace.duplicate()
    ws = (set(bpy.data.workspaces) - before).pop()
    ws.name = NEW
    ws.use_pin_scene = True
    ws.object_mode = src_ws.object_mode
    window.scene, window.workspace = home_scene, home_ws
    dna.set_pin(ws, scene)
    tabs = [w for w in sorted(bpy.data.workspaces, key=dna.get_order) if w not in (ws, bpy.data.workspaces["GripD rig"])]
    at = tabs.index(bpy.data.workspaces["GripX rig"]) + 1
    tabs[at:at] = [ws, bpy.data.workspaces["GripD rig"]]
    for i, w in enumerate(tabs):
        if w != home_ws:
            dna.set_order(w, i)
    for w in tabs:
        pin = dna.pin_scene(w)
        print(f"{w.name:12} pinned {pin.name if pin else None}")
    bpy.ops.wm.save_mainfile(filepath=blend)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0])
