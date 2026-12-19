"""Let the pcb cutout use the board's own outline from the board file (opt-in).

Run once on Grip.blend, after the other board scripts:
    python scripts/board/board_outline.py blender/Grip.blend

What it changes:
- `board alpakka` also reads `//boards/alpakka_outline.csv` (kicad_board.py) and
  hands it on as `outline`: one cyclic curve per loop (0 = the board's edge,
  1, 2, ... = cut-outs inside it), at the board top. `board outputs` gets it.
- `pcb` gets `mirror` (on): off skips MirrorX, for a profile that is already
  the whole outline.
- `GripX pcb` (the `extrude pcb` modifier on `pcb cutout`) gets `board outline`
  (off). Off: the object's own hand-drawn half profile, mirrored, exactly as
  before. On: the board's edge (loop 0) instead, not mirrored.
"""
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from place_clusters_on_board import sock  # noqa: E402

OUTLINE_FILE = "//boards/alpakka_outline.csv"


def add_outline_record():
    ng = bpy.data.node_groups["board alpakka"]
    N, L = ng.nodes, ng.links
    if "outline file" in N:
        return
    top, edge = N["board top Z"], N["board top edge Y"]
    cb = next(n for n in N if n.bl_idname == "NodeCombineBundle")

    def attr(name, y, t="FLOAT"):
        a = N.new("GeometryNodeInputNamedAttribute"); a.data_type = t; a.inputs["Name"].default_value = name
        a.location = (-800, y)
        return a.outputs["Attribute"]

    f = N.new("GeometryNodeImportCSV"); f.name = f.label = "outline file"; f.location = (-800, -1100)
    f.inputs["Path"].default_value = OUTLINE_FILE
    m = N.new("ShaderNodeMath"); m.location = (-600, -1450)
    L.new(attr("y", -1450), m.inputs[0]); L.new(edge.outputs[0], m.inputs[1])
    c = N.new("ShaderNodeCombineXYZ"); c.location = (-400, -1300)
    L.new(attr("x", -1300), c.inputs["X"]); L.new(m.outputs[0], c.inputs["Y"]); L.new(top.outputs[0], c.inputs["Z"])
    sp = N.new("GeometryNodeSetPosition"); sp.location = (-200, -1100)
    L.new(f.outputs[0], sp.inputs["Geometry"]); L.new(c.outputs[0], sp.inputs["Position"])
    loop = N.new("ShaderNodeMath"); loop.operation = "ROUND"; loop.location = (-400, -1600); loop.label = "loop"
    L.new(attr("loop", -1600), loop.inputs[0])
    idx = N.new("GeometryNodeInputIndex"); idx.location = (-400, -1750)
    p2c = N.new("GeometryNodePointsToCurves"); p2c.location = (0, -1100); p2c.label = "one curve per loop, in file order"
    L.new(sp.outputs[0], p2c.inputs["Points"]); L.new(loop.outputs[0], p2c.inputs["Curve Group ID"])
    L.new(idx.outputs[0], p2c.inputs["Weight"])
    cyc = N.new("GeometryNodeSetSplineCyclic"); cyc.location = (200, -1100)
    cyc.inputs["Cyclic"].default_value = True
    L.new(p2c.outputs[0], cyc.inputs["Geometry"])
    cb.bundle_items.new("GEOMETRY", "outline")
    L.new(cyc.outputs[0], cb.inputs["outline"])

    out = bpy.data.node_groups["board outputs"]
    sock(out, "outline", "OUTPUT", "NodeSocketGeometry")
    sb = next(n for n in out.nodes if n.bl_idname == "NodeSeparateBundle")
    sb.bundle_items.new("GEOMETRY", "outline")
    go = next(n for n in out.nodes if n.bl_idname == "NodeGroupOutput")
    out.links.new(sb.outputs["outline"], go.inputs["outline"])


