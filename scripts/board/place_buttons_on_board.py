"""Place the buttons by nodes: board record + `place on board`, origins at 0,0,0.

Run once on Grip.blend (headless or from Blender's text editor):
    blender -b blender/Grip.blend -P scripts/board/place_buttons_on_board.py
or with the bpy module:
    python scripts/board/place_buttons_on_board.py blender/Grip.blend

What it builds:
- `board alpakka`: reads blender/boards/alpakka.csv (made by
  tools/board/kicad_board.py) with Import CSV: one point per part, row N =
  SDL name N. Moves each point to where the part sits in Grip (board top
  edge at Y -12, board top at Z 40) and reads the thickness.
- `board`: picks the board record (only Alpakka for now).
- `board outputs`: unpacks the board bundle (parts points, board top Z, thickness).
- `place on board`: last modifier of a part: `part` menu (SDL name) picks the
  row, Sample Index gives its position and footprint rotation, and the part
  moves there from its own frame (origin = board top at the part's centre),
  turned by its own `rotation` (plus the footprint's, with `use board rotation`).
- `case top height`: case top Z above the board top. Replaces
  `basemesh top face position` in the button groups, which used to get the same
  number from the object sitting at Z 40.

Then every button shaft, cap and cutter gets its origin at 0,0,0 and a
`place on board` modifier with its part name and its old Z rotation.
"""
import math
import sys

import bpy

# Rows of the board CSV (tools/board/kicad_board.py): SDL3 button names, then the triggers.
NAMES = [
    "south", "east", "west", "north", "back", "guide", "start", "left_stick", "right_stick",
    "left_shoulder", "right_shoulder", "dpad_up", "dpad_down", "dpad_left", "dpad_right", "misc1",
    "right_paddle1", "left_paddle1", "right_paddle2", "left_paddle2", "touchpad",
    "misc2", "misc3", "misc4", "misc5", "misc6", "left_trigger", "right_trigger", "usb",
]
BOARD_FILE = "//boards/alpakka.csv"   # python tools/board/kicad_board.py alpakka alpakka.kicad_pcb
BOARD_TOP_EDGE_Y = -12.0              # where the board's top edge sits in Grip (Y)
BOARD_TOP_Z = 40.0

BUTTON_GENERATORS = {"abxy button", "dpad button", "select button", "home button"}
TOP_FACE_USERS = ["cutoff", "caps", "button base", "dpad"]


def new_group(name):
    old = bpy.data.node_groups.get(name)
    if old:
        raise SystemExit(f"node group {name!r} already exists: script already ran?")
    return bpy.data.node_groups.new(name, "GeometryNodeTree")


def sock(ng, name, in_out, stype, subtype=None, default=None):
    s = ng.interface.new_socket(name, in_out=in_out, socket_type=stype)
    if subtype:
        s.subtype = subtype
    if default is not None:
        s.default_value = default
    return s


