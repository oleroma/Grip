"""Place the D-pad stick, the capacitive plate / knob and the scroll wheel by the board.

Run once on Grip.blend, after the other place_*_on_board.py scripts:
    python scripts/board/place_clusters_on_board.py blender/Grip.blend

What it changes:
- `board part` gets two more spots after the SDL names: `dpad_center` (middle of
  the four D-pad switches) and `abxy_center` (middle of south/east/west/north),
  rotation 0. `place on board` offers them too.
- `case top above pivot` and `place stick on board` read only `pivot height` from
  the bundle, so any part with that parameter can use them.
- D-pad stick: `dpad stick parameters` gets `pivot height` (3.5, the ball pivot
  above the board top). `dpad stick`, `cap` and `stem base` take the case top in
  the pivot frame from `case top above pivot`. Its 7 objects sit at 0,0,0 with
  `place stick on board` on `dpad_center`.
- Capacitive plate / knob: `capacitive plate parameters` gets `plate rotation`
  (45 deg). `plate base`, `capacitive plate geometry` and `stem` build heights
  from `case top height`. `plate base` brings the ABXY cutters (now placed by the
  board, so in world space) into the plate's frame before subtracting them. cap
  and capacitive plate cutout sit at 0,0,0 with `place capacitive on board`.
- Scroll wheel: `scroll parameters` gets `axis offset`, the wheel axis from the
  encoder footprint (misc3). The wheel and core meshes take their 180 deg turn
  into their mesh data (the scroll groups only work radially around the axis).
  The 4 objects sit at 0,0,0 with `place scrollwheel on board` on misc3.
"""
import csv
import math
import os
import sys

import bpy
from mathutils import Matrix

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from place_buttons_on_board import BOARD_FILE, BOARD_TOP_EDGE_Y, BOARD_TOP_Z, NAMES  # noqa: E402

CENTERS = {"dpad_center": ["dpad_up", "dpad_down", "dpad_left", "dpad_right"],
           "abxy_center": ["south", "east", "west", "north"]}
DPAD_PIVOT = 3.5
DPAD_OBJECTS = ["ball support", "dpad stick bool", "dpad stick cap", "rocker", "rocker ball", "rocker support", "stick"]
CAP_OBJECTS = ["cap", "capacitive plate cutout"]
SCROLL_OBJECTS = ["scrollwheel (alpakka)", "scrollwheel core (alpakka)", "scrollwheel holder", "Wheel cutout (B)"]
SCROLL_TURNED = ["scrollwheel (alpakka)", "scrollwheel core (alpakka)"]
TOP_FACE = "basemesh top face position"


# ---------------------------------------------------------------- helpers
def sock(ng, name, in_out, stype, subtype=None, default=None, description=None):
    s = ng.interface.new_socket(name, in_out=in_out, socket_type=stype)
    if subtype:
        s.subtype = subtype
    if default is not None:
        s.default_value = default
    if description:
        s.description = description
    return s


def ident(ng, name):
    return next(i.identifier for i in ng.interface.items_tree if getattr(i, "in_out", None) == "INPUT" and i.name == name)


def set_input(mod, name, value):
    getattr(mod.properties.inputs, ident(mod.node_group, name)).value = value


def group_node(ng, tree, like=None, location=(0, 0), label=None):
    n = ng.nodes.new("GeometryNodeGroup"); n.node_tree = bpy.data.node_groups[tree] if isinstance(tree, str) else tree
    if like is not None:
        n.location = like.location; n.parent = like.parent
    else:
        n.location = location
    if label:
        n.label = label
    return n


def replace_output(ng, old, new_socket):
    for l in list(old.outputs[0].links):
        ng.links.new(new_socket, l.to_socket)
    ng.nodes.remove(old)


def top_face_nodes(ng):
    return [n for n in ng.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree and n.node_tree.name == TOP_FACE]


def board_rows():
    rows = list(csv.DictReader(open(bpy.path.abspath(BOARD_FILE), newline="")))
    return {n: (float(r["x"]), float(r["y"]) + BOARD_TOP_EDGE_Y, BOARD_TOP_Z) for n, r in zip(NAMES, rows)}


