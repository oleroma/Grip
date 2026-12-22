"""Stick parts follow the stick's spot on the board, not its footprint rotation.

Run once on Grip.blend:
    python scripts/board/sticks_no_board_rotation.py blender/Grip.blend

place_sticks_on_board.py gave the stick objects `use board rotation` on plus a
`rotation` (-180 left, -90 right) that cancels Alpakka's footprint turn. That
only cancels on Alpakka: a board whose footprint is drawn at another angle
(OSUMGP's right stick, 180) twisted every stick part. Now `use board rotation`
is off and `rotation` 0 on all of them, which is the same result on Alpakka.
"""
import sys

import bpy

STICKS = ("stick L", "stick R")


def ident(ng, name):
    return next(i.identifier for i in ng.interface.items_tree if getattr(i, "in_out", None) == "INPUT" and i.name == name)


def main(path=None):
    if path:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    for o in bpy.data.objects:
        for m in o.modifiers:
            if m.type == "NODES" and m.node_group and m.node_group.name == "place stick on board" \
                    and getattr(m.properties.inputs, ident(m.node_group, "stick")).value in STICKS:
                getattr(m.properties.inputs, ident(m.node_group, "use board rotation")).value = False
                getattr(m.properties.inputs, ident(m.node_group, "rotation")).value = 0.0
                print("  ", o.name)
    if path:
        bpy.ops.wm.save_mainfile(filepath=path)
        print("saved", path)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0] if argv and argv[0].endswith(".blend") else None)
