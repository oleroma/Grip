"""Place the triggers by the board instead of the R2_pcb_button / R4_pcb_button objects.

Run once on Grip.blend, after place_buttons_on_board.py and place_sticks_on_board.py:
    python scripts/board/place_triggers_on_board.py blender/Grip.blend

What it changes:
- `board part` (new): `part` menu (SDL name) -> its position on the board and its
  footprint rotation. `place on board` now uses it too.
- `trigger align` no longer moves the trigger to the SMD object: the trigger is
  built in its own frame (origin = the switch on the board top). Its object input,
  `trigger base`'s and `trigger`/`R4`'s `SMD button` inputs and the muted
  `cancel out transform` in `trigger base` go away.
- `trigger top control` (case rig solve) and the six case rig arch widgets read
  the switch position from `board part` (R2 = right_trigger, R4 = right_paddle1).
- Trigger objects get `place on board` as the last modifier: R2, R2 tip, R2 bool on
  right_trigger, L2 on left_trigger, R4, R4 tip, R4 bool on right_paddle1, L4 on
  left_paddle1. The `left` flag still mirrors the shape in the part's own frame.
- The bools lose their Mirror modifier (a mirror across X=0 only works on a
  symmetric board): new objects L2 bool / L4 bool sit on the left rows, and the
  groups that read R2 bool / R4 bool also read them.
- R2_pcb_button, R4_pcb_button, the mirror empty R4 Zero (if nothing else uses it)
  and the then empty `R2R4 control smd` collection are deleted.
"""
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from place_buttons_on_board import NAMES  # noqa: E402

SMD_PART = {"R2_pcb_button": "right_trigger", "R4_pcb_button": "right_paddle1"}
# object -> board part; the left ones are built with the generator's left flag
TRIGGER_OBJECTS = {
    "R2": "right_trigger", "R2 tip": "right_trigger", "R2 bool": "right_trigger", "L2": "left_trigger",
    "R4": "right_paddle1", "R4 tip": "right_paddle1", "R4 bool": "right_paddle1", "L4": "left_paddle1",
}
LEFT_BOOLS = {"R2 bool": ("L2 bool", "left_trigger"), "R4 bool": ("L4 bool", "left_paddle1")}
BOOL_READERS = ["button shafts sdf", "protect parts"]


def sock(ng, name, in_out, stype, subtype=None, default=None, description=None):
    s = ng.interface.new_socket(name, in_out=in_out, socket_type=stype)
    if subtype:
        s.subtype = subtype
    if default is not None:
        s.default_value = default
    if description:
        s.description = description
    return s


def remove_input(ng, name):
    item = next(i for i in ng.interface.items_tree if getattr(i, "in_out", None) == "INPUT" and i.name == name)
    ng.interface.remove(item)


def input_ident(ng, name):
    return next(i.identifier for i in ng.interface.items_tree if getattr(i, "in_out", None) == "INPUT" and i.name == name)


def build_board_part():
    ng = bpy.data.node_groups.new("board part", "GeometryNodeTree")
    ng.description = "Where the board has a part (by SDL name): its position in Grip and its footprint rotation."
    part = sock(ng, "part", "INPUT", "NodeSocketMenu")
    sock(ng, "position", "OUTPUT", "NodeSocketVector")
    sock(ng, "rotation", "OUTPUT", "NodeSocketFloat", "ANGLE")
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-700, 0)
    go = N.new("NodeGroupOutput"); go.location = (300, 0)
    b = N.new("GeometryNodeGroup"); b.node_tree = bpy.data.node_groups["board"]; b.location = (-700, 250)
    bo = N.new("GeometryNodeGroup"); bo.node_tree = bpy.data.node_groups["board outputs"]; bo.location = (-500, 250)
    L.new(b.outputs[0], bo.inputs[0])
    row = N.new("GeometryNodeMenuSwitch"); row.data_type = "INT"; row.location = (-500, 0); row.label = "row"
    row.enum_items.clear()
    for name in NAMES:
        row.enum_items.new(name)
    for i, name in enumerate(NAMES):
        row.inputs[name].default_value = i
    L.new(gi.outputs["part"], row.inputs["Menu"])
    pos = N.new("GeometryNodeInputPosition"); pos.location = (-300, 200)
    sp = N.new("GeometryNodeSampleIndex"); sp.data_type = "FLOAT_VECTOR"; sp.domain = "POINT"; sp.location = (-100, 200)
    L.new(bo.outputs["parts"], sp.inputs["Geometry"]); L.new(pos.outputs[0], sp.inputs["Value"]); L.new(row.outputs[0], sp.inputs["Index"])
    rot = N.new("GeometryNodeInputNamedAttribute"); rot.data_type = "FLOAT"; rot.inputs["Name"].default_value = "rot"; rot.location = (-300, -150)
    sr = N.new("GeometryNodeSampleIndex"); sr.data_type = "FLOAT"; sr.domain = "POINT"; sr.location = (-100, -100)
    L.new(bo.outputs["parts"], sr.inputs["Geometry"]); L.new(rot.outputs["Attribute"], sr.inputs["Value"]); L.new(row.outputs[0], sr.inputs["Index"])
    rad = N.new("ShaderNodeMath"); rad.operation = "RADIANS"; rad.location = (100, -100)
    L.new(sr.outputs[0], rad.inputs[0])
    L.new(sp.outputs[0], go.inputs["position"]); L.new(rad.outputs[0], go.inputs["rotation"])
    part.default_value = NAMES[0]
    return ng