def menu_users():
    """Every place where a menu fed by `board part` holds a value, to restore after the menu grows."""
    trees = {"board part", "place on board", "place stick on board", "trigger top control"}
    saved = []
    for o in bpy.data.objects:
        for m in o.modifiers:
            if m.type == "NODES" and m.node_group and m.node_group.name in trees:
                saved.append(("mod", o, m.name, getattr(m.properties.inputs, ident(m.node_group, "part")).value))
    for g in bpy.data.node_groups:
        for n in g.nodes:
            if n.bl_idname == "GeometryNodeGroup" and n.node_tree and n.node_tree.name in trees and "part" in n.inputs \
                    and not n.inputs["part"].is_linked:
                saved.append(("node", g, n.name, n.inputs["part"].default_value))
    return saved


def restore(saved):
    for kind, owner, name, val in saved:
        if kind == "mod":
            m = owner.modifiers[name]; set_input(m, "part", val)
        else:
            owner.nodes[name].inputs["part"].default_value = val


# ---------------------------------------------------------------- board part centres
def add_centers():
    saved = menu_users()
    ng = bpy.data.node_groups["board part"]
    N, L = ng.nodes, ng.links
    row = next(n for n in N if n.bl_idname == "GeometryNodeMenuSwitch")
    sp = next(n for n in N if n.bl_idname == "GeometryNodeSampleIndex" and n.data_type == "FLOAT_VECTOR")
    rad = next(n for n in N if n.bl_idname == "ShaderNodeMath" and n.operation == "RADIANS")
    go = next(n for n in N if n.bl_idname == "NodeGroupOutput")
    parts = sp.inputs["Geometry"].links[0].from_socket
    pos = sp.inputs["Value"].links[0].from_socket
    base = len(NAMES)
    for i, c in enumerate(CENTERS):
        row.enum_items.new(c)
        row.inputs[c].default_value = base + i
    x = 600
    centre = None
    for i, (c, members) in enumerate(CENTERS.items()):
        acc = None
        for j, m in enumerate(members):
            s = N.new("GeometryNodeSampleIndex"); s.data_type = "FLOAT_VECTOR"; s.domain = "POINT"
            s.location = (x, 400 - 120 * j - 500 * i); s.inputs["Index"].default_value = NAMES.index(m)
            L.new(parts, s.inputs["Geometry"]); L.new(pos, s.inputs["Value"])
            if acc is None:
                acc = s.outputs[0]
            else:
                a = N.new("ShaderNodeVectorMath"); a.operation = "ADD"; a.location = (x + 200, 400 - 120 * j - 500 * i)
                L.new(acc, a.inputs[0]); L.new(s.outputs[0], a.inputs[1]); acc = a.outputs[0]
        sc = N.new("ShaderNodeVectorMath"); sc.operation = "SCALE"; sc.label = c; sc.location = (x + 400, 300 - 500 * i)
        L.new(acc, sc.inputs[0]); sc.inputs["Scale"].default_value = 1.0 / len(members)
        if centre is None:
            centre = sc.outputs[0]
        else:   # row base -> dpad, base + 1 -> abxy
            cmp = N.new("FunctionNodeCompare"); cmp.data_type = "INT"; cmp.operation = "EQUAL"; cmp.location = (x + 400, -100)
            L.new(row.outputs[0], cmp.inputs[0]); cmp.inputs[1].default_value = base + 1
            sw = N.new("GeometryNodeSwitch"); sw.input_type = "VECTOR"; sw.location = (x + 600, 100); sw.label = "which centre"
            L.new(cmp.outputs[0], sw.inputs["Switch"]); L.new(centre, sw.inputs["False"]); L.new(sc.outputs[0], sw.inputs["True"])
            centre = sw.outputs[0]
    is_c = N.new("FunctionNodeCompare"); is_c.data_type = "INT"; is_c.operation = "GREATER_EQUAL"; is_c.location = (x + 600, -250)
    L.new(row.outputs[0], is_c.inputs[0]); is_c.inputs[1].default_value = base
    psw = N.new("GeometryNodeSwitch"); psw.input_type = "VECTOR"; psw.location = (x + 800, 100); psw.label = "part or centre"
    L.new(is_c.outputs[0], psw.inputs["Switch"]); L.new(sp.outputs[0], psw.inputs["False"]); L.new(centre, psw.inputs["True"])
    rsw = N.new("GeometryNodeSwitch"); rsw.input_type = "FLOAT"; rsw.location = (x + 800, -150); rsw.label = "centres: no rotation"
    L.new(is_c.outputs[0], rsw.inputs["Switch"]); L.new(rad.outputs[0], rsw.inputs["False"])
    L.new(psw.outputs[0], go.inputs["position"]); L.new(rsw.outputs[0], go.inputs["rotation"])
    go.location = (x + 1000, 0)
    restore(saved)
    print(f"  board part: + {', '.join(CENTERS)} ({len(saved)} menu values kept)")