def build_board_alpakka():
    ng = new_group("board alpakka")
    ng.description = ("Alpakka 1.0 PCB. The board file has one point per part (rows in the order of the SDL names, "
                      "see tools/board/kicad_board.py); here each point is moved to where that part sits in Grip.")
    sock(ng, "Bundle", "OUTPUT", "NodeSocketBundle")
    N, L = ng.nodes, ng.links
    go = N.new("NodeGroupOutput"); go.location = (900, 0)
    csvn = N.new("GeometryNodeImportCSV"); csvn.name = csvn.label = "board file"; csvn.location = (-600, 200)
    csvn.inputs["Path"].default_value = BOARD_FILE
    csvn.inputs["Delimiter"].default_value = ","
    top = N.new("ShaderNodeValue"); top.name = top.label = "board top Z"; top.outputs[0].default_value = BOARD_TOP_Z
    top.location = (-600, -50)
    edge = N.new("ShaderNodeValue"); edge.name = edge.label = "board top edge Y"; edge.outputs[0].default_value = BOARD_TOP_EDGE_Y
    edge.location = (-600, -150)
    ax = N.new("GeometryNodeInputNamedAttribute"); ax.data_type = "FLOAT"; ax.inputs["Name"].default_value = "x"; ax.location = (-400, 0)
    ay = N.new("GeometryNodeInputNamedAttribute"); ay.data_type = "FLOAT"; ay.inputs["Name"].default_value = "y"; ay.location = (-400, -120)
    yy = N.new("ShaderNodeMath"); yy.operation = "ADD"; yy.location = (-200, -120)
    L.new(ay.outputs["Attribute"], yy.inputs[0]); L.new(edge.outputs[0], yy.inputs[1])
    pos = N.new("ShaderNodeCombineXYZ"); pos.location = (0, -50)
    L.new(ax.outputs["Attribute"], pos.inputs["X"]); L.new(yy.outputs[0], pos.inputs["Y"]); L.new(top.outputs[0], pos.inputs["Z"])
    sp = N.new("GeometryNodeSetPosition"); sp.location = (200, 150)
    L.new(csvn.outputs[0], sp.inputs["Geometry"]); L.new(pos.outputs[0], sp.inputs["Position"])
    th = N.new("GeometryNodeInputNamedAttribute"); th.data_type = "FLOAT"; th.inputs["Name"].default_value = "thickness"; th.location = (0, -250)
    si = N.new("GeometryNodeSampleIndex"); si.data_type = "FLOAT"; si.domain = "POINT"; si.location = (200, -200)
    L.new(csvn.outputs[0], si.inputs["Geometry"]); L.new(th.outputs["Attribute"], si.inputs["Value"])
    cb = N.new("NodeCombineBundle"); cb.location = (600, 0)
    for t, n in (("GEOMETRY", "parts"), ("FLOAT", "board top Z"), ("FLOAT", "thickness")):
        cb.bundle_items.new(t, n)
    L.new(sp.outputs[0], cb.inputs["parts"]); L.new(top.outputs[0], cb.inputs["board top Z"]); L.new(si.outputs[0], cb.inputs["thickness"])
    L.new(cb.outputs[0], go.inputs["Bundle"])
    return ng


def build_board(alpakka_ng):
    ng = new_group("board")
    ng.description = "The board the controller is built around. Only Alpakka for now; a board menu picks the record once there are more."
    sock(ng, "Bundle", "OUTPUT", "NodeSocketBundle")
    N, L = ng.nodes, ng.links
    go = N.new("NodeGroupOutput"); go.location = (300, 0)
    a = N.new("GeometryNodeGroup"); a.node_tree = alpakka_ng; a.name = a.label = "board alpakka"
    L.new(a.outputs[0], go.inputs["Bundle"])
    return ng


def build_board_outputs():
    ng = new_group("board outputs")
    ng.description = "Unpacks the board bundle: one point per part (row = SDL name), board top Z, thickness."
    sock(ng, "Bundle", "INPUT", "NodeSocketBundle")
    sock(ng, "parts", "OUTPUT", "NodeSocketGeometry")
    sock(ng, "board top Z", "OUTPUT", "NodeSocketFloat")
    sock(ng, "thickness", "OUTPUT", "NodeSocketFloat")
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-400, 0)
    go = N.new("NodeGroupOutput"); go.location = (300, 0)
    sb = N.new("NodeSeparateBundle"); sb.location = (0, 0)
    for t, n in (("GEOMETRY", "parts"), ("FLOAT", "board top Z"), ("FLOAT", "thickness")):
        sb.bundle_items.new(t, n)
    L.new(gi.outputs["Bundle"], sb.inputs[0])
    for n in ("parts", "board top Z", "thickness"):
        L.new(sb.outputs[n], go.inputs[n])
    return ng