def board_part_node(ng, bp, like, part=None):
    n = ng.nodes.new("GeometryNodeGroup"); n.node_tree = bp
    n.location = like.location; n.parent = like.parent; n.label = "board part"
    if part:
        n.inputs["part"].default_value = part
    return n


def menu_values(ng_name, inp):
    """(object, value) of every modifier using group ng_name, to restore menus after a rebuild."""
    ng = bpy.data.node_groups[ng_name]
    ident = input_ident(ng, inp)
    return [(o, m.name, getattr(m.properties.inputs, ident).value) for o in bpy.data.objects
            for m in o.modifiers if m.type == "NODES" and m.node_group == ng]


def place_on_board_uses_board_part(bp):
    ng = bpy.data.node_groups["place on board"]
    saved = menu_values("place on board", "part")
    N, L = ng.nodes, ng.links
    gi = next(n for n in N if n.bl_idname == "NodeGroupInput")
    tg = next(n for n in N if n.bl_idname == "GeometryNodeTransform" and n.inputs["Translation"].is_linked
              and n.inputs["Translation"].links[0].from_node.bl_idname == "GeometryNodeSampleIndex")
    sw = next(n for n in N if n.bl_idname == "GeometryNodeSwitch")
    row = next(n for n in N if n.bl_idname == "GeometryNodeMenuSwitch")
    n = board_part_node(ng, bp, row)
    L.new(gi.outputs["part"], n.inputs["part"])
    L.new(n.outputs["position"], tg.inputs["Translation"])
    L.new(n.outputs["rotation"], sw.inputs["True"])
    for old in [x for x in N if x.bl_idname in ("GeometryNodeMenuSwitch", "GeometryNodeSampleIndex", "GeometryNodeInputPosition",
                                                  "GeometryNodeInputNamedAttribute")
                or (x.bl_idname == "ShaderNodeMath" and x.operation == "RADIANS")
                or (x.bl_idname == "GeometryNodeGroup" and x.node_tree and x.node_tree.name in ("board", "board outputs"))]:
        N.remove(old)
    ident = input_ident(ng, "part")
    for o, mname, val in saved:
        getattr(o.modifiers[mname].properties.inputs, ident).value = val
    print(f"  place on board uses board part ({len(saved)} modifiers kept their part)")


def trigger_in_own_frame():
    ta = bpy.data.node_groups["trigger align"]
    oi = next(n for n in ta.nodes if n.bl_idname == "GeometryNodeObjectInfo")
    for l in oi.outputs["Location"].links:
        l.to_socket.default_value = (0.0, 0.0, 0.0)
    ta.nodes.remove(oi)     # the SMD location term of the offset becomes 0: the trigger stays in its own frame
    remove_input(ta, "Object")
    tb = bpy.data.node_groups["trigger base"]
    cot = next(n for n in tb.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name == "cancel out transform")
    src = cot.inputs[0].links[0].from_socket
    dst = [l.to_socket for l in cot.outputs[0].links]
    tb.nodes.remove(cot)
    for d in dst:
        tb.links.new(src, d)
    remove_input(tb, "SMD BUTTON")
    for g in ("trigger", "R4"):
        remove_input(bpy.data.node_groups[g], "SMD button")
    print("  trigger align: no SMD object; trigger base: no SMD BUTTON, cancel out transform removed")