def pivot_reader(ng, node):
    """Swap a `stick outputs` node for a Separate Bundle that reads only pivot height."""
    sb = ng.nodes.new("NodeSeparateBundle"); sb.location = node.location; sb.label = "pivot height"
    sb.bundle_items.new("FLOAT", "pivot height")
    ng.links.new(node.inputs["Bundle"].links[0].from_socket, sb.inputs[0])
    for l in list(node.outputs["pivot height"].links):
        ng.links.new(sb.outputs["pivot height"], l.to_socket)
    ng.nodes.remove(node)


def generic_pivot():
    for g in ("case top above pivot", "place stick on board"):
        ng = bpy.data.node_groups[g]
        n = next(n for n in ng.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name == "stick outputs")
        pivot_reader(ng, n)
    print("  case top above pivot / place stick on board read only pivot height")


# ---------------------------------------------------------------- D-pad stick
def add_bundle_param(constructor, name, stype, item_type, default, subtype=None, description=None):
    ng = bpy.data.node_groups[constructor]
    sock(ng, name, "INPUT", stype, subtype, default, description)
    cb = next(n for n in ng.nodes if n.bl_idname == "NodeCombineBundle")
    gi = next(n for n in ng.nodes if n.bl_idname == "NodeGroupInput")
    cb.bundle_items.new(item_type, name)
    ng.links.new(gi.outputs[name], cb.inputs[name])
    count = 0
    for g in bpy.data.node_groups:
        for n in g.nodes:
            if n.bl_idname == "GeometryNodeGroup" and n.node_tree == ng:
                n.inputs[name].default_value = default; count += 1
    print(f"  {constructor}: + {name} ({count} presets)")


def dpad_stick():
    add_bundle_param("dpad stick parameters", "pivot height", "NodeSocketFloat", "FLOAT", DPAD_PIVOT, "DISTANCE",
                     "Height of the D-pad stick's ball pivot above the board top. Every D-pad stick part is built around this point")
    ct = bpy.data.node_groups["case top above pivot"]
    for gname in ("dpad stick", "cap"):
        ng = bpy.data.node_groups[gname]
        sel = next(n for n in ng.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name == "selector")
        for old in top_face_nodes(ng):
            new = group_node(ng, ct, like=old, label="case top above pivot")
            ng.links.new(sel.outputs["selected bundle"], new.inputs["Bundle"])
            replace_output(ng, old, new.outputs["Z"])
            print(f"  {gname}: {TOP_FACE} -> case top above pivot")
    sb = bpy.data.node_groups["stem base"]
    sock(sb, "case top above pivot", "INPUT", "NodeSocketFloat", description="Case top Z in the D-pad stick's own frame (origin = ball pivot)")
    for old in top_face_nodes(sb):
        gi = sb.nodes.new("NodeGroupInput"); gi.location = old.location; gi.parent = old.parent
        replace_output(sb, old, gi.outputs["case top above pivot"])
    ds = bpy.data.node_groups["dpad stick"]
    sel = next(n for n in ds.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name == "selector")
    for n in [n for n in ds.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree == sb]:
        c = group_node(ds, ct, location=(n.location.x - 250, n.location.y - 200), label="case top above pivot")
        c.parent = n.parent
        ds.links.new(sel.outputs["selected bundle"], c.inputs["Bundle"])
        ds.links.new(c.outputs["Z"], n.inputs["case top above pivot"])
    print("  stem base: case top from input (fed by dpad stick)")
    place = bpy.data.node_groups["place stick on board"]
    for name in DPAD_OBJECTS:
        o = bpy.data.objects[name]
        check_at(o, (-49.0, -31.0, BOARD_TOP_Z + DPAD_PIVOT))
        o.location = (0, 0, 0)
        m = o.modifiers.new("place on board", "NODES"); m.node_group = place
        set_input(m, "stick", "dpad stick"); set_input(m, "part", "dpad_center")
        set_input(m, "use board rotation", False); set_input(m, "rotation", 0.0)
        print(f"  placed {name} on dpad_center")


