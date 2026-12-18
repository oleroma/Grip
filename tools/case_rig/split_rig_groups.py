"""split_rig_groups.py: move the case rig's parameter copies out of the parts' own parameter groups.

Parts: R2, R4 (triggers), stick R, stick L, lever R1L1 (bumpers), in GripV and GripX.

Before, e.g. '<Variant> R2 parameters' held both the manual 'trigger parameters' node and the rig copy
('trigger parameters (rig)' + 'button top control'), with a 'use rig: trigger' switch between them (sticks
and bumpers the same: '<node> (rig)' + 'use rig: <node>'; GripX sticks also 'style: <node>').

After:
  '<Variant> R2 parameters'        only the manual nodes again (as before the rig).
  '<Variant> R2 parameters (rig)'  a duplicate of it in which the rig copy replaces the manual node
                                   (the handles' drivers move with it).
  '<Variant> parameters'           (the variant selector) uses both, through a switch 'use rig: R2' on the
                                   global 'use rig'.

At rest the rig copy gives the same values as the manual node, so every part stays the same. Run on a
Grip.blend that already holds the rig (Grip main since PR 31):

    python tools/case_rig/split_rig_groups.py [--blend blender/Grip.blend] [--parts "R2 parameters,stick R parameters,lever R1L1"]

It opens and saves the file with Olex's add-ons on (as Blender does on his PC), so tracking.json is written too.
"""
import argparse
import json
import os
import sys

import bpy
import addon_utils  # noqa: E402  (bpy first: it puts Blender's modules on the path)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
VARIANTS = ("GripV", "GripX")
RIG_TAG = " (rig"
PARTS = ("R2 parameters", "R4 parameters", "stick R parameters", "stick L parameters", "lever R1L1")
RIGS = {"GripV": ("case rig",), "GripX": ("case rig X dualsense", "case rig X xbox")}


def is_rig_switch(node):
    if node.bl_idname != "GeometryNodeSwitch":
        return False
    s = node.inputs.get("Switch")
    return bool(s and s.is_linked and s.links[0].from_socket.name == "use rig")


def source(sock):
    return sock.links[0].from_node if sock.is_linked else None


def move_outputs(tree, old, new):
    """Every link leaving old's first output now leaves new's first output."""
    for link in list(old.outputs[0].links):
        tree.links.new(new.outputs[0], link.to_socket)


def drop(tree, node):
    ad = tree.animation_data
    if ad:
        for fc in list(ad.drivers):
            if f'nodes["{node.name}"]' in fc.data_path:
                ad.drivers.remove(fc)
    tree.nodes.remove(node)


def feeds_only(node, gone):
    """True when every output link of node goes to a node in gone (or it has none)."""
    return all(l.to_node.name in gone for o in node.outputs for l in o.links)


def keep_side(tree, side):
    """Removes every 'use rig' switch of tree, keeping the 'False' (manual) or 'True' (rig) side, and the nodes that
    only fed the other side."""
    for sw in [n for n in tree.nodes if is_rig_switch(n)]:
        keep, lose = source(sw.inputs[side]), source(sw.inputs["False" if side == "True" else "True"])
        move_outputs(tree, sw, keep)
        if side == "True" and lose is not None:
            move_outputs(tree, lose, keep)          # anything else reading the manual node reads the rig one
        tree.nodes.remove(sw)
    if side == "False":                             # rig copies, style switches and controls left without a use
        while True:
            gone = [n for n in tree.nodes if not any(o.links for o in n.outputs) and is_rig_part(n)]
            if not gone:
                break
            for n in gone:
                drop(tree, n)


def is_rig_part(node):
    return (RIG_TAG in node.name or node.name.startswith("style: ")
            or (getattr(node, "node_tree", None) is not None and node.node_tree.name == "trigger top control"))


def prune(tree):
    """Removes the nodes whose output never reaches the group output (left over in the rig copy, such as the
    manual 'short / long' paddle menu that the rig node replaces)."""
    feeds = {}
    for link in tree.links:
        feeds.setdefault(link.to_node.name, set()).add(link.from_node.name)
    stack = [n.name for n in tree.nodes if n.bl_idname == "NodeGroupOutput"]
    live = set()
    while stack:
        n = stack.pop()
        if n not in live:
            live.add(n)
            stack.extend(feeds.get(n, ()))
    for n in [n for n in tree.nodes if n.name not in live and n.bl_idname not in ("NodeFrame", "NodeGroupInput")]:
        drop(tree, n)
    for f in [n for n in tree.nodes if n.bl_idname == "NodeFrame"]:
        if not any(n.parent == f for n in tree.nodes):
            tree.nodes.remove(f)


