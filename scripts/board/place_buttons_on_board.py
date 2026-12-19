"""Place the buttons by nodes: board record + `place on board`, origins at 0,0,0.

Run once on Grip.blend (headless or from Blender's text editor):
    blender -b blender/Grip.blend -P scripts/board/place_buttons_on_board.py
or with the bpy module:
    python scripts/board/place_buttons_on_board.py blender/Grip.blend

What it builds:
- `kicad footprint`: finds a footprint by reference in a KiCad position file
  (blender/boards/alpakka.pos.csv, exported with
  `kicad-cli pcb export pos --format csv --units mm --side both`).
- `board spot`: one place on the board (KiCad reference) -> one transform.
- `board alpakka`: the Alpakka board record (board top Z, thickness, where the
  position file's origin is, one spot per button).
- `board`: picks the board record (only Alpakka for now).
- `board outputs`: unpacks the board bundle.
- `place on board`: last modifier of a part: moves the part from its own frame
  (origin = board top at the part's centre) onto its spot, turned by the part's
  own rotation.
- `case top height`: case top Z above the board top. Replaces
  `basemesh top face position` in the button groups, which used to get the same
  number from the object sitting at Z 40.

Then every button shaft, cap and cutter gets its origin at 0,0,0 and a
`place on board` modifier with its spot and its old Z rotation.
"""
import math
import sys

import bpy

SPOTS = [
    # spot name, KiCad reference on the Alpakka 1.0 board
    ("abxy up", "S8"),
    ("abxy down", "S5"),
    ("abxy left", "S7"),
    ("abxy right", "S6"),
    ("dpad up", "S4"),
    ("dpad down", "S1"),
    ("dpad left", "S3"),
    ("dpad right", "S2"),
    ("select top left", "S9"),
    ("select top right", "S10"),
    ("select down left", "S11"),
    ("select down right", "S12"),
    ("home", "S14"),
]
POS_FILE = "//boards/alpakka.pos.csv"   # KiCad: kicad-cli pcb export pos --format csv --units mm --side both
KICAD_ORIGIN = (100.0, -35.0)           # middle of the board's top edge, in the .pos file's coordinates
BOARD_TOP_EDGE_Y = -12.0                # where the board's top edge sits in Grip (Y)
BOARD_TOP_Z = 40.0
BOARD_THICKNESS = 1.6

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


def build_kicad_footprint():
    ng = new_group("kicad footprint")
    ng.description = ("Finds one footprint in a KiCad position file (CSV: Ref,Val,Package,PosX,PosY,Rot,Side) "
                      "by its reference and gives its X, Y, rotation and side.")
    sock(ng, "file", "INPUT", "NodeSocketString")
    sock(ng, "ref", "INPUT", "NodeSocketString")
    sock(ng, "X", "OUTPUT", "NodeSocketFloat")
    sock(ng, "Y", "OUTPUT", "NodeSocketFloat")
    sock(ng, "rotation", "OUTPUT", "NodeSocketFloat")
    sock(ng, "bottom", "OUTPUT", "NodeSocketBool")
    sock(ng, "found", "OUTPUT", "NodeSocketBool")
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-1100, 0)
    go = N.new("NodeGroupOutput"); go.location = (700, 0)
    key = N.new("FunctionNodeReplaceString"); key.location = (-900, -100); key.label = "\"ref\","
    key.inputs["String"].default_value = '"REF",'; key.inputs["Find"].default_value = "REF"
    L.new(gi.outputs["ref"], key.inputs["Replace"])
    find = N.new("FunctionNodeFindInString"); find.location = (-700, 0)
    L.new(gi.outputs["file"], find.inputs["String"]); L.new(key.outputs[0], find.inputs["Search"])
    cut = N.new("FunctionNodeSliceString"); cut.location = (-500, 0); cut.label = "from the reference on"
    cut.inputs["Length"].default_value = 300
    L.new(gi.outputs["file"], cut.inputs["String"]); L.new(find.outputs["First Found"], cut.inputs["Position"])
    lines = N.new("FunctionNodeSplitString"); lines.location = (-320, 0); lines.inputs["Separator"].default_value = "\n"
    L.new(cut.outputs[0], lines.inputs["String"])
    line = N.new("GeometryNodeListGetItem"); line.socket_type = "STRING"; line.location = (-140, 0); line.label = "its line"
    line.inputs["Index"].default_value = 0
    L.new(lines.outputs[0], line.inputs["List"])
    cols = N.new("FunctionNodeSplitString"); cols.location = (40, 0); cols.inputs["Separator"].default_value = ","
    L.new(line.outputs[0], cols.inputs["String"])
    def col(i, label, y):
        g = N.new("GeometryNodeListGetItem"); g.socket_type = "STRING"; g.location = (220, y); g.label = label
        g.inputs["Index"].default_value = i
        L.new(cols.outputs[0], g.inputs["List"])
        return g
    for i, name, y in ((3, "X", 200), (4, "Y", 60), (5, "rotation", -80)):
        g = col(i, "Pos" + name if name != "rotation" else "Rot", y)
        v = N.new("FunctionNodeStringToValue"); v.location = (400, y)
        L.new(g.outputs[0], v.inputs["String"])
        if name == "rotation":
            r = N.new("ShaderNodeMath"); r.operation = "RADIANS"; r.location = (560, y)
            L.new(v.outputs["Value"], r.inputs[0]); L.new(r.outputs[0], go.inputs["rotation"])
        else:
            L.new(v.outputs["Value"], go.inputs[name])
    side = col(6, "Side", -220)
    bot = N.new("FunctionNodeMatchString"); bot.location = (400, -220)
    bot.inputs["Operation"].default_value = "Starts With"; bot.inputs["Key"].default_value = "bottom"
    L.new(side.outputs[0], bot.inputs["String"]); L.new(bot.outputs[0], go.inputs["bottom"])
    found = N.new("FunctionNodeCompare"); found.data_type = "INT"; found.operation = "GREATER_THAN"; found.location = (-500, -250)
    found.inputs[1].default_value = 0
    L.new(find.outputs["Count"], found.inputs[0]); L.new(found.outputs[0], go.inputs["found"])
    return ng


