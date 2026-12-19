"""Cut room for the board's SMDs from cutter boxes the KiCad tool writes, and add the usb row.

Run once on Grip.blend, after the other place_*_on_board.py scripts:
    python scripts/board/place_smds_on_board.py blender/Grip.blend

What it changes:
- `board part` gets `usb` (board CSV row 28, right after the triggers); the
  `dpad_center` / `abxy_center` spots move to 29 / 30.
- `board alpakka` also reads `//boards/alpakka_smds.csv` (one point per part
  marked `cutout`, with rot, width, length, height, margin) and hands it on as
  `smds`; `board outputs` gets that output.
- `smd cutouts` builds one box per point: footprint size grown by the margin on
  each side, from 1 mm under the board top to height + clearance above it,
  turned like the part. Inputs: `smd height` (parts with no height of their
  own), `smd margin` (parts with no margin of their own), `smd clearance`
  (extra room above every part). The LED light cutter stays a hand mesh in the
  `smd cutouts` collection; the SMD, SMD.001 and JST-2P (B) meshes go.
"""
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from place_clusters_on_board import menu_users, restore, sock  # noqa: E402

SMD_FILE = "//boards/alpakka_smds.csv"
USB_ROW = 28
OLD_CUTTERS = ["SMD", "SMD.001", "JST-2P (B)"]
DEFAULTS = {"smd height": 3.0, "smd margin": 1.0, "smd clearance": 0.0}
BELOW_TOP = 1.0   # cutters start this far under the board top


def add_usb():
    ng = bpy.data.node_groups["board part"]
    row = next(n for n in ng.nodes if n.bl_idname == "GeometryNodeMenuSwitch")
    if "usb" in [i.name for i in row.enum_items]:
        return
    saved = menu_users()
    for c in ("dpad_center", "abxy_center"):
        row.inputs[c].default_value += 1
    for n in ng.nodes:   # the centre tests: row >= 28 (is a centre), row == 29 (abxy)
        if n.bl_idname == "FunctionNodeCompare" and n.data_type == "INT" and not n.inputs[1].is_linked \
                and n.inputs[1].default_value in (USB_ROW, USB_ROW + 1):
            n.inputs[1].default_value += 1
    row.enum_items.new("usb")
    row.inputs["usb"].default_value = USB_ROW
    row.enum_items.move(len(row.enum_items) - 1, USB_ROW)
    restore(saved)


def add_smd_record():
    ng = bpy.data.node_groups["board alpakka"]
    N, L = ng.nodes, ng.links
    if "smd file" in N:
        return
    top, edge = N["board top Z"], N["board top edge Y"]
    cb = next(n for n in N if n.bl_idname == "NodeCombineBundle")
    f = N.new("GeometryNodeImportCSV"); f.name = f.label = "smd file"; f.location = (-800, -500)
    f.inputs["Path"].default_value = SMD_FILE
    ax = N.new("GeometryNodeInputNamedAttribute"); ax.data_type = "FLOAT"; ax.inputs["Name"].default_value = "x"; ax.location = (-800, -700)
    ay = N.new("GeometryNodeInputNamedAttribute"); ay.data_type = "FLOAT"; ay.inputs["Name"].default_value = "y"; ay.location = (-800, -850)
    m = N.new("ShaderNodeMath"); m.location = (-600, -850)
    L.new(ay.outputs["Attribute"], m.inputs[0]); L.new(edge.outputs[0], m.inputs[1])
    c = N.new("ShaderNodeCombineXYZ"); c.location = (-400, -700)
    L.new(ax.outputs["Attribute"], c.inputs["X"]); L.new(m.outputs[0], c.inputs["Y"]); L.new(top.outputs[0], c.inputs["Z"])
    sp = N.new("GeometryNodeSetPosition"); sp.location = (-200, -500)
    L.new(f.outputs[0], sp.inputs["Geometry"]); L.new(c.outputs[0], sp.inputs["Position"])
    cb.bundle_items.new("GEOMETRY", "smds")
    L.new(sp.outputs[0], cb.inputs["smds"])

    out = bpy.data.node_groups["board outputs"]
    sock(out, "smds", "OUTPUT", "NodeSocketGeometry")
    sb = next(n for n in out.nodes if n.bl_idname == "NodeSeparateBundle")
    sb.bundle_items.new("GEOMETRY", "smds")
    go = next(n for n in out.nodes if n.bl_idname == "NodeGroupOutput")
    out.links.new(sb.outputs["smds"], go.inputs["smds"])