def retarget(manual, rig):
    """Drivers elsewhere (value labels) and the bones' 'show' lists that read a node now in the rig group."""
    for ng in bpy.data.node_groups:
        for fc in (ng.animation_data.drivers if ng.animation_data else ()):
            for v in fc.driver.variables:
                for t in v.targets:
                    if t.id == manual and t.data_path.startswith('nodes["'):
                        node = t.data_path.split('"')[1]
                        if node in rig.nodes and node not in manual.nodes:
                            t.id = rig
    for ob in bpy.data.objects:
        if ob.type != "ARMATURE":
            continue
        for pb in ob.pose.bones:
            if "show" in pb:
                show = json.loads(pb["show"])
                new = [[rig.name if g == manual.name and n in rig.nodes else g, n, *r] for g, n, *r in show]
                if new != show:
                    pb["show"] = json.dumps(new)


def split(variant, part):
    name = f"{variant} {part}"
    short = part.removesuffix(" parameters")
    manual = bpy.data.node_groups[name]
    rig_name = name + " (rig)"
    if rig_name in bpy.data.node_groups:
        print("already split:", name)
        return
    rig = manual.copy()
    rig.name = rig_name
    n_drv = len(rig.animation_data.drivers) if rig.animation_data else 0
    keep_side(rig, "True")
    prune(rig)
    keep_side(manual, "False")
    if manual.animation_data and not manual.animation_data.drivers:
        manual.animation_data_clear()
    # the variant selector picks manual or rig
    sel = bpy.data.node_groups[f"{variant} parameters"]
    gnode = next(n for n in sel.nodes if getattr(n, "node_tree", None) == manual)
    rnode = sel.nodes.new("GeometryNodeGroup")
    rnode.node_tree = rig
    rnode.name = rnode.label = rig_name
    rnode.location = gnode.location.x, gnode.location.y - 60
    rnode.parent = gnode.parent
    sw = sel.nodes.new("GeometryNodeSwitch")
    sw.input_type = "BUNDLE"
    sw.name = sw.label = f"use rig: {short}"
    sw.location = gnode.location.x + 220, gnode.location.y - 30
    sw.parent = gnode.parent
    glob = next(n for n in sel.nodes if getattr(n, "node_tree", None) and n.node_tree.name == "global outputs")
    for sock in gnode.inputs:
        if sock.is_linked:
            sel.links.new(sock.links[0].from_socket, rnode.inputs[sock.name])
    for link in list(gnode.outputs[0].links):
        sel.links.new(sw.outputs[0], link.to_socket)
    sel.links.new(gnode.outputs[0], sw.inputs["False"])
    sel.links.new(rnode.outputs[0], sw.inputs["True"])
    sel.links.new(glob.outputs["use rig"], sw.inputs["Switch"])
    # the rig remembers which group holds its trigger controls (press angle read-out)
    for rn in RIGS[variant]:
        ob = bpy.data.objects.get(rn)
        if ob is not None and "trigger groups" in ob:
            g = json.loads(ob["trigger groups"])
            if g.get(short) == name:
                g[short] = rig_name
                ob["trigger groups"] = json.dumps(g)
    retarget(manual, rig)
    print(f"{name}: rig nodes moved to '{rig_name}' ({n_drv} drivers), switch 'use rig: {short}' in '{sel.name}'")


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", default=os.path.join(REPO, "blender", "Grip.blend"))
    ap.add_argument("--parts", default=",".join(PARTS))
    a = ap.parse_args(argv)
    repos = bpy.context.preferences.extensions.repos
    if "grip_repo" not in {r.module for r in repos}:
        repos.new(name="grip_repo", module="grip_repo", custom_directory=os.path.join(REPO, "extensions"), source="USER")
    for m in ("combi_export", "blender_tracking", "grip_controls", "orca_3mf"):
        addon_utils.enable("bl_ext.grip_repo." + m, default_set=True)
    bpy.ops.wm.open_mainfile(filepath=a.blend)
    for variant in VARIANTS:
        for part in a.parts.split(","):
            split(variant, part)
    bpy.ops.wm.save_as_mainfile(filepath=a.blend, compress=True)
    print("saved", a.blend)


main()