def build_board_spot(fp_ng):
    ng = new_group("board spot")
    ng.description = ("One place on the board, read from the board's KiCad position file by reference. "
                      "Gives the transform a part is placed with. 'use rotation' turns the part with the footprint "
                      "(for modules whose orientation matters); off, only the position is used.")
    sock(ng, "file", "INPUT", "NodeSocketString")
    sock(ng, "ref", "INPUT", "NodeSocketString")
    sock(ng, "use rotation", "INPUT", "NodeSocketBool", default=False)
    sock(ng, "KiCad origin X", "INPUT", "NodeSocketFloat", "DISTANCE", KICAD_ORIGIN[0])
    sock(ng, "KiCad origin Y", "INPUT", "NodeSocketFloat", "DISTANCE", KICAD_ORIGIN[1])
    sock(ng, "board top edge Y", "INPUT", "NodeSocketFloat", "DISTANCE", BOARD_TOP_EDGE_Y)
    sock(ng, "board top Z", "INPUT", "NodeSocketFloat", "DISTANCE", BOARD_TOP_Z)
    sock(ng, "Transform", "OUTPUT", "NodeSocketMatrix")
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-700, 0)
    go = N.new("NodeGroupOutput"); go.location = (500, 0)
    fp = N.new("GeometryNodeGroup"); fp.node_tree = fp_ng; fp.location = (-480, 150)
    L.new(gi.outputs["file"], fp.inputs["file"]); L.new(gi.outputs["ref"], fp.inputs["ref"])
    x = N.new("ShaderNodeMath"); x.operation = "SUBTRACT"; x.location = (-250, 250); x.label = "X from board centre"
    L.new(fp.outputs["X"], x.inputs[0]); L.new(gi.outputs["KiCad origin X"], x.inputs[1])
    y0 = N.new("ShaderNodeMath"); y0.operation = "SUBTRACT"; y0.location = (-250, 100); y0.label = "Y from top edge"
    L.new(fp.outputs["Y"], y0.inputs[0]); L.new(gi.outputs["KiCad origin Y"], y0.inputs[1])
    y = N.new("ShaderNodeMath"); y.operation = "ADD"; y.location = (-80, 100)
    L.new(y0.outputs[0], y.inputs[0]); L.new(gi.outputs["board top edge Y"], y.inputs[1])
    rz = N.new("GeometryNodeSwitch"); rz.input_type = "FLOAT"; rz.location = (-250, -80); rz.label = "use rotation"
    L.new(gi.outputs["use rotation"], rz.inputs["Switch"]); L.new(fp.outputs["rotation"], rz.inputs["True"])
    pos = N.new("ShaderNodeCombineXYZ"); pos.location = (100, 150)
    L.new(x.outputs[0], pos.inputs["X"]); L.new(y.outputs[0], pos.inputs["Y"]); L.new(gi.outputs["board top Z"], pos.inputs["Z"])
    eul = N.new("ShaderNodeCombineXYZ"); eul.location = (-60, -80)
    L.new(rz.outputs[0], eul.inputs["Z"])
    rot = N.new("FunctionNodeEulerToRotation"); rot.location = (100, -80)
    L.new(eul.outputs[0], rot.inputs[0])
    ct = N.new("FunctionNodeCombineTransform"); ct.location = (300, 0)
    L.new(pos.outputs[0], ct.inputs["Translation"]); L.new(rot.outputs[0], ct.inputs["Rotation"])
    L.new(ct.outputs[0], go.inputs["Transform"])
    return ng