def check_at(o, where, rot=(0, 0, 0)):
    if any(abs(a - b) > 1e-3 for a, b in zip(o.location, where)) or any(abs(a - b) > 1e-4 for a, b in zip(o.rotation_euler, rot)):
        raise SystemExit(f"{o.name}: expected at {where} {rot}, is at {tuple(o.location)} {tuple(o.rotation_euler)}")


# ---------------------------------------------------------------- capacitive plate
def capacitive():
    add_bundle_param("capacitive plate parameters", "plate rotation", "NodeSocketFloat", "FLOAT", math.radians(45), "ANGLE",
                     "Turn of the capacitive plate / knob around the ABXY centre")
    cth = bpy.data.node_groups["case top height"]
    for gname in ("plate base", "capacitive plate geometry", "stem"):
        ng = bpy.data.node_groups[gname]
        for old in top_face_nodes(ng):
            new = group_node(ng, cth, like=old, label="case top height")
            replace_output(ng, old, new.outputs["height"])
            print(f"  {gname}: {TOP_FACE} -> case top height")
    # plate base: ABXY cutters into the plate frame
    pb = bpy.data.node_groups["plate base"]
    ri = next(n for n in pb.nodes if n.bl_idname == "GeometryNodeRealizeInstances"
              and n.inputs[0].links and n.inputs[0].links[0].from_node.bl_idname == "GeometryNodeCollectionInfo")
    gi = next(n for n in pb.nodes if n.bl_idname == "NodeGroupInput")
    frame = plate_frame_inverse(pb, gi.outputs["Input"], (ri.location.x + 150, ri.location.y - 250))
    tg = pb.nodes.new("GeometryNodeTransform"); tg.inputs["Mode"].default_value = "Matrix"; tg.label = "into the plate frame"
    tg.location = (ri.location.x + 350, ri.location.y); tg.parent = ri.parent
    for l in list(ri.outputs[0].links):
        pb.links.new(tg.outputs[0], l.to_socket)
    pb.links.new(ri.outputs[0], tg.inputs["Geometry"]); pb.links.new(frame, tg.inputs["Transform"])
    print("  plate base: ABXY cutters moved into the plate frame")
    place = build_place_capacitive()
    for name in CAP_OBJECTS:
        o = bpy.data.objects[name]
        check_at(o, (49.0, -31.0, BOARD_TOP_Z), (0, 0, math.radians(45)))
        o.location = (0, 0, 0); o.rotation_euler = (0, 0, 0)
        m = o.modifiers.new("place on board", "NODES"); m.node_group = place
        print(f"  placed {name} on abxy_center")


def plate_rotation(ng, bundle_socket, location):
    sb = ng.nodes.new("NodeSeparateBundle"); sb.location = location; sb.label = "plate rotation"
    sb.bundle_items.new("FLOAT", "plate rotation")
    ng.links.new(bundle_socket, sb.inputs[0])
    return sb.outputs["plate rotation"]


def plate_frame_inverse(ng, bundle_socket, location):
    x, y = location
    rot = plate_rotation(ng, bundle_socket, (x - 400, y - 150))
    bp = group_node(ng, "board part", location=(x - 400, y), label="board part")
    bp.inputs["part"].default_value = "abxy_center"
    e = ng.nodes.new("ShaderNodeCombineXYZ"); e.location = (x - 200, y - 150)
    ng.links.new(rot, e.inputs["Z"])
    m = ng.nodes.new("FunctionNodeCombineTransform"); m.location = (x, y)
    ng.links.new(bp.outputs["position"], m.inputs["Translation"]); ng.links.new(e.outputs[0], m.inputs["Rotation"])
    inv = ng.nodes.new("FunctionNodeInvertMatrix"); inv.location = (x + 150, y)
    ng.links.new(m.outputs[0], inv.inputs[0])
    return inv.outputs[0]