def rig_reads_board(bp):
    tc = bpy.data.node_groups["trigger top control"]
    insts = [(g, n, SMD_PART[n.inputs["SMD button"].default_value.name]) for g in bpy.data.node_groups for n in g.nodes
             if n.bl_idname == "GeometryNodeGroup" and n.node_tree == tc]
    sock(tc, "part", "INPUT", "NodeSocketMenu", description="The trigger's switch on the board")
    oi = next(n for n in tc.nodes if n.bl_idname == "GeometryNodeObjectInfo")
    n = board_part_node(tc, bp, oi)
    gi = tc.nodes.new("NodeGroupInput"); gi.location = (oi.location.x - 200, oi.location.y); gi.parent = oi.parent
    tc.links.new(gi.outputs["part"], n.inputs["part"])
    for l in list(oi.outputs["Location"].links):
        tc.links.new(n.outputs["position"], l.to_socket)
    tc.nodes.remove(oi)
    remove_input(tc, "SMD button")
    for g, inst, part in insts:
        inst.inputs["part"].default_value = part
        print(f"  {g.name}: trigger top control on {part}")
    for g in bpy.data.node_groups:
        if not g.name.startswith("WGT case rig") or not g.name.endswith("arch"):
            continue
        oi = next((n for n in g.nodes if n.bl_idname == "GeometryNodeObjectInfo" and n.inputs["Object"].default_value
                   and n.inputs["Object"].default_value.name in SMD_PART), None)
        if not oi:
            continue
        part = SMD_PART[oi.inputs["Object"].default_value.name]
        n = board_part_node(g, bp, oi, part)
        for l in list(oi.outputs["Location"].links):
            g.links.new(n.outputs["position"], l.to_socket)
        g.nodes.remove(oi)
        print(f"  {g.name}: switch from board part {part}")


def set_input(mod, name, value):
    getattr(mod.properties.inputs, input_ident(mod.node_group, name)).value = value


def add_left_bools():
    for rname, (lname, part) in LEFT_BOOLS.items():
        r = bpy.data.objects[rname]
        mir = [m for m in r.modifiers if m.type == "MIRROR"]
        for m in mir:
            r.modifiers.remove(m)
        lo = r.copy(); lo.name = lname
        for c in r.users_collection:
            c.objects.link(lo)
        gen = next(m for m in lo.modifiers if m.type == "NODES")
        flag = "left" if "left" in [i.name for i in gen.node_group.interface.items_tree] else "Left"
        set_input(gen, flag, True)
        TRIGGER_OBJECTS[lname] = part
        print(f"  {rname}: Mirror removed; {lname} on {part}")
    for gname in BOOL_READERS:
        ng = bpy.data.node_groups[gname]
        for oi in [n for n in ng.nodes if n.bl_idname == "GeometryNodeObjectInfo" and n.inputs["Object"].default_value
                   and n.inputs["Object"].default_value.name in LEFT_BOOLS]:
            lname = LEFT_BOOLS[oi.inputs["Object"].default_value.name][0]
            targets = [l.to_socket for l in oi.outputs["Geometry"].links]
            lo = ng.nodes.new("GeometryNodeObjectInfo"); lo.transform_space = oi.transform_space
            lo.inputs["Object"].default_value = bpy.data.objects[lname]
            lo.location = (oi.location.x, oi.location.y - 250); lo.parent = oi.parent
            j = ng.nodes.new("GeometryNodeJoinGeometry"); j.location = (oi.location.x + 200, oi.location.y); j.parent = oi.parent
            ng.links.new(lo.outputs["Geometry"], j.inputs[0]); ng.links.new(oi.outputs["Geometry"], j.inputs[0])
            for t in targets:
                ng.links.new(j.outputs[0], t)
            print(f"  {gname}: reads {lname} too")


def place_objects():
    place = bpy.data.node_groups["place on board"]
    for oname, part in TRIGGER_OBJECTS.items():
        o = bpy.data.objects[oname]
        if any(abs(v) > 1e-6 for v in (*o.location, *o.rotation_euler)):
            raise SystemExit(f"{oname}: not at 0,0,0")
        mod = o.modifiers.new("place on board", "NODES"); mod.node_group = place
        set_input(mod, "part", part)
        print(f"  placed {oname} on {part}")


def delete_smd_objects():
    for name in SMD_PART:
        bpy.data.objects.remove(bpy.data.objects[name])
    zero = bpy.data.objects.get("R4 Zero")
    used = zero and any(getattr(m, "mirror_object", None) == zero for o in bpy.data.objects for m in o.modifiers)
    used = used or any(getattr(i, "default_value", None) == zero for g in bpy.data.node_groups for n in g.nodes for i in n.inputs)
    if zero and not used and zero.users <= len(zero.users_collection):
        bpy.data.objects.remove(zero)
        print("  R4 Zero deleted (unused)")
    col = bpy.data.collections.get("R2R4 control smd")
    if col and not col.objects and not col.children:
        bpy.data.collections.remove(col)
        print("  collection R2R4 control smd deleted")
    print("  R2_pcb_button, R4_pcb_button deleted")


def main(path=None):
    if path:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    bp = build_board_part()
    place_on_board_uses_board_part(bp)
    rig_reads_board(bp)
    trigger_in_own_frame()
    add_left_bools()
    place_objects()
    delete_smd_objects()
    if path:
        bpy.ops.wm.save_mainfile(filepath=path)
        print("saved", path)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0] if argv and argv[0].endswith(".blend") else None)