def build_board_alpakka(spot_ng):
    ng = new_group("board alpakka")
    ng.description = ("Alpakka 1.0 PCB: board top height, thickness, and where each part sits, read from "
                      "the board's KiCad position file by reference.")
    sock(ng, "Bundle", "OUTPUT", "NodeSocketBundle")
    N, L = ng.nodes, ng.links
    go = N.new("NodeGroupOutput"); go.location = (1000, 0)
    cb = N.new("NodeCombineBundle"); cb.location = (700, 0)
    txt = N.new("GeometryNodeImportText"); txt.name = txt.label = "KiCad position file"; txt.location = (-500, 300)
    txt.inputs["Path"].default_value = POS_FILE
    vals = {}
    for i, (name, v) in enumerate((("board top Z", BOARD_TOP_Z), ("thickness", BOARD_THICKNESS),
                                   ("KiCad origin X", KICAD_ORIGIN[0]), ("KiCad origin Y", KICAD_ORIGIN[1]),
                                   ("board top edge Y", BOARD_TOP_EDGE_Y))):
        n = N.new("ShaderNodeValue"); n.name = n.label = name; n.outputs[0].default_value = v
        n.location = (-500, 150 - i * 90)
        vals[name] = n
    frame = N.new("NodeFrame"); frame.label = "BUTTONS"; frame.name = "BUTTONS"
    cb.bundle_items.new("FLOAT", "board top Z")
    cb.bundle_items.new("FLOAT", "thickness")
    L.new(vals["board top Z"].outputs[0], cb.inputs["board top Z"])
    L.new(vals["thickness"].outputs[0], cb.inputs["thickness"])
    for i, (name, ref) in enumerate(SPOTS):
        n = N.new("GeometryNodeGroup"); n.node_tree = spot_ng
        n.name = n.label = name
        n.location = (100 + (i % 2) * 260, -i * 110)
        n.parent = frame
        n.inputs["ref"].default_value = ref
        L.new(txt.outputs[0], n.inputs["file"])
        for k in ("KiCad origin X", "KiCad origin Y", "board top edge Y", "board top Z"):
            L.new(vals[k].outputs[0], n.inputs[k])
        cb.bundle_items.new("MATRIX", name)
        L.new(n.outputs[0], cb.inputs[name])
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
    ng.description = "Unpacks the board bundle."
    sock(ng, "Bundle", "INPUT", "NodeSocketBundle")
    sock(ng, "board top Z", "OUTPUT", "NodeSocketFloat")
    sock(ng, "thickness", "OUTPUT", "NodeSocketFloat")
    for name, _ in SPOTS:
        sock(ng, name, "OUTPUT", "NodeSocketMatrix")
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-400, 0)
    go = N.new("NodeGroupOutput"); go.location = (300, 0)
    sb = N.new("NodeSeparateBundle"); sb.location = (0, 0)
    sb.bundle_items.new("FLOAT", "board top Z")
    sb.bundle_items.new("FLOAT", "thickness")
    for name, _ in SPOTS:
        sb.bundle_items.new("MATRIX", name)
    L.new(gi.outputs["Bundle"], sb.inputs[0])
    for s in ("board top Z", "thickness", *[n for n, _ in SPOTS]):
        L.new(sb.outputs[s], go.inputs[s])
    return ng