def build_place_capacitive():
    ng = bpy.data.node_groups.new("place capacitive on board", "GeometryNodeTree")
    ng.description = "Last modifier of the capacitive plate / knob and its cutter: onto the ABXY centre, turned by `plate rotation`."
    ng.is_modifier = True
    sock(ng, "Geometry", "INPUT", "NodeSocketGeometry")
    sock(ng, "Geometry", "OUTPUT", "NodeSocketGeometry")
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-600, 0)
    go = N.new("NodeGroupOutput"); go.location = (400, 0)
    sel = group_node(ng, "selector", location=(-600, -200)); sel.inputs["part"].default_value = "abxy"
    rot = plate_rotation(ng, sel.outputs["selected bundle"], (-400, -200))
    p = group_node(ng, "place on board", location=(150, 0))
    p.inputs["part"].default_value = "abxy_center"; p.inputs["use board rotation"].default_value = False
    L.new(gi.outputs["Geometry"], p.inputs["Geometry"]); L.new(rot, p.inputs["rotation"])
    L.new(p.outputs[0], go.inputs["Geometry"])
    return ng


# ---------------------------------------------------------------- scroll wheel
def scroll(rows):
    foot = rows["misc3"]
    o = bpy.data.objects[SCROLL_OBJECTS[0]]
    axis = tuple(round(a - b, 4) for a, b in zip(o.location, foot))
    add_bundle_param("scroll parameters", "axis offset", "NodeSocketVector", "VECTOR", axis, "TRANSLATION",
                     "The scroll wheel's axis from its encoder footprint (board part misc3)")
    place = build_place_scrollwheel()
    for name in SCROLL_OBJECTS:
        ob = bpy.data.objects[name]
        turned = name in SCROLL_TURNED
        check_at(ob, tuple(a + b for a, b in zip(foot, axis)), (math.pi, 0, 0) if turned else (0, 0, 0))
        if turned:
            if ob.data.users > 1 or ob.data.shape_keys:
                raise SystemExit(f"{name}: mesh is shared or has shape keys")
            ob.data.transform(Matrix.Rotation(math.pi, 4, "X"))
            ob.data.update()
        ob.location = (0, 0, 0); ob.rotation_euler = (0, 0, 0)
        m = ob.modifiers.new("place on board", "NODES"); m.node_group = place
        print(f"  placed {name} on misc3" + (" (turn moved into the mesh)" if turned else ""))


def build_place_scrollwheel():
    ng = bpy.data.node_groups.new("place scrollwheel on board", "GeometryNodeTree")
    ng.description = "Last modifier of the scroll wheel parts: onto the encoder (misc3), the wheel axis at `axis offset` from it."
    ng.is_modifier = True
    sock(ng, "Geometry", "INPUT", "NodeSocketGeometry")
    sock(ng, "Geometry", "OUTPUT", "NodeSocketGeometry")
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-600, 0)
    go = N.new("NodeGroupOutput"); go.location = (400, 0)
    sel = group_node(ng, "selector", location=(-600, -200)); sel.inputs["part"].default_value = "scrollwheel"
    sb = N.new("NodeSeparateBundle"); sb.location = (-400, -200); sb.label = "axis offset"
    sb.bundle_items.new("VECTOR", "axis offset")
    L.new(sel.outputs["selected bundle"], sb.inputs[0])
    p = group_node(ng, "place on board", location=(150, 0))
    p.inputs["part"].default_value = "misc3"; p.inputs["use board rotation"].default_value = False
    L.new(gi.outputs["Geometry"], p.inputs["Geometry"]); L.new(sb.outputs["axis offset"], p.inputs["offset"])
    L.new(p.outputs[0], go.inputs["Geometry"])
    return ng


def main(path=None):
    if path:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    rows = board_rows()
    add_centers()
    generic_pivot()
    dpad_stick()
    capacitive()
    scroll(rows)
    if path:
        bpy.ops.wm.save_mainfile(filepath=path)
        print("saved", path)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0] if argv and argv[0].endswith(".blend") else None)
