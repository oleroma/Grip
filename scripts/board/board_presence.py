"""Leave out what a board does not have.

Run once on Grip.blend, after the other board scripts:
    python scripts/board/board_presence.py blender/Grip.blend

- `board part` also outputs `present` (the board file's `present` column; the
  computed centres are always present). `place on board` gives no geometry for
  a part the board does not have, so that part and its cutters drop out of
  every boolean on their own.
- New group `only on board` (modifier): Geometry + `board` menu; passes the
  geometry only while global parameters' `board` is that board. The fixed
  Alpakka cutters SMD, SMD.001 and JST-2P (B) get it, set to alpakka. LED does
  not yet: `top face` builds its SDF from LED together with the select and home
  cutouts, and without LED that SDF breaks (a large hole on OSUMGP).
"""
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from add_board_osumgp import BOARDS  # noqa: E402
from place_clusters_on_board import set_input, sock  # noqa: E402

ALPAKKA_ONLY = ["SMD", "SMD.001", "JST-2P (B)"]


def part_present():
    ng = bpy.data.node_groups["board part"]
    N, L = ng.nodes, ng.links
    if "present" in [i.name for i in ng.interface.items_tree]:
        return
    sock(ng, "present", "OUTPUT", "NodeSocketBool")
    row = next(n for n in N if n.bl_idname == "GeometryNodeMenuSwitch")
    parts = next(n for n in N if n.bl_idname == "GeometryNodeSampleIndex").inputs["Geometry"].links[0].from_socket
    is_c = next(n for n in N if n.label == "part or centre").inputs["Switch"].links[0].from_socket
    go = next(n for n in N if n.bl_idname == "NodeGroupOutput")
    a = N.new("GeometryNodeInputNamedAttribute"); a.data_type = "FLOAT"; a.inputs["Name"].default_value = "present"
    a.location = (0, -700)
    s = N.new("GeometryNodeSampleIndex"); s.data_type = "FLOAT"; s.domain = "POINT"; s.location = (200, -700)
    L.new(parts, s.inputs["Geometry"]); L.new(a.outputs["Attribute"], s.inputs["Value"]); L.new(row.outputs[0], s.inputs["Index"])
    c = N.new("FunctionNodeCompare"); c.data_type = "FLOAT"; c.operation = "GREATER_THAN"; c.location = (400, -700)
    L.new(s.outputs[0], c.inputs[0]); c.inputs[1].default_value = 0.5
    sw = N.new("GeometryNodeSwitch"); sw.input_type = "BOOLEAN"; sw.label = "centres are always present"; sw.location = (600, -700)
    L.new(is_c, sw.inputs["Switch"]); L.new(c.outputs[0], sw.inputs["False"]); sw.inputs["True"].default_value = True
    L.new(sw.outputs[0], go.inputs["present"])


def place_present():
    ng = bpy.data.node_groups["place on board"]
    N, L = ng.nodes, ng.links
    if any(n.label == "board has the part" for n in N):
        return
    bp = next(n for n in N if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name == "board part")
    go = next(n for n in N if n.bl_idname == "NodeGroupOutput")
    src = go.inputs["Geometry"].links[0].from_socket
    sw = N.new("GeometryNodeSwitch"); sw.input_type = "GEOMETRY"; sw.label = "board has the part"
    sw.location = (go.location.x, go.location.y); go.location.x += 200
    L.new(bp.outputs["present"], sw.inputs["Switch"]); L.new(src, sw.inputs["True"])
    L.new(sw.outputs[0], go.inputs["Geometry"])


def only_on_board():
    ng = bpy.data.node_groups.get("only on board")
    if ng:
        return ng
    ng = bpy.data.node_groups.new("only on board", "GeometryNodeTree")
    ng.is_modifier = True
    sock(ng, "Geometry", "OUTPUT", "NodeSocketGeometry")
    sock(ng, "Geometry", "INPUT", "NodeSocketGeometry")
    sock(ng, "board", "INPUT", "NodeSocketMenu", description="Keep this geometry only on this board (global parameters' board)")
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-600, 0)
    go = N.new("NodeGroupOutput"); go.location = (400, 0)
    ms = N.new("GeometryNodeMenuSwitch"); ms.data_type = "INT"; ms.location = (-400, -150)
    ms.enum_items.clear()
    for k, b in enumerate(BOARDS):
        ms.enum_items.new(b); ms.inputs[b].default_value = k
    L.new(gi.outputs["board"], ms.inputs["Menu"])
    glob = N.new("GeometryNodeGroup"); glob.node_tree = bpy.data.node_groups["global outputs"]; glob.location = (-400, -350)
    eq = N.new("FunctionNodeCompare"); eq.data_type = "INT"; eq.operation = "EQUAL"; eq.location = (-150, -200)
    L.new(ms.outputs[0], eq.inputs[0]); L.new(glob.outputs["board index"], eq.inputs[1])
    sw = N.new("GeometryNodeSwitch"); sw.input_type = "GEOMETRY"; sw.location = (150, 0)
    L.new(eq.outputs[0], sw.inputs["Switch"]); L.new(gi.outputs["Geometry"], sw.inputs["True"])
    L.new(sw.outputs[0], go.inputs["Geometry"])
    return ng


def tag_alpakka_cutters(ng):
    for name in ALPAKKA_ONLY:
        o = bpy.data.objects[name]
        if any(m.type == "NODES" and m.node_group == ng for m in o.modifiers):
            continue
        m = o.modifiers.new("only on board", "NODES"); m.node_group = ng
        set_input(m, "board", "alpakka")


def main(path=None):
    if path:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    part_present()
    place_present()
    tag_alpakka_cutters(only_on_board())
    if path:
        bpy.ops.wm.save_mainfile(filepath=path)
        print("saved", path)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0] if argv and argv[0].endswith(".blend") else None)
