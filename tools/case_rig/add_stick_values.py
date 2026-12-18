"""add_stick_values.py: let more stick values be changed through '<Variant> stick L/R parameters (rig)', the
same way the handles change height and radii, so an animation (or a driver) can show stick variations.

For every item below the rig group gets a node you can key or drive, and a Store Bundle Item that replaces
the manual value only while 'use rig' is on:

  numbers   'move: <item>' Value node, 0 at rest: manual + move
            range degrees, texture height (icosahedron), square texture height (grid)
  menus     'set: <item>' Integer node, -1 at rest = the manual choice; 0, 1, 2 = that menu entry
            top type (top shape: 0 circle, 1 square), texture type (top curvature: 0 concave, 1 convex, 2 flat),
            flat texture type (texture type: 0 grid, 1 icosahedron)

At rest (0 and -1) every value is the manual one exactly. No handles: these have no bones.

  blender -b blender/Grip.blend --python tools/case_rig/add_stick_values.py [-- GripV stick L parameters ...]
Default: GripV stick L parameters. Saves the file.
"""
import sys

import bpy

FLOATS = ("range degrees", "texture height", "square texture height")
INTS = ("top type", "texture type", "flat texture type")


def node(tree, kind, name, x, y):
    n = tree.nodes.new(kind)
    n.name = n.label = name
    n.location = (x, y)
    return n


def add(group_name):
    rig = bpy.data.node_groups[f"{group_name} (rig)"]
    sep = rig.nodes["manual values"]
    use = rig.nodes["use rig"]
    prev = use.inputs["True"].links[0].from_socket            # end of the chain of stores
    x = prev.node.location.x + 200
    y0 = min(n.location.y for n in rig.nodes if n.name.startswith(("move: ", "set: "))) - 160
    have = {o.name for o in sep.outputs}
    for k, it in enumerate(FLOATS + INTS):
        if f"rig value: {it}" in rig.nodes:
            print("already there:", rig.name, it)
            continue
        is_int = it in INTS
        if it not in have:
            sep.bundle_items.new("INT" if is_int else "FLOAT", it)
        y = y0 - 160 * k
        store = node(rig, "NodeStoreBundleItem", f"rig value: {it}", x, 300)
        store.socket_type = "INT" if is_int else "FLOAT"
        store.inputs["Path"].default_value = it
        if is_int:
            val = node(rig, "FunctionNodeInputInt", f"set: {it}", -350, y)
            val.integer = -1
            cmp = node(rig, "FunctionNodeCompare", f"chosen: {it}", -100, y)
            cmp.data_type = "INT"
            cmp.operation = "GREATER_EQUAL"
            rig.links.new(val.outputs[0], cmp.inputs[0])
            cmp.inputs[1].default_value = 0
            sw = node(rig, "GeometryNodeSwitch", f"apply: {it}", 150, y)
            sw.input_type = "INT"
            rig.links.new(cmp.outputs[0], sw.inputs["Switch"])
            rig.links.new(sep.outputs[it], sw.inputs["False"])
            rig.links.new(val.outputs[0], sw.inputs["True"])
            rig.links.new(sw.outputs[0], store.inputs["Item"])
        else:
            val = node(rig, "ShaderNodeValue", f"move: {it}", -350, y)
            val.outputs[0].default_value = 0.0
            add_ = node(rig, "ShaderNodeMath", f"apply: {it}", -100, y)
            add_.operation = "ADD"
            rig.links.new(sep.outputs[it], add_.inputs[0])
            rig.links.new(val.outputs[0], add_.inputs[1])
            rig.links.new(add_.outputs[0], store.inputs["Item"])
        rig.links.new(prev, store.inputs["Bundle"])
        prev = store.outputs["Bundle"]
        x += 200
    rig.links.new(prev, use.inputs["True"])
    use.location.x = max(use.location.x, x)
    out = next(n for n in rig.nodes if n.bl_idname == "NodeGroupOutput")
    out.location.x = use.location.x + 200
    print(rig.name, ": animatable", FLOATS + INTS, flush=True)


if __name__ == "__main__":
    names = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ["GripV stick L parameters"]
    for g in names:
        add(g)
    if bpy.data.filepath:
        bpy.ops.wm.save_mainfile(filepath=bpy.data.filepath)
        print("saved", bpy.data.filepath, flush=True)