def build_place_on_board(board_ng, outputs_ng):
    ng = new_group("place on board")
    ng.description = ("Last modifier of a part. The part is built in its own frame (origin = board top at the part's centre); "
                      "this moves it to where the board has that part (`part`, by SDL name). `rotation` is the part's own turn; "
                      "`use board rotation` also turns it with the footprint.")
    ng.is_modifier = True
    sock(ng, "Geometry", "INPUT", "NodeSocketGeometry")
    part = sock(ng, "part", "INPUT", "NodeSocketMenu")
    sock(ng, "rotation", "INPUT", "NodeSocketFloat", "ANGLE", 0.0)
    sock(ng, "use board rotation", "INPUT", "NodeSocketBool", default=False)
    sock(ng, "Geometry", "OUTPUT", "NodeSocketGeometry")
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-900, 0)
    go = N.new("NodeGroupOutput"); go.location = (700, 0)
    b = N.new("GeometryNodeGroup"); b.node_tree = board_ng; b.location = (-900, 300)
    bo = N.new("GeometryNodeGroup"); bo.node_tree = outputs_ng; bo.location = (-700, 300)
    L.new(b.outputs[0], bo.inputs[0])
    row = N.new("GeometryNodeMenuSwitch"); row.data_type = "INT"; row.location = (-650, 0); row.label = "row"
    row.enum_items.clear()
    for i, name in enumerate(NAMES):
        row.enum_items.new(name)
    for i, name in enumerate(NAMES):
        row.inputs[name].default_value = i
    L.new(gi.outputs["part"], row.inputs["Menu"])
    pos_in = N.new("GeometryNodeInputPosition"); pos_in.location = (-450, 200)
    sp = N.new("GeometryNodeSampleIndex"); sp.data_type = "FLOAT_VECTOR"; sp.domain = "POINT"; sp.location = (-250, 250)
    L.new(bo.outputs["parts"], sp.inputs["Geometry"]); L.new(pos_in.outputs[0], sp.inputs["Value"]); L.new(row.outputs[0], sp.inputs["Index"])
    rot_in = N.new("GeometryNodeInputNamedAttribute"); rot_in.data_type = "FLOAT"; rot_in.inputs["Name"].default_value = "rot"; rot_in.location = (-450, -100)
    sr = N.new("GeometryNodeSampleIndex"); sr.data_type = "FLOAT"; sr.domain = "POINT"; sr.location = (-250, -50)
    L.new(bo.outputs["parts"], sr.inputs["Geometry"]); L.new(rot_in.outputs["Attribute"], sr.inputs["Value"]); L.new(row.outputs[0], sr.inputs["Index"])
    rad = N.new("ShaderNodeMath"); rad.operation = "RADIANS"; rad.location = (-80, -50)
    L.new(sr.outputs[0], rad.inputs[0])
    use = N.new("GeometryNodeSwitch"); use.input_type = "FLOAT"; use.location = (80, -50); use.label = "use board rotation"
    L.new(gi.outputs["use board rotation"], use.inputs["Switch"]); L.new(rad.outputs[0], use.inputs["True"])
    add = N.new("ShaderNodeMath"); add.operation = "ADD"; add.location = (240, -50); add.label = "board + own rotation"
    L.new(use.outputs[0], add.inputs[0]); L.new(gi.outputs["rotation"], add.inputs[1])
    eul = N.new("ShaderNodeCombineXYZ"); eul.location = (400, -50)
    L.new(add.outputs[0], eul.inputs["Z"])
    tg = N.new("GeometryNodeTransform"); tg.location = (550, 50)
    L.new(gi.outputs["Geometry"], tg.inputs["Geometry"])
    L.new(sp.outputs[0], tg.inputs["Translation"]); L.new(eul.outputs[0], tg.inputs["Rotation"])
    L.new(tg.outputs[0], go.inputs["Geometry"])
    part.default_value = NAMES[0]
    return ng


