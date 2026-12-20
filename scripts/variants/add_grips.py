"""Experiment (Olex, 2026-12-20): the SNES setup back as a variant, GripS, on branch claude/snes-variant.

The SNES setup is Olex's commit 16d8164 "snes??!!?" (2026-07-14, blender/gripr1.blend): parked, unwired pieces.
Still in Grip.blend: the cage `basemesh GripS`, the stick cutouts in collection `snes`, and the "SNES" trigger
frames in `old GripV R2/R4 parameters`. Lost since July: the SNES stick L/R presets and back screw position; their
values are written out below (STICKS, BACK_SCREW), as read from that commit. This:

1. makes the layer and variant GripS on top of GripV, as the Grip tab's New layer does (grip_controls layers.py),
   with GripV's variant index, so the case is built the GripV way;
2. gives its R2/R4 the SNES trigger values, its sticks and back screw the July SNES values, (button rotation 90 read as degrees -> radians), then purges every
   value equal to GripV, so the layer holds only what differs;
3. `basemesh variant` takes `basemesh GripS` and `sticks cutouts` the snes cutouts when the GripS layer is on;
4. adds scene and workspace GripS (GripV's collections with the GripS cage instead of GripV's).

    python add_grips.py <Grip.blend> <grip_controls repo>
"""
import math
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "tools", "case_rig"))
from add_rig_workspaces import WorkspaceDNA  # noqa: E402

NAME, BASE = "GripS", "GripV"
FLAG = f"{NAME} layer"
RENAMED = {"height": "trigger height", "top bevel": "trigger top bevel", "width": "trigger width"}

# July SNES stick presets (16d8164 "GripV stick L/R parameters", frames "SNES"), under today's bundle keys.
# Menus (top shape, top curvature, texture type) are set on the part group's Menu Switch nodes.
_STICK_COMMON = {
    "range degrees": 10.0, "contact top offset": 0.4, "base height": 8.8, "top bevel": 0.6,
    "shaft tolerance": 0.2, "shaft Z offset": 0.0, "hole bevel": 1.0, "hole radius": 7.0,
    "stick subdivision": 128, "stick hole subdivision": 128, "stick XY correction": False,
    "shaft X correction": 0.0, "shaft Y correction": 0.0, "case cutout thickness": 2.5,
    "swap stick rotation": False, "swap top rotation": False, "texture": True, "square top subd": 4,
    "texture height": 0.2, "texture sharpness": 0.4, "texture subdivisions": 3,
    "square texture height": 0.4, "square texture sharpness": 0.4, "sheild": False,
}
STICKS = {
    "stick L": dict(_STICK_COMMON, **{
        "stick top radius": 6.5, "stick heght": 7.0, "contact bottom offset": 1.2, "topmost offset": 1.3,
        "base size": 4.2, "middle bevel": 1.2, "contact angle": 23.0, "X correction": 0.05, "Y correction": 1.0,
        "icosahedron curvature offset": -10.2, "square texture subdivisions": 4, "grid curvature offset": 10.6,
        "square morph": 0.08, "sheild height": 12.3, "shield cutoff height": 4.45, "sheild radius": 0.85,
        "FDM shield thickness": 0.1, "FDM Z correction": 1.6,
        "menus": {"top shape": "circle", "top curvature": "concave", "texture type": "icosahedron"}}),
    "stick R": dict(_STICK_COMMON, **{
        "stick top radius": 6.0, "stick heght": 6.0, "contact bottom offset": 1.4, "topmost offset": 1.0,
        "base size": 5.0, "middle bevel": 0.3, "contact angle": 18.0, "X correction": 0.2, "Y correction": 0.0,
        "icosahedron curvature offset": -8.2, "square texture subdivisions": 5, "grid curvature offset": 0.0,
        "square morph": 0.1, "sheild height": 10.6, "shield cutoff height": 8.8, "sheild radius": -1.0,
        "FDM shield thickness": 0.5, "FDM Z correction": 3.0,
        "menus": {"top shape": "circle", "top curvature": "concave", "texture type": "grid"}}),
}
# July "snes" frame in GripV screw paramters: BACK screw position.
BACK_SCREW = {"position": (50.0, -68.0, 46.6), "rotation": math.pi}


def combine_items(node):
    return {it.name: s for it, s in zip(node.bundle_items, node.inputs)}


def snes_sticks_and_screw():
    """Write STICKS into GripS stick L/R and BACK_SCREW into GripS screw parameters' back screw (": 1")."""
    done = {}
    for part, values in STICKS.items():
        tree = bpy.data.node_groups[f"{NAME} {part} parameters"]
        items = combine_items(tree.nodes[tree.name])
        for key, value in values.items():
            if key == "menus":
                continue
            dst = items[key]
            if not dst.is_linked:
                dst.default_value = value
                done.setdefault(part, []).append(key)
        for menu, item in values["menus"].items():
            tree.nodes[menu].inputs[0].default_value = item
            done[part].append(menu)
    tree = bpy.data.node_groups[f"{NAME} screw parameters"]
    items = combine_items(tree.nodes[f"{NAME} screw parameters: 1"])
    for key, value in BACK_SCREW.items():
        items[key].default_value = value
    done["back screw"] = list(BACK_SCREW)
    return done


