"""Rig scenes and workspaces named after the variants, each with the shared parts rig (Olex, 2026-12-20):

    GripV rig                       scene and workspace: case rig + parts rig
    GripX xbox rig      -> GripX rig                     case rig X xbox + parts rig
    GripX dualsense rig -> GripD rig                     case rig X dualsense + parts rig

The separate 'parts rig' scene and workspace go: the parts rig and its labels are linked into every rig scene.
grip_controls reads the variant from the scene name, so each tab sets its own variant, and the parts rig follows.
Run once on the latest Grip.blend:

    python rig_scenes_per_variant.py <Grip.blend>
"""
import sys

import bpy

RENAME = {"GripX xbox rig": "GripX rig", "GripX dualsense rig": "GripD rig"}
RIG_SCENES = {"GripV rig": "case rig", "GripX rig": "case rig X xbox", "GripD rig": "case rig X dualsense"}
PARTS = "parts rig"
LINK = (PARTS, PARTS + " labels")


def main(blend):
    bpy.ops.wm.open_mainfile(filepath=blend, load_ui=True)
    window = bpy.context.window_manager.windows[0]
    home_ws, home_scene = window.workspace, window.scene
    for old, new in RENAME.items():
        bpy.data.scenes[old].name = new
        bpy.data.workspaces[old].name = new
    for name in RIG_SCENES:
        scene = bpy.data.scenes[name]
        for c in LINK:
            if c not in scene.collection.children:
                scene.collection.children.link(bpy.data.collections[c])
    ws = bpy.data.workspaces.get(PARTS)
    if ws is not None and ws != home_ws:
        bpy.data.batch_remove([ws])
    if PARTS in bpy.data.scenes:
        bpy.data.scenes.remove(bpy.data.scenes[PARTS])
    # Both armatures in Pose Mode, the case rig active: the tab opens ready to drag either rig's handles
    scene = bpy.data.scenes["GripV rig"]
    window.scene = scene
    vl = scene.view_layers[0]
    parts, case = bpy.data.objects[PARTS], bpy.data.objects["case rig"]
    for ob in vl.objects:
        ob.select_set(ob in (parts, case), view_layer=vl)
    vl.objects.active = case
    ctx = dict(window=window, scene=scene, view_layer=vl, active_object=case, object=case,
               selected_objects=[case, parts], selected_editable_objects=[case, parts])
    with bpy.context.temp_override(**ctx):
        if case.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.object.mode_set(mode='POSE')
    print("modes:", case.mode, parts.mode, "| scenes:", [s.name for s in bpy.data.scenes],
          "| workspaces:", [w.name for w in bpy.data.workspaces])
    window.scene, window.workspace = home_scene, home_ws
    bpy.ops.wm.save_mainfile(filepath=blend)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0])
