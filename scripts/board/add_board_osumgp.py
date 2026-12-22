"""Add the OSUMGP-RP2040 board and a board menu.

Run once on Grip.blend, after the other board scripts:
    python scripts/board/add_board_osumgp.py blender/Grip.blend

- `board osumgp`: a copy of `board alpakka` that reads `//boards/osumgp*.csv`.
- global parameters gets a `board` menu (alpakka, osumgp) -> `board index` in
  the global bundle and `global outputs`. `board` picks the record with an
  Index Switch on it; every part reads the board through `board`, so this one
  menu moves them all.
"""
import sys

import bpy

BOARDS = ["alpakka", "osumgp"]


def board_record(name):
    ng = bpy.data.node_groups.get(f"board {name}")
    if ng:
        return ng
    ng = bpy.data.node_groups["board alpakka"].copy()
    ng.name = f"board {name}"
    for n in ng.nodes:
        if n.bl_idname == "GeometryNodeImportCSV":
            n.inputs["Path"].default_value = n.inputs["Path"].default_value.replace("alpakka", name)
    return ng


def global_board():
    """`board` menu in global parameters -> `board index` in the global bundle and `global outputs`."""
    t = bpy.data.node_groups["global parameters"]
    if "board" in [i.name for i in t.interface.items_tree]:
        return
    s = t.interface.new_socket("board", in_out="INPUT", socket_type="NodeSocketMenu")
    s.description = "Which controller board the parts are placed on (board files in blender/boards/)"
    t.interface.move(s, 4)   # after variant, style
    N, L = t.nodes, t.links
    cb = next(n for n in N if n.bl_idname == "NodeCombineBundle")
    gi = N.new("NodeGroupInput"); gi.location = (cb.location.x - 600, cb.location.y - 900)
    ms = N.new("GeometryNodeMenuSwitch"); ms.data_type = "INT"; ms.name = ms.label = "board"
    ms.location = (cb.location.x - 350, cb.location.y - 900)
    ms.enum_items.clear()
    for k, b in enumerate(BOARDS):
        ms.enum_items.new(b); ms.inputs[b].default_value = k
    L.new(gi.outputs["board"], ms.inputs["Menu"])
    cb.bundle_items.new("INT", "board index")
    L.new(ms.outputs[0], cb.inputs["board index"])
    bpy.data.node_groups["global"].nodes["global parameters"].inputs["board"].default_value = "alpakka"

    go_ng = bpy.data.node_groups["global outputs"]
    go_ng.interface.new_socket("board index", in_out="OUTPUT", socket_type="NodeSocketInt")
    sb = next(n for n in go_ng.nodes if n.bl_idname == "NodeSeparateBundle")
    sb.bundle_items.new("INT", "board index")
    out = next(n for n in go_ng.nodes if n.bl_idname == "NodeGroupOutput")
    go_ng.links.new(sb.outputs["board index"], out.inputs["board index"])


def board_switch():
    ng = bpy.data.node_groups["board"]
    N, L = ng.nodes, ng.links
    if any(n.bl_idname == "GeometryNodeIndexSwitch" for n in N):
        return
    go = next(n for n in N if n.bl_idname == "NodeGroupOutput")
    old = next(n for n in N if n.bl_idname == "GeometryNodeGroup")
    x, y = old.location
    glob = N.new("GeometryNodeGroup"); glob.node_tree = bpy.data.node_groups["global outputs"]; glob.location = (x, y + 250)
    sw = N.new("GeometryNodeIndexSwitch"); sw.data_type = "BUNDLE"; sw.label = "board"; sw.location = (x + 300, y)
    while len(sw.index_switch_items) < len(BOARDS):
        sw.index_switch_items.new()
    L.new(glob.outputs["board index"], sw.inputs["Index"])
    for k, b in enumerate(BOARDS):
        rec = old if b == "alpakka" else N.new("GeometryNodeGroup")
        rec.node_tree = board_record(b); rec.location = (x, y - 200 * k)
        L.new(rec.outputs[0], sw.inputs[k + 1])
    go.location = (x + 550, y)
    L.new(sw.outputs[0], go.inputs[0])


def main(path=None):
    if path:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    global_board()
    board_switch()
    if path:
        bpy.ops.wm.save_mainfile(filepath=path)
        print("saved", path)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0] if argv and argv[0].endswith(".blend") else None)