def snes_triggers(layers):
    """Copy the SNES frame's trigger values into GripS R2/R4 (keys the part group has, unlinked)."""
    done = {}
    for part in ("R2", "R4"):
        old = bpy.data.node_groups[f"old GripV {part} parameters"]
        frame = next(n for n in old.nodes if n.bl_idname == "NodeFrame" and (n.label == "SNES" or n.name == "Frame SNES"))
        src = next(n for n in old.nodes if n.parent == frame and n.bl_idname == "GeometryNodeGroup")
        tree = bpy.data.node_groups[f"{NAME} {part} parameters"]
        cb = tree.nodes[tree.name]
        items = {it.name: s for it, s in zip(cb.bundle_items, cb.inputs)}
        for s in src.inputs:
            if not hasattr(s, "default_value") or s.is_linked:
                continue
            key = s.name if s.name in items else RENAMED.get(s.name)
            dst = items.get(key)
            if dst is None or dst.is_linked or not hasattr(dst, "default_value"):
                continue
            value = s.default_value
            if key == "button rotation" and abs(value) > 2 * math.pi:
                value = math.radians(value)
            try:
                dst.default_value = value
                done.setdefault(part, []).append(key)
            except (TypeError, ValueError):
                pass
    return done


def flag_switch(tree, gv_socket, true_geo, label):
    """Between gv_socket's source and gv_socket: Switch on the GripS flag (True: true_geo)."""
    go = next(n for n in tree.nodes if getattr(n, "node_tree", None) and n.node_tree.name == "global outputs")
    src = gv_socket.links[0].from_socket
    sw = tree.nodes.new("GeometryNodeSwitch")
    sw.input_type = 'GEOMETRY'
    sw.label = label
    sw.location = (gv_socket.node.location[0] - 200, gv_socket.node.location[1] + 200)
    tree.links.new(go.outputs[FLAG], sw.inputs["Switch"])
    tree.links.new(src, sw.inputs["False"])
    tree.links.new(true_geo, sw.inputs["True"])
    tree.links.new(sw.outputs[0], gv_socket)
    return sw


def basemesh(tree):
    pvs = tree.nodes["part variant switching"]
    ci = tree.nodes.new("GeometryNodeCollectionInfo")
    ci.inputs["Collection"].default_value = bpy.data.collections["basemesh GripS"]
    ci.inputs["Separate Children"].default_value = True
    ci.transform_space = 'RELATIVE'
    ri = tree.nodes.new("GeometryNodeRealizeInstances")
    ci.location = (pvs.location[0] - 700, pvs.location[1] + 400)
    ri.location = (pvs.location[0] - 450, pvs.location[1] + 400)
    tree.links.new(ci.outputs[0], ri.inputs[0])
    flag_switch(tree, pvs.inputs["GripV"], ri.outputs[0], "GripS basemesh")


def stick_cutouts(tree):
    pvs = tree.nodes["part variant switching"]
    join = tree.nodes.new("GeometryNodeJoinGeometry")
    join.location = (pvs.location[0] - 450, pvs.location[1] + 400)
    for i, name in enumerate(("Stick R cutout snes", "StickL cutout snes")):
        oi = tree.nodes.new("GeometryNodeObjectInfo")
        oi.inputs["Object"].default_value = bpy.data.objects[name]
        oi.transform_space = 'RELATIVE'
        oi.location = (pvs.location[0] - 700, pvs.location[1] + 400 - 200 * i)
        tree.links.new(oi.outputs["Geometry"], join.inputs[0])
    flag_switch(tree, pvs.inputs["GripV"], join.outputs[0], "GripS stick cutouts")


def copy_layers(a, b):
    for ca in a.children:
        cb = b.children.get(ca.name)
        if cb is not None:
            cb.exclude, cb.hide_viewport = ca.exclude, ca.hide_viewport
            copy_layers(ca, cb)


def scene_and_workspace(window, dna):
    src = bpy.data.scenes[BASE]
    scene = bpy.data.scenes.new(NAME)
    for attr in ("system", "scale_length", "length_unit"):
        setattr(scene.unit_settings, attr, getattr(src.unit_settings, attr))
    scene.world = src.world
    for c in src.collection.children:
        scene.collection.children.link(bpy.data.collections["basemesh GripS"] if c.name == "basemesh GripV" else c)
    for ob in src.collection.objects:
        scene.collection.objects.link(ob)
    home_ws, home_scene = window.workspace, window.scene
    window.scene = scene
    copy_layers(src.view_layers[0].layer_collection, scene.view_layers[0].layer_collection)
    src_ws = bpy.data.workspaces[BASE]
    window.workspace = src_ws
    before = set(bpy.data.workspaces)
    with bpy.context.temp_override(window=window, workspace=src_ws):
        bpy.ops.workspace.duplicate()
    ws = (set(bpy.data.workspaces) - before).pop()
    ws.name = NAME
    ws.use_pin_scene = True
    ws.object_mode = src_ws.object_mode
    window.scene, window.workspace = home_scene, home_ws
    dna.set_pin(ws, scene)
    tabs = [w for w in sorted(bpy.data.workspaces, key=dna.get_order) if w != ws]
    at = tabs.index(bpy.data.workspaces.get("GripV rig") or src_ws) + 1
    tabs.insert(at, ws)
    for i, w in enumerate(tabs):
        if w != home_ws:
            dna.set_order(w, i)


def main(blend, grip_controls):
    sys.path.insert(0, grip_controls)
    from grip_controls import layers
    bpy.ops.wm.open_mainfile(filepath=blend, load_ui=True)
    window = bpy.context.window_manager.windows[0]
    dna = WorkspaceDNA(window.workspace)
    problem, report = layers.new_layer(BASE, NAME, BASE)
    if problem:
        raise SystemExit(problem)
    print(report)
    print("SNES values:", snes_triggers(layers))
    print("SNES sticks/screw:", snes_sticks_and_screw())
    problem, report = layers.purge(NAME, BASE)
    print(problem or report)
    basemesh(bpy.data.node_groups["basemesh variant"])
    stick_cutouts(bpy.data.node_groups["sticks cutouts"])
    scene_and_workspace(window, dna)
    bpy.ops.wm.save_mainfile(filepath=blend)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0], argv[1])
