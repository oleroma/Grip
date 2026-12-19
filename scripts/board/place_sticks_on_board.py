"""Place the sticks by nodes: origins at 0,0,0, built around the stick module's tilt pivot.

Run once on Grip.blend, after place_buttons_on_board.py:
    python scripts/board/place_sticks_on_board.py blender/Grip.blend

The stick groups build every stick part around the module's tilt pivot (the old
object origin, 5.2 mm above the board top). What it changes:
- `advanced stick parameters` gets `pivot height` (tilt pivot above the board
  top, 5.2), and `stick outputs` returns it.
- `case top above pivot` (new): case top height minus pivot height, so the case
  top in the stick's own frame. It replaces `basemesh top face position` in
  stick hole, stick base, stick_math, convex top, top and stick top Z, and the
  basemesh max Z in the two cutout adjustment groups. Those used to get the same
  number from the object sitting at the pivot.
- stick hole, stick base and stick_math have no stick bundle, so they get a
  `case top above pivot` input that the `stick` group fills.
- `place on board` gets `offset` (in the part's own frame, before turning).
- `place stick on board` (new, modifier): `place on board` lifted by the stick's
  pivot height (from its stick parameters, `stick` menu).

Then StickL, StickR, their holes and fixed cutouts get origins at 0,0,0 and a
`place stick on board` modifier. The stick frame is turned with the footprint
(`use board rotation`): `rotation` is how far the old stick frame sits from the
footprint (left module 180 deg, right 90 deg on Alpakka), so nothing moves today
and a turned module on another board turns its stick parts too.
"""
import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from place_buttons_on_board import BOARD_FILE, BOARD_TOP_EDGE_Y, BOARD_TOP_Z, NAMES  # noqa: E402

PIVOT_HEIGHT = 5.2
GROUPS_WITH_BUNDLE = ["convex top", "top", "stick top Z"]
GROUPS_WITHOUT_BUNDLE = ["stick hole", "stick base", "stick_math"]
CUTOUT_ADJUST = ["cutout adjustment to hole radius L", "cutout adjustment to hole radius R"]
# object -> (stick parameters, board part)
STICK_OBJECTS = {
    "StickL": ("stick L", "left_stick"),
    "StickL hole": ("stick L", "left_stick"),
    "StickL cutout": ("stick L", "left_stick"),
    "StickL cutout flat": ("stick L", "left_stick"),
    "StickR": ("stick R", "right_stick"),
    "Stick R hole": ("stick R", "right_stick"),
    "Stick R cutout": ("stick R", "right_stick"),
    "Stick R cutout flat": ("stick R", "right_stick"),
    "Stick R cutout appendix": ("stick R", "right_stick"),
}
CASE_TOP = "case top above pivot"
TOP_FACE = "basemesh top face position"


def sock(ng, name, in_out, stype, subtype=None, default=None, description=None):
    s = ng.interface.new_socket(name, in_out=in_out, socket_type=stype)
    if subtype:
        s.subtype = subtype
    if default is not None:
        s.default_value = default
    if description:
        s.description = description
    return s


def group_node(ng, tree, like=None, location=None):
    n = ng.nodes.new("GeometryNodeGroup"); n.node_tree = tree
    if like is not None:
        n.location = like.location; n.parent = like.parent
    elif location:
        n.location = location
    return n


def add_pivot_parameter():
    adv = bpy.data.node_groups["advanced stick parameters"]
    if "pivot height" in [i.name for i in adv.interface.items_tree]:
        raise SystemExit("advanced stick parameters already has pivot height: script already ran?")
    sock(adv, "pivot height", "INPUT", "NodeSocketFloat", "DISTANCE", PIVOT_HEIGHT,
         "Height of the stick module's tilt pivot above the board top. Every stick part is built around this point")
    cb = next(n for n in adv.nodes if n.bl_idname == "NodeCombineBundle")
    gi = next(n for n in adv.nodes if n.bl_idname == "NodeGroupInput")
    cb.bundle_items.new("FLOAT", "pivot height")
    adv.links.new(gi.outputs["pivot height"], cb.inputs["pivot height"])
    for g in bpy.data.node_groups:   # existing presets take the default
        for n in g.nodes:
            if n.bl_idname == "GeometryNodeGroup" and n.node_tree == adv:
                n.inputs["pivot height"].default_value = PIVOT_HEIGHT
    so = bpy.data.node_groups["stick outputs"]
    sock(so, "pivot height", "OUTPUT", "NodeSocketFloat")
    sb = next(n for n in so.nodes if n.bl_idname == "NodeSeparateBundle")
    go = next(n for n in so.nodes if n.bl_idname == "NodeGroupOutput")
    sb.bundle_items.new("FLOAT", "pivot height")
    so.links.new(sb.outputs["pivot height"], go.inputs["pivot height"])