def build_cutters():
    ng = bpy.data.node_groups["smd cutouts"]
    N, L = ng.nodes, ng.links
    if "smd height" in [i.name for i in ng.interface.items_tree]:
        return
    tips = {"smd height": "Height above the board top of SMDs whose board file gives none",
            "smd margin": "Room around each SMD's footprint, on every side, when the board file gives none",
            "smd clearance": "Extra room above every SMD"}
    for k, v in DEFAULTS.items():
        s = sock(ng, k, "INPUT", "NodeSocketFloat", subtype="DISTANCE", default=v, description=tips[k]); s.min_value = 0.0
    gi = next((n for n in N if n.bl_idname == "NodeGroupInput"), None) or N.new("NodeGroupInput")
    gi.location = (-1400, -400)
    go = next(n for n in N if n.bl_idname == "NodeGroupOutput")
    old = next(l.from_socket for l in L if l.to_node == go)

    def node(t, x, y, **kw):
        n = N.new(t); n.location = (x, y)
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def attr(name, y):
        a = node("GeometryNodeInputNamedAttribute", -1400, y, data_type="FLOAT"); a.inputs["Name"].default_value = name
        return a.outputs["Attribute"]

    def math(op, a, b, x, y):
        m = node("ShaderNodeMath", x, y, operation=op)
        for i, v in enumerate((a, b)):
            if isinstance(v, (int, float)):
                m.inputs[i].default_value = v
            else:
                L.new(v, m.inputs[i])
        return m.outputs[0]

    def own_or(value, default, test, x, y, label):
        """The part's own value when it has one (height > 0, margin >= 0), else the default."""
        cmp = node("FunctionNodeCompare", x, y, data_type="FLOAT", operation=test)
        L.new(value, cmp.inputs[0]); cmp.inputs[1].default_value = 0.0
        sw = node("GeometryNodeSwitch", x + 200, y, input_type="FLOAT", label=label)
        L.new(cmp.outputs[0], sw.inputs["Switch"]); L.new(default, sw.inputs["False"]); L.new(value, sw.inputs["True"])
        return sw.outputs[0]

    board = node("GeometryNodeGroup", -1400, 0, label="board"); board.node_tree = bpy.data.node_groups["board"]
    bo = node("GeometryNodeGroup", -1200, 0); bo.node_tree = bpy.data.node_groups["board outputs"]
    L.new(board.outputs[0], bo.inputs[0])
    height = own_or(attr("height", -600), gi.outputs["smd height"], "GREATER_THAN", -1200, -600, "height")
    margin = own_or(attr("margin", -800), gi.outputs["smd margin"], "GREATER_EQUAL", -1200, -800, "margin")
    tall = math("ADD", math("ADD", height, gi.outputs["smd clearance"], -800, -600), BELOW_TOP, -600, -600)
    grow = math("MULTIPLY", margin, 2.0, -800, -800)
    size = node("ShaderNodeCombineXYZ", -400, -800, label="box size")
    L.new(math("ADD", attr("width", -1000), grow, -600, -900), size.inputs["X"])
    L.new(math("ADD", attr("length", -1100), grow, -600, -1050), size.inputs["Y"])
    L.new(tall, size.inputs["Z"])
    lift = node("ShaderNodeCombineXYZ", -400, -500, label="box middle above the part")
    L.new(math("SUBTRACT", math("MULTIPLY", tall, 0.5, -600, -450), BELOW_TOP, -400, -400), lift.inputs["Z"])
    sp = node("GeometryNodeSetPosition", -200, 0)
    L.new(bo.outputs["smds"], sp.inputs["Geometry"]); L.new(lift.outputs[0], sp.inputs["Offset"])
    rot = node("ShaderNodeCombineXYZ", -200, -300, label="part rotation")
    L.new(math("RADIANS", attr("rot", -300), 0.0, -400, -250), rot.inputs["Z"])
    cube = node("GeometryNodeMeshCube", -200, -600); cube.inputs["Size"].default_value = (1, 1, 1)
    iop = node("GeometryNodeInstanceOnPoints", 0, 0)
    L.new(sp.outputs[0], iop.inputs["Points"]); L.new(cube.outputs[0], iop.inputs["Instance"])
    L.new(rot.outputs[0], iop.inputs["Rotation"]); L.new(size.outputs[0], iop.inputs["Scale"])
    real = node("GeometryNodeRealizeInstances", 200, 0)
    L.new(iop.outputs[0], real.inputs[0])
    join = node("GeometryNodeJoinGeometry", 400, 0)
    L.new(real.outputs[0], join.inputs[0]); L.new(old, join.inputs[0])
    for l in [l for l in L if l.to_node == go]:
        L.remove(l)
    L.new(join.outputs[0], go.inputs[0])
    go.location = (600, 0)


def remove_old_cutters():
    for name in OLD_CUTTERS:
        o = bpy.data.objects.get(name)
        if o:
            me = o.data
            bpy.data.objects.remove(o)
            if me and me.users == 0:
                bpy.data.meshes.remove(me)
            print("  removed", name)


def main(path=None):
    if path:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    add_usb()
    add_smd_record()
    build_cutters()
    remove_old_cutters()
    if path:
        bpy.ops.wm.save_mainfile(filepath=path)
        print("saved", path)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0] if argv and argv[0].endswith(".blend") else None)