def build_case_top_height(board_ng, outputs_ng):
    ng = new_group("case top height")
    ng.description = "How far the case top (highest point of the basemesh) is above the board top. Parts are built from the board top up."
    sock(ng, "height", "OUTPUT", "NodeSocketFloat")
    N, L = ng.nodes, ng.links
    go = N.new("NodeGroupOutput"); go.location = (400, 0)
    top = N.new("GeometryNodeGroup"); top.node_tree = bpy.data.node_groups["basemesh top face position"]
    top.location = (-200, 100)
    b = N.new("GeometryNodeGroup"); b.node_tree = board_ng; b.location = (-400, -100)
    bo = N.new("GeometryNodeGroup"); bo.node_tree = outputs_ng; bo.location = (-200, -100)
    L.new(b.outputs[0], bo.inputs[0])
    sub = N.new("ShaderNodeMath"); sub.operation = "SUBTRACT"; sub.location = (150, 0)
    L.new(top.outputs[0], sub.inputs[0])
    L.new(bo.outputs["board top Z"], sub.inputs[1])
    L.new(sub.outputs[0], go.inputs["height"])
    return ng


def swap_top_face(case_top_ng):
    old_tree = bpy.data.node_groups["basemesh top face position"]
    for gname in TOP_FACE_USERS:
        ng = bpy.data.node_groups[gname]
        for n in [n for n in ng.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree == old_tree]:
            new = ng.nodes.new("GeometryNodeGroup"); new.node_tree = case_top_ng
            new.location = n.location; new.parent = n.parent; new.label = "case top height"
            targets = [l.to_socket for l in n.outputs[0].links]
            ng.nodes.remove(n)
            for t in targets:
                ng.links.new(new.outputs["height"], t)
            print(f"  {gname}: basemesh top face position -> case top height ({len(targets)} links)")


def part_positions():
    """XY of each board part in Grip, from the board CSV (only to match the old objects to parts)."""
    import csv
    rows = list(csv.DictReader(open(bpy.path.abspath(BOARD_FILE), newline="")))
    return [(n, float(r["x"]), float(r["y"]) + BOARD_TOP_EDGE_Y) for n, r in zip(NAMES, rows) if r["present"] == "1"]


def nearest_part(x, y):
    parts = part_positions()
    best = min(parts, key=lambda s: (s[1] - x) ** 2 + (s[2] - y) ** 2)
    d = math.hypot(best[1] - x, best[2] - y)
    if d > 0.01:
        raise SystemExit(f"no board part near {x:.3f}, {y:.3f} (nearest {best[0]} at {d:.3f} mm)")
    return best[0]


def set_modifier_input(mod, ng, name, value):
    ident = next(i.identifier for i in ng.interface.items_tree if getattr(i, "in_out", None) == "INPUT" and i.name == name)
    getattr(mod.properties.inputs, ident).value = value


def place_objects(place_ng):
    done = []
    for o in bpy.data.objects:
        gens = [m for m in o.modifiers if m.type == "NODES" and m.node_group and m.node_group.name in BUTTON_GENERATORS]
        if not gens or any(m.type == "NODES" and m.node_group == place_ng for m in o.modifiers):
            continue
        if abs(o.location.z - BOARD_TOP_Z) > 1e-4 or abs(o.rotation_euler.x) > 1e-6 or abs(o.rotation_euler.y) > 1e-6:
            raise SystemExit(f"{o.name}: unexpected transform {tuple(o.location)} {tuple(o.rotation_euler)}")
        spot = nearest_part(o.location.x, o.location.y)
        rz = o.rotation_euler.z
        o.location = (0, 0, 0); o.rotation_euler = (0, 0, 0); o.scale = (1, 1, 1)
        mod = o.modifiers.new("place on board", "NODES"); mod.node_group = place_ng
        set_modifier_input(mod, place_ng, "part", spot)
        set_modifier_input(mod, place_ng, "rotation", rz)
        done.append((o.name, spot, round(math.degrees(rz), 3)))
    for d in sorted(done):
        print("  placed", d)
    return done


def main(path=None):
    if path:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    alp = build_board_alpakka()
    board = build_board(alp)
    outs = build_board_outputs()
    place = build_place_on_board(board, outs)
    cth = build_case_top_height(board, outs)
    swap_top_face(cth)
    done = place_objects(place)
    print(f"{len(done)} objects placed by nodes")
    if path:
        bpy.ops.wm.save_mainfile(filepath=path)
        print("saved", path)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0] if argv and argv[0].endswith(".blend") else None)
