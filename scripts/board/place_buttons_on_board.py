"""Place the buttons by nodes: board record + `place on board`, origins at 0,0,0.

Run once on Grip.blend (headless or from Blender's text editor):
    blender -b blender/Grip.blend -P scripts/board/place_buttons_on_board.py
or with the bpy module:
    python scripts/board/place_buttons_on_board.py blender/Grip.blend

What it builds:
- `board spot`: constructor, X / Y / rotation on the board -> one transform.
- `board alpakka`: the Alpakka board record (board top Z, thickness, one spot per button).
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
    # name, X, Y   (Grip coordinates, mm; Y = -(KiCad y from the board's top edge + 12))
    ("abxy up", 49.0, -19.0),
    ("abxy down", 49.0, -43.0),
    ("abxy left", 37.0, -31.0),
    ("abxy right", 61.0, -31.0),
    ("dpad up", -49.0, -22.0),
    ("dpad down", -49.0, -40.0),
    ("dpad left", -58.0, -31.0),
    ("dpad right", -40.0, -31.0),
    ("select top left", -20.0, -19.0),
    ("select top right", 20.0, -19.0),
    ("select down left", -20.0, -31.0),
    ("select down right", 20.0, -31.0),
    ("home", 0.0, -52.0),
]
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


def build_board_spot():
    ng = new_group("board spot")
    ng.description = "One place on the board: X, Y and rotation on the board top. Gives the transform a part is placed with."
    sock(ng, "X", "INPUT", "NodeSocketFloat", "DISTANCE", 0.0)
    sock(ng, "Y", "INPUT", "NodeSocketFloat", "DISTANCE", 0.0)
    sock(ng, "rotation", "INPUT", "NodeSocketFloat", "ANGLE", 0.0)
    sock(ng, "board top Z", "INPUT", "NodeSocketFloat", "DISTANCE", BOARD_TOP_Z)
    sock(ng, "Transform", "OUTPUT", "NodeSocketMatrix")
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-500, 0)
    go = N.new("NodeGroupOutput"); go.location = (300, 0)
    pos = N.new("ShaderNodeCombineXYZ"); pos.location = (-250, 100)
    eul = N.new("ShaderNodeCombineXYZ"); eul.location = (-250, -100)
    rot = N.new("FunctionNodeEulerToRotation"); rot.location = (-80, -100)
    ct = N.new("FunctionNodeCombineTransform"); ct.location = (100, 0)
    L.new(gi.outputs["X"], pos.inputs["X"])
    L.new(gi.outputs["Y"], pos.inputs["Y"])
    L.new(gi.outputs["board top Z"], pos.inputs["Z"])
    L.new(gi.outputs["rotation"], eul.inputs["Z"])
    L.new(eul.outputs[0], rot.inputs[0])
    L.new(pos.outputs[0], ct.inputs["Translation"])
    L.new(rot.outputs[0], ct.inputs["Rotation"])
    L.new(ct.outputs[0], go.inputs["Transform"])
    return ng


def build_board_alpakka(spot_ng):
    ng = new_group("board alpakka")
    ng.description = "Alpakka PCB: board top height, thickness and where each part sits on it."
    sock(ng, "Bundle", "OUTPUT", "NodeSocketBundle")
    N, L = ng.nodes, ng.links
    go = N.new("NodeGroupOutput"); go.location = (900, 0)
    cb = N.new("NodeCombineBundle"); cb.location = (600, 0)
    top = N.new("ShaderNodeValue"); top.name = top.label = "board top Z"; top.outputs[0].default_value = BOARD_TOP_Z
    top.location = (-400, 200)
    th = N.new("ShaderNodeValue"); th.name = th.label = "thickness"; th.outputs[0].default_value = BOARD_THICKNESS
    th.location = (-400, 100)
    frame = N.new("NodeFrame"); frame.label = "BUTTONS"; frame.name = "BUTTONS"
    cb.bundle_items.new("FLOAT", "board top Z")
    cb.bundle_items.new("FLOAT", "thickness")
    L.new(top.outputs[0], cb.inputs["board top Z"])
    L.new(th.outputs[0], cb.inputs["thickness"])
    for i, (name, x, y) in enumerate(SPOTS):
        n = N.new("GeometryNodeGroup"); n.node_tree = spot_ng
        n.name = n.label = name
        n.location = (100 + (i % 2) * 220, -i * 90)
        n.parent = frame
        n.inputs["X"].default_value = x
        n.inputs["Y"].default_value = y
        L.new(top.outputs[0], n.inputs["board top Z"])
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
    for name, _, _ in SPOTS:
        sock(ng, name, "OUTPUT", "NodeSocketMatrix")
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-400, 0)
    go = N.new("NodeGroupOutput"); go.location = (300, 0)
    sb = N.new("NodeSeparateBundle"); sb.location = (0, 0)
    sb.bundle_items.new("FLOAT", "board top Z")
    sb.bundle_items.new("FLOAT", "thickness")
    for name, _, _ in SPOTS:
        sb.bundle_items.new("MATRIX", name)
    L.new(gi.outputs["Bundle"], sb.inputs[0])
    for s in ("board top Z", "thickness", *[n for n, _, _ in SPOTS]):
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
    for name, _, _ in SPOTS:
        ms.enum_items.new(name)
    for name, _, _ in SPOTS:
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


def nearest_spot(x, y):
    best = min(SPOTS, key=lambda s: (s[1] - x) ** 2 + (s[2] - y) ** 2)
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
    spot = build_board_spot()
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