def add_mirror_switch():
    ng = bpy.data.node_groups["pcb"]
    N, L = ng.nodes, ng.links
    if "mirror" in [i.name for i in ng.interface.items_tree]:
        return
    sock(ng, "mirror", "INPUT", "NodeSocketBool", default=True,
         description="Mirror the profile across X 0 (a half profile); off for a profile that is the whole outline")
    mx = N["MirrorX"]
    src = mx.inputs["Input"].links[0].from_socket
    gi = N.new("NodeGroupInput"); gi.location = (mx.location.x, mx.location.y + 250); gi.parent = mx.parent
    sw = N.new("GeometryNodeSwitch"); sw.input_type = "GEOMETRY"; sw.label = "mirror"; sw.parent = mx.parent
    sw.location = (mx.location.x + 180, mx.location.y + 150)
    for l in list(mx.outputs[0].links):
        to = l.to_socket; L.remove(l); L.new(sw.outputs[0], to)
    L.new(gi.outputs["mirror"], sw.inputs["Switch"]); L.new(src, sw.inputs["False"]); L.new(mx.outputs[0], sw.inputs["True"])


def add_outline_switch():
    ng = bpy.data.node_groups["GripX pcb"]
    N, L = ng.nodes, ng.links
    if "board outline" in [i.name for i in ng.interface.items_tree]:
        return
    sock(ng, "board outline", "INPUT", "NodeSocketBool", default=False,
         description="Use the board file's outline (whole, not mirrored) instead of this object's hand-drawn half profile")
    gi = next(n for n in N if n.bl_idname == "NodeGroupInput")
    pcb = next(n for n in N if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name == "pcb")
    x, y = pcb.location.x, pcb.location.y
    board = N.new("GeometryNodeGroup"); board.node_tree = bpy.data.node_groups["board"]; board.location = (x - 900, y - 300)
    bo = N.new("GeometryNodeGroup"); bo.node_tree = bpy.data.node_groups["board outputs"]; bo.location = (x - 700, y - 300)
    L.new(board.outputs[0], bo.inputs[0])
    la = N.new("GeometryNodeInputNamedAttribute"); la.data_type = "FLOAT"; la.inputs["Name"].default_value = "loop"
    la.location = (x - 700, y - 550)
    ne = N.new("FunctionNodeCompare"); ne.data_type = "FLOAT"; ne.operation = "GREATER_THAN"; ne.location = (x - 500, y - 500)
    L.new(la.outputs["Attribute"], ne.inputs[0]); ne.inputs[1].default_value = 0.5
    dl = N.new("GeometryNodeDeleteGeometry"); dl.domain = "CURVE"; dl.location = (x - 500, y - 300); dl.label = "edge only (loop 0)"
    L.new(bo.outputs["outline"], dl.inputs["Geometry"]); L.new(ne.outputs[0], dl.inputs["Selection"])
    rv = N.new("GeometryNodeReverseCurve"); rv.location = (x - 400, y - 450)
    rv.label = "clockwise, like the hand profile"   # `pcb` offsets to the profile's right
    L.new(dl.outputs[0], rv.inputs["Curve"])
    c2m = N.new("GeometryNodeCurveToMesh"); c2m.location = (x - 300, y - 300)
    L.new(rv.outputs[0], c2m.inputs["Curve"])
    sw = N.new("GeometryNodeSwitch"); sw.input_type = "GEOMETRY"; sw.location = (x - 150, y - 100); sw.label = "board outline"
    L.new(gi.outputs["board outline"], sw.inputs["Switch"])
    L.new(pcb.inputs["Geometry"].links[0].from_socket, sw.inputs["False"]); L.new(c2m.outputs[0], sw.inputs["True"])
    L.new(sw.outputs[0], pcb.inputs["Geometry"])
    nt = N.new("FunctionNodeBooleanMath"); nt.operation = "NOT"; nt.location = (x - 150, y - 300)
    L.new(gi.outputs["board outline"], nt.inputs[0]); L.new(nt.outputs[0], pcb.inputs["mirror"])


def main(path=None):
    if path:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    add_outline_record()
    add_mirror_switch()
    add_outline_switch()
    if path:
        bpy.ops.wm.save_mainfile(filepath=path)
        print("saved", path)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0] if argv and argv[0].endswith(".blend") else None)