def build_case_top_above_pivot():
    ng = bpy.data.node_groups.new(CASE_TOP, "GeometryNodeTree")
    ng.description = "Case top Z in the stick's own frame (origin = the module's tilt pivot): case top height minus pivot height."
    sock(ng, "Bundle", "INPUT", "NodeSocketBundle")
    sock(ng, "Z", "OUTPUT", "NodeSocketFloat")
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-400, -100)
    go = N.new("NodeGroupOutput"); go.location = (300, 0)
    cth = group_node(ng, bpy.data.node_groups["case top height"], location=(-200, 100))
    so = group_node(ng, bpy.data.node_groups["stick outputs"], location=(-200, -100))
    L.new(gi.outputs["Bundle"], so.inputs["Bundle"])
    sub = N.new("ShaderNodeMath"); sub.operation = "SUBTRACT"; sub.location = (100, 0)
    L.new(cth.outputs["height"], sub.inputs[0]); L.new(so.outputs["pivot height"], sub.inputs[1])
    L.new(sub.outputs[0], go.inputs["Z"])
    return ng


def replace_node(ng, old, new_out):
    targets = [l.to_socket for l in old.outputs[0].links]
    ng.nodes.remove(old)
    for t in targets:
        ng.links.new(new_out, t)
    return len(targets)


def bundle_input(ng):
    gi = ng.nodes.new("NodeGroupInput")
    return gi, gi.outputs["Bundle"]


def swap_in_bundle_groups(case_top):
    for gname in GROUPS_WITH_BUNDLE:
        ng = bpy.data.node_groups[gname]
        for old in [n for n in ng.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree and n.node_tree.name == TOP_FACE]:
            new = group_node(ng, case_top, like=old); new.label = CASE_TOP
            gi, b = bundle_input(ng); gi.location = (old.location.x - 200, old.location.y); gi.parent = old.parent
            ng.links.new(b, new.inputs["Bundle"])
            print(f"  {gname}: {TOP_FACE} -> {CASE_TOP} ({replace_node(ng, old, new.outputs['Z'])} links)")


def swap_in_cutout_adjust(case_top):
    for gname in CUTOUT_ADJUST:
        ng = bpy.data.node_groups[gname]
        stat = next(n for n in ng.nodes if n.bl_idname == "GeometryNodeAttributeStatistic")
        bm = stat.inputs["Geometry"].links[0].from_node
        so = next(n for n in ng.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name == "stick outputs")
        bundle_src = so.inputs["Bundle"].links[0].from_socket
        new = group_node(ng, case_top, like=stat); new.label = CASE_TOP
        ng.links.new(bundle_src, new.inputs["Bundle"])
        targets = [l.to_socket for l in stat.outputs["Max"].links]
        pos_nodes = [stat.inputs["Attribute"].links[0].from_node]
        pos_nodes += [s.links[0].from_node for s in pos_nodes[0].inputs if s.is_linked]
        for t in targets:
            ng.links.new(new.outputs["Z"], t)
        # basemesh variant max Z was only read here; remove the reader if nothing else uses it
        for n in [stat, bm] + pos_nodes:
            if all(not s.is_linked for s in n.outputs):
                ng.nodes.remove(n)
        print(f"  {gname}: basemesh max Z -> {CASE_TOP} ({len(targets)} links)")


def swap_in_plain_groups():
    """stick hole, stick base, stick_math: take the case top as an input."""
    for gname in GROUPS_WITHOUT_BUNDLE:
        ng = bpy.data.node_groups[gname]
        sock(ng, CASE_TOP, "INPUT", "NodeSocketFloat",
             description="Case top Z in the stick's own frame (origin = tilt pivot)")
        for old in [n for n in ng.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree and n.node_tree.name == TOP_FACE]:
            gi = ng.nodes.new("NodeGroupInput"); gi.location = old.location; gi.parent = old.parent
            print(f"  {gname}: {TOP_FACE} -> input ({replace_node(ng, old, gi.outputs[CASE_TOP])} links)")
    base = bpy.data.node_groups["stick base"]
    sm = next(n for n in base.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name == "stick_math")
    gi = base.nodes.new("NodeGroupInput"); gi.location = (sm.location.x - 200, sm.location.y - 150); gi.parent = sm.parent
    base.links.new(gi.outputs[CASE_TOP], sm.inputs[CASE_TOP])


def feed_stick_group(case_top):
    ng = bpy.data.node_groups["stick"]
    for child in ("stick hole", "stick base"):
        n = next(n for n in ng.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name == child)
        ct = group_node(ng, case_top, location=(n.location.x - 250, n.location.y - 250)); ct.parent = n.parent
        ct.label = CASE_TOP
        gi = ng.nodes.new("NodeGroupInput")
        ng.links.new(gi.outputs["stick bundle"], ct.inputs["Bundle"])
        gi.location = (ct.location.x - 200, ct.location.y); gi.parent = n.parent
        ng.links.new(ct.outputs["Z"], n.inputs[CASE_TOP])


