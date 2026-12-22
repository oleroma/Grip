"""Place the bumpers (R1/L1) by the board instead of the X/Y/Z lever parameters.

Run once on Grip.blend, after the other place_*_on_board.py scripts:
    python scripts/board/place_bumpers_on_board.py blender/Grip.blend

The lever used to sit at the preset's X/Y/Z (28, -14, 40 in every preset): the
shaft centre. Now:
- `R1L1 lever parameters` has `shaft offset` instead of X/Y/Z: the shaft centre
  measured from the right shoulder switch (board part `right_shoulder`), in Grip
  axes. X/Y/Z minus the switch position, so (-10.5, 6.77, 0) on Alpakka, and
  every shaft stays where it was.
- `lever R1L1 outputs` returns `shaft offset` instead of X/Y/Z.
- `lever R1L1 base` moves the lever to the switch (from `board part`) plus the
  shaft offset. The left bumper stays the mirror of the right one across the
  middle, like before: the bumper cutters are built as one piece across the
  centre line (MirrorX welds them at X 0), so the pair is symmetric by design.
- `R1 base geometry` (old GripR1 bumpers) read the R1_pcb_button object; it gets
  the object's position as a fixed value, and the object (and its then empty
  collection `R1 control smd`) is deleted.
"""
import csv
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from place_buttons_on_board import BOARD_FILE, BOARD_TOP_EDGE_Y, BOARD_TOP_Z, NAMES  # noqa: E402

SWITCH = "right_shoulder"
AXES = ("X", "Y", "Z")


def switch_position():
    rows = list(csv.DictReader(open(bpy.path.abspath(BOARD_FILE), newline="")))
    r = rows[NAMES.index(SWITCH)]
    return float(r["x"]), float(r["y"]) + BOARD_TOP_EDGE_Y, BOARD_TOP_Z


def items(ng, in_out):
    return [i for i in ng.interface.items_tree if getattr(i, "in_out", None) == in_out]


def lever_parameters(sw):
    ng = bpy.data.node_groups["R1L1 lever parameters"]
    insts = [n for g in bpy.data.node_groups for n in g.nodes
             if n.bl_idname == "GeometryNodeGroup" and n.node_tree == ng]
    old = {n: [n.inputs[a].default_value for a in AXES] for n in insts}
    for n in insts:
        if any(n.inputs[a].is_linked for a in AXES):
            raise SystemExit(f"{n.id_data.name}: X/Y/Z is linked, not a plain value")
    s = ng.interface.new_socket("shaft offset", in_out="INPUT", socket_type="NodeSocketVector")
    s.subtype = "TRANSLATION"
    s.description = "Shaft centre of the right bumper from its shoulder switch (board part right_shoulder), in Grip axes. The left bumper is the mirror"
    cb = next(n for n in ng.nodes if n.bl_idname == "NodeCombineBundle" and "X" in n.inputs)
    gi = cb.inputs["X"].links[0].from_node
    cb.bundle_items.new("VECTOR", "shaft offset")
    ng.links.new(gi.outputs["shaft offset"], cb.inputs["shaft offset"])
    for a in AXES:
        cb.bundle_items.remove(next(i for i in cb.bundle_items if i.name == a))
    for i in [i for i in items(ng, "INPUT") if i.name in AXES]:
        ng.interface.remove(i)
    for n, (x, y, z) in old.items():
        off = (round(x - sw[0], 4), round(y - sw[1], 4), round(z - sw[2], 4))
        n.inputs["shaft offset"].default_value = off
        print(f"  {n.id_data.name}: X/Y/Z {x:g}, {y:g}, {z:g} -> shaft offset {off}")


def lever_outputs():
    ng = bpy.data.node_groups["lever R1L1 outputs"]
    users = []
    for g in bpy.data.node_groups:
        for n in g.nodes:
            if n.bl_idname == "GeometryNodeGroup" and n.node_tree == ng:
                links = {a: [l.to_socket for l in n.outputs[a].links] for a in AXES}
                if any(links.values()):
                    users.append((g, n, links))
    sb = next(n for n in ng.nodes if n.bl_idname == "NodeSeparateBundle" and "X" in n.outputs)
    go = next(n for n in ng.nodes if n.bl_idname == "NodeGroupOutput")
    s = ng.interface.new_socket("shaft offset", in_out="OUTPUT", socket_type="NodeSocketVector")
    s.subtype = "TRANSLATION"
    sb.bundle_items.new("VECTOR", "shaft offset")
    ng.links.new(sb.outputs["shaft offset"], go.inputs["shaft offset"])
    for a in AXES:
        sb.bundle_items.remove(next(i for i in sb.bundle_items if i.name == a))
    for i in [i for i in items(ng, "OUTPUT") if i.name in AXES]:
        ng.interface.remove(i)
    return users


def shaft_from_board(users):
    bp = bpy.data.node_groups["board part"]
    for g, n, links in users:
        part = g.nodes.new("GeometryNodeGroup"); part.node_tree = bp; part.label = "board part"
        part.inputs["part"].default_value = SWITCH
        part.location = (n.location.x, n.location.y + 250); part.parent = n.parent
        add = g.nodes.new("ShaderNodeVectorMath"); add.operation = "ADD"; add.label = "shaft"
        add.location = (n.location.x + 250, n.location.y + 150); add.parent = n.parent
        g.links.new(part.outputs["position"], add.inputs[0]); g.links.new(n.outputs["shaft offset"], add.inputs[1])
        sep = g.nodes.new("ShaderNodeSeparateXYZ"); sep.location = (n.location.x + 450, n.location.y + 150); sep.parent = n.parent
        g.links.new(add.outputs[0], sep.inputs[0])
        for a, targets in links.items():
            for t in targets:
                g.links.new(sep.outputs[a], t)
        print(f"  {g.name}: shaft = board {SWITCH} + shaft offset ({sum(map(len, links.values()))} links)")


def drop_control_object():
    obj = bpy.data.objects["R1_pcb_button"]
    for g in bpy.data.node_groups:
        for n in [n for n in g.nodes if n.bl_idname == "GeometryNodeObjectInfo" and n.inputs["Object"].default_value == obj]:
            used = [o.name for o in n.outputs if o.is_linked]
            if used != ["Location"]:
                raise SystemExit(f"{g.name}/{n.name}: uses {used} of R1_pcb_button, not only Location")
            v = g.nodes.new("ShaderNodeCombineXYZ"); v.location = n.location; v.parent = n.parent
            v.label = "old R1 switch (GripR1)"
            for a, val in zip(AXES, obj.location):
                v.inputs[a].default_value = val
            for l in list(n.outputs["Location"].links):
                g.links.new(v.outputs[0], l.to_socket)
            g.nodes.remove(n)
            print(f"  {g.name}: R1_pcb_button -> fixed point {tuple(round(c, 3) for c in obj.location)}")
    cols = list(obj.users_collection)
    bpy.data.objects.remove(obj)
    for c in cols:
        if c.name == "R1 control smd" and not c.objects and not c.children:
            bpy.data.collections.remove(c)
            print("  collection R1 control smd deleted")
    print("  R1_pcb_button deleted")


def main(path=None):
    if path:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    sw = switch_position()
    lever_parameters(sw)
    users = lever_outputs()
    shaft_from_board(users)
    drop_control_object()
    if path:
        bpy.ops.wm.save_mainfile(filepath=path)
        print("saved", path)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0] if argv and argv[0].endswith(".blend") else None)
