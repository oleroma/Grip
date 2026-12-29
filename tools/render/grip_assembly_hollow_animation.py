"""How a hollow GripV goes together: grip_assembly_animation.py for the case without screws, knob version, top grid on.

  python tools/render/grip_assembly_hollow_animation.py [the options of grip_assembly_animation.py]

The three case parts are the exported STLs (their top is 2 mm thick with the grid). Get them first:
git lfs pull -I "orca_slicer/GripV/case_hollow/*". For a render on GitHub, give their paths in the input `files`.

NOTES, checked against the meshes: a groove runs round the edge of the middle plate, and both shells have a ridge that fits
it. So the plate snaps into the case bottom, and the case top snaps onto the plate; nothing else holds the case.
The front edge of the board goes under two clips on the plate, then its back goes down. The triggers only go in
before the plate. The plate has its own pins, so there are no loose ones. The rim of the plate is higher than the board: the
wheel's support has to slide in 4 mm up.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

try:
    import bpy  # noqa: F401
except ImportError:     # plain Python: start Blender headless with this script
    import glob, shutil, subprocess
    blender = os.environ.get("BLENDER") or shutil.which("blender")
    if not blender:
        found = glob.glob(r"C:\Program Files\Blender Foundation\Blender *\blender.exe")
        found.sort(key=lambda p: [int(n) for n in os.path.basename(os.path.dirname(p)).split()[-1].split(".") if n.isdigit()])
        blender = found[-1] if found else None
    if not blender:
        sys.exit("Blender not found: put it on PATH or set BLENDER to blender.exe")
    sys.exit(subprocess.call([blender, "-b", "--python", os.path.abspath(__file__), "--"] + sys.argv[1:]))

import math

import grip_assembly_animation as G
from mathutils import Matrix, Vector

SECONDS = 54.2
STLS = "orca_slicer/GripV/case_hollow/"
RIM, SEAM = 75, 40                           # mm: half the width of the plate, height of the seam
BOARD_EDGE = Vector((0, -63, 38.45))         # the front edge of the board, which goes under the clips


def tilted(left, right):
    """A part whose left and right edge are this far above their place."""
    turn = Matrix.Rotation(-math.atan2(right - left, 2 * RIM), 4, "Y")
    return G.move((0, 0, SEAM + (left + right) / 2)) @ turn @ G.move((0, 0, -SEAM))


class GripVHollow(G.GripV):
    VARIANT = "GripV-hollow-cap_knob"
    CAPS_FROM = 40.5
    CASE_STLS = {"case_top": STLS + "case_top_hollow_cap_knob_top_grid.stl",
                 "case_middle_plate": STLS + "case_middle_plate.stl", "case_bottom": STLS + "case_bottom_hollow.stl"}
    FASTENED = False
    WHEEL_HIGH = 4.2
    BOTTOM_AWAY = [(0.0, -190), (6.6, -190), (7.9, 0)]
    # (time, mm the left edge is up, mm the right edge is up): one edge snaps in, then the other
    TOP_UP = [(0.0, 0, 0), (6.5, 0, 0), (7.8, 230, 230), (32.0, 230, 230), (33.5, 1.6, 8), (33.8, 1.6, 8),
              (33.95, 0, 6.5), (34.35, 0, 6.5), (34.8, 0, 1.6), (34.95, 0, 0)]
    PLATE_UP = [(0.0, 190, 190), (10.4, 190, 190), (11.7, 45, 45), (15.9, 45, 45), (17.2, 1.6, 8), (17.6, 1.6, 8),
                (17.75, 0, 6.5), (18.2, 0, 6.5), (18.7, 0, 1.6), (18.85, 0, 0)]
    # The board on its way into the plate: (time, mm towards the back, mm up, degrees its back is up)
    BOARD = [(0.0, 5, 150, 12), (11.8, 5, 150, 12), (13.0, 5, 3, 12), (13.2, 5, 3, 12), (13.6, 4, 0.2, 12),
             (14.2, 0, 0, 12), (14.5, 0, 0, 12), (15.0, 0, 0, 1.5), (15.15, 0, 0, 1.5), (15.3, 0, 0, 0)]
    CAMERA_KEYS = [
        (0.0, 98, -54, (0, -44, 44), 200),
        (1.2, 96, -56, (0, -44, 44), 195),
        (2.8, 88, -58, (0, -40, 46), 190),
        (6.4, 80, -58, (0, -40, 46), 186),
        (7.8, -66, 52, (0, -44, 30), 235),
        (10.4, -58, 48, (0, -40, 30), 215),
        (11.8, -72, 38, (0, -44, 82), 205),
        (12.4, -74, 36, (0, -44, 82), 205),
        (13.1, -76, 32, (22, -52, 84), 130),
        (13.6, -70, 26, (46, -58, 85), 62),
        (14.4, -70, 26, (46, -58, 85), 58),
        (15.1, -66, 28, (10, -44, 85), 175),
        (15.7, -64, 28, (0, -42, 82), 185),
        (17.2, -48, 16, (26, -50, 40), 135),
        (18.9, -42, 14, (36, -50, 40), 115),
        (19.9, -66, 42, (8, -50, 40), 190),
        (21.0, -80, 36, (14, -92, 50), 84),
        (23.4, -80, 38, (14, -90, 50), 80),
        (24.3, -84, 44, (12, -54, 50), 66),
        (25.4, -84, 44, (12, -54, 50), 66),
        (26.3, -84, 46, (12, -66, 50), 92),
        (27.6, -84, 46, (13, -54, 50), 62),
        (28.5, -82, 46, (13, -54, 50), 62),
        (29.5, -60, 44, (4, -44, 46), 175),
        (31.4, -54, 40, (4, -44, 46), 185),
        (32.0, -52, 36, (0, -42, 44), 205),
        (33.6, -46, 14, (30, -50, 42), 135),
        (35.2, -40, 14, (36, -50, 42), 120),
        (36.9, 96, -52, (0, -42, 16), 225),
        (38.9, 84, -54, (0, -42, 20), 215),
        (40.5, -105.64, 46.65, G.WHOLE, G.WHOLE_WIDTH),
    ]

    @classmethod
    def group(cls, name, t):
        def at(keys):
            return [G.along([(k[0], k[i]) for k in keys], t) for i in range(1, len(keys[0]))]
        if G.in_top(name):
            return tilted(*at(cls.TOP_UP))
        if name == "case_middle_plate":
            return tilted(*at(cls.PLATE_UP))
        if name in G.BOARD_PARTS:
            back, up, degrees = at(cls.BOARD)
            return tilted(*at(cls.PLATE_UP)) @ G.move(BOARD_EDGE + Vector((0, back, up))) \
                @ Matrix.Rotation(math.radians(degrees), 4, "X") @ G.move(-BOARD_EDGE)
        return super().group(name, t)

    @staticmethod
    def moves(parts):
        return {**G.top_moves(1.0), **G.trigger_moves(parts, 7.8), **G.board_moves(20.3), **G.battery_moves(37.4)}


if __name__ == "__main__":
    G.main(GripVHollow)