def add_offset_to_place_on_board():
    ng = bpy.data.node_groups["place on board"]
    sock(ng, "offset", "INPUT", "NodeSocketVector", "TRANSLATION", (0.0, 0.0, 0.0),
         "Where the part sits from its footprint, in the part's own frame (before turning)")
    gi = next(n for n in ng.nodes if n.bl_idname == "NodeGroupInput")
    tg = next(n for n in ng.nodes if n.bl_idname == "GeometryNodeTransform")
    pre = ng.nodes.new("GeometryNodeTransform"); pre.location = (tg.location.x - 200, tg.location.y + 200)
    pre.label = "offset"
    src = tg.inputs["Geometry"].links[0].from_socket
    ng.links.new(src, pre.inputs["Geometry"]); ng.links.new(gi.outputs["offset"], pre.inputs["Translation"])
    ng.links.new(pre.outputs[0], tg.inputs["Geometry"])


def build_place_stick_on_board():
    place = bpy.data.node_groups["place on board"]
    ng = bpy.data.node_groups.new("place stick on board", "GeometryNodeTree")
    ng.description = ("Last modifier of a stick part. Stick parts are built around the module's tilt pivot; "
                      "this is `place on board` lifted by that stick's pivot height.")
    ng.is_modifier = True
    sock(ng, "Geometry", "INPUT", "NodeSocketGeometry")
    sock(ng, "stick", "INPUT", "NodeSocketMenu")
    sock(ng, "part", "INPUT", "NodeSocketMenu")
    sock(ng, "rotation", "INPUT", "NodeSocketFloat", "ANGLE", 0.0)
    sock(ng, "use board rotation", "INPUT", "NodeSocketBool", default=True)
    sock(ng, "offset", "INPUT", "NodeSocketVector", "TRANSLATION", (0.0, 0.0, 0.0))
    sock(ng, "Geometry", "OUTPUT", "NodeSocketGeometry")
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-700, 0)
    go = N.new("NodeGroupOutput"); go.location = (500, 0)
    sel = group_node(ng, bpy.data.node_groups["selector"], location=(-450, -250))
    L.new(gi.outputs["stick"], sel.inputs["part"])
    so = group_node(ng, bpy.data.node_groups["stick outputs"], location=(-250, -250))
    L.new(sel.outputs["selected bundle"], so.inputs["Bundle"])
    lift = N.new("ShaderNodeCombineXYZ"); lift.location = (-50, -250); lift.label = "pivot"
    L.new(so.outputs["pivot height"], lift.inputs["Z"])
    add = N.new("ShaderNodeVectorMath"); add.operation = "ADD"; add.location = (120, -150)
    L.new(gi.outputs["offset"], add.inputs[0]); L.new(lift.outputs[0], add.inputs[1])
    p = group_node(ng, place, location=(300, 0))
    L.new(gi.outputs["Geometry"], p.inputs["Geometry"])
    for name in ("part", "rotation", "use board rotation"):
        L.new(gi.outputs[name], p.inputs[name])
    L.new(add.outputs[0], p.inputs["offset"])
    L.new(p.outputs[0], go.inputs["Geometry"])
    return ng


def set_input(mod, name, value):
    ng = mod.node_group
    ident = next(i.identifier for i in ng.interface.items_tree if getattr(i, "in_out", None) == "INPUT" and i.name == name)
    getattr(mod.properties.inputs, ident).value = value


def board_part(name):
    """Grip XY and footprint rotation (deg) of a board part, from the board CSV."""
    import csv
    rows = list(csv.DictReader(open(bpy.path.abspath(BOARD_FILE), newline="")))
    r = rows[NAMES.index(name)]
    return float(r["x"]), float(r["y"]) + BOARD_TOP_EDGE_Y, float(r["rot"])


def place_objects(place_stick):
    for oname, (stick, part) in STICK_OBJECTS.items():
        o = bpy.data.objects[oname]
        x, y, rot = board_part(part)
        if any(abs(a) > 1e-6 for a in o.rotation_euler) or abs(o.location.z - BOARD_TOP_Z - PIVOT_HEIGHT) > 1e-4:
            raise SystemExit(f"{oname}: unexpected transform {tuple(o.location)} {tuple(o.rotation_euler)}")
        # parts sit exactly on the KiCad footprint; `offset` stays 0 and is only for
        # fixing a soldering or print discrepancy
        off = (0.0, 0.0, 0.0)
        moved = math.hypot(o.location.x - x, o.location.y - y)
        if moved > 1e-4:
            print(f"  {oname}: was {moved:.3f} mm off its footprint, now on it")
        o.location = (0, 0, 0)
        mod = o.modifiers.new("place on board", "NODES"); mod.node_group = place_stick
        set_input(mod, "stick", stick)
        set_input(mod, "part", part)
        set_input(mod, "rotation", math.radians(-rot))
        set_input(mod, "use board rotation", True)
        set_input(mod, "offset", off)
        print(f"  placed {oname}: {part}, rotation {-rot:g} deg, offset {off}")


def main(path=None):
    if path:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    add_pivot_parameter()
    case_top = build_case_top_above_pivot()
    swap_in_bundle_groups(case_top)
    swap_in_cutout_adjust(case_top)
    swap_in_plain_groups()
    feed_stick_group(case_top)
    add_offset_to_place_on_board()
    place_objects(build_place_stick_on_board())
    if path:
        bpy.ops.wm.save_mainfile(filepath=path)
        print("saved", path)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0] if argv and argv[0].endswith(".blend") else None)