def build_place_on_board(board_ng, outputs_ng):
    ng = new_group("place on board")
    ng.description = ("Last modifier of a part. The part is built in its own frame (origin = board top at the part's centre); "
                      "this moves it onto its spot on the board, turned by the part's own rotation.")
    ng.is_modifier = True
    sock(ng, "Geometry", "INPUT", "NodeSocketGeometry")
    spot = sock(ng, "spot", "INPUT", "NodeSocketMenu")
    sock(ng, "rotation", "INPUT", "NodeSocketFloat", "ANGLE", 0.0)
    sock(ng, "Geometry", "OUTPUT", "NodeSocketGeometry")
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-700, 0)
    go = N.new("NodeGroupOutput"); go.location = (500, 0)
    b = N.new("GeometryNodeGroup"); b.node_tree = board_ng; b.location = (-700, 300)
    bo = N.new("GeometryNodeGroup"); bo.node_tree = outputs_ng; bo.location = (-500, 300)
    L.new(b.outputs[0], bo.inputs[0])
    ms = N.new("GeometryNodeMenuSwitch"); ms.location = (-250, 250); ms.data_type = "MATRIX"
    ms.enum_items.clear()
    for name, _ in SPOTS:
        ms.enum_items.new(name)
    for name, _ in SPOTS:
        L.new(bo.outputs[name], ms.inputs[name])
    L.new(gi.outputs["spot"], ms.inputs["Menu"])
    eul = N.new("ShaderNodeCombineXYZ"); eul.location = (-450, -100)
    rot = N.new("FunctionNodeEulerToRotation"); rot.location = (-280, -100)
    ct = N.new("FunctionNodeCombineTransform"); ct.location = (-100, -100)
    L.new(gi.outputs["rotation"], eul.inputs["Z"])
    L.new(eul.outputs[0], rot.inputs[0])
    L.new(rot.outputs[0], ct.inputs["Rotation"])
    mm = N.new("FunctionNodeMatrixMultiply"); mm.location = (80, 150)
    L.new(ms.outputs[0], mm.inputs[0])
    L.new(ct.outputs[0], mm.inputs[1])
    tg = N.new("GeometryNodeTransform"); tg.location = (280, 0)
    tg.inputs["Mode"].default_value = "Matrix"
    L.new(gi.outputs["Geometry"], tg.inputs["Geometry"])
    L.new(mm.outputs[0], tg.inputs["Transform"])
    L.new(tg.outputs[0], go.inputs["Geometry"])
    spot.default_value = SPOTS[0][0]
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


def spot_positions():
    """Spot XY in Grip coordinates, read from the position file (only to match the old objects to spots)."""
    import csv
    rows = {r["Ref"]: r for r in csv.DictReader(open(bpy.path.abspath(POS_FILE), newline=""))}
    out = []
    for name, ref in SPOTS:
        r = rows[ref]
        out.append((name, float(r["PosX"]) - KICAD_ORIGIN[0], float(r["PosY"]) - KICAD_ORIGIN[1] + BOARD_TOP_EDGE_Y))
    return out


def nearest_spot(x, y):
    spots = spot_positions()
    best = min(spots, key=lambda s: (s[1] - x) ** 2 + (s[2] - y) ** 2)
    d = math.hypot(best[1] - x, best[2] - y)
    if d > 0.01:
        raise SystemExit(f"no spot near {x:.3f}, {y:.3f} (nearest {best[0]} at {d:.3f} mm)")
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
        spot = nearest_spot(o.location.x, o.location.y)
        rz = o.rotation_euler.z
        o.location = (0, 0, 0); o.rotation_euler = (0, 0, 0); o.scale = (1, 1, 1)
        mod = o.modifiers.new("place on board", "NODES"); mod.node_group = place_ng
        set_modifier_input(mod, place_ng, "spot", spot)
        set_modifier_input(mod, place_ng, "rotation", rz)
        done.append((o.name, spot, round(math.degrees(rz), 3)))
    for d in sorted(done):
        print("  placed", d)
    return done


def main(path=None):
    if path:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    fp = build_kicad_footprint()
    spot = build_board_spot(fp)
    alp = build_board_alpakka(spot)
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
