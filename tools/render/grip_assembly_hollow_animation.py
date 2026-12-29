"""How a hollow GripV goes together: grip_assembly_animation.py for the case without screws, knob version, top grid on.

  python tools/render/grip_assembly_hollow_animation.py [the options of grip_assembly_animation.py]

The three case parts are the exported STLs (their top is 2 mm thick with the grid). Get them first:
git lfs pull -I "orca_slicer/GripV/case_hollow/*". For a render on GitHub, give their paths in the input `files`.

NOTES, checked against the meshes: a groove runs round the edge of the middle plate, and both shells have a ridge that fits
it. So the plate snaps into the case bottom, and the case top snaps onto the plate; nothing else holds the case.
The order is Olex's: first the plate, bit by bit, flexing a little: its front edge (the trigger side), its right corner, its
left corner, then the edge at the player. The case top later goes on in the same order. Then the triggers, which fit through the plate, and the board: its edge at the player
goes under two clips on the plate, then the other side goes down. The plate has its own pins, so there are no loose ones.
The wheel's holder is printed with a support (vertex group "fdm supports"): it is snapped off first.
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

import numpy as np

import grip_assembly_animation as G
from mathutils import Matrix, Vector

SECONDS = 65.5
STLS = "orca_slicer/GripV/case_hollow/"
RIM = 75                                     # mm: half the width of the plate
EDGE_Y = (-6.6, -77.7)                       # mm: the plate's front edge and its edge at the player
BOARD_EDGE = Vector((0, -63, 38.45))         # the board's edge at the player, which goes under the clips


def at(keys, t):
    """The eased values of (time, value, value ...) keys at time t."""
    return [G.along([(k[0], k[i]) for k in keys], t) for i in range(1, len(keys[0]))]


class Flex:
    """How high a part is that goes in bit by bit: straight from its front edge to the player, curved from left to right."""

    def __init__(self, front, right, left, middle):
        self.front, self.slope = front, (right - left) / 2
        self.middle, self.curve = middle, (right + left) / 2 - middle
        self.flat = front == right == left == middle

    def parts(self, x, y):
        return x / RIM, (y - EDGE_Y[0]) / (EDGE_Y[1] - EDGE_Y[0])

    def up(self, x, y):
        x, y = self.parts(x, y)
        return self.front + (self.middle + self.slope * x + self.curve * x * x - self.front) * y

    def matrix(self, centre):
        """For a stiff part that sits in the flexing one: lifted and tilted as the place it sits at."""
        h, step = self.up(centre.x, centre.y), 0.5
        along_x = (self.up(centre.x + step, centre.y) - h) / step
        along_y = (self.up(centre.x, centre.y + step) - h) / step
        turn = Vector((0, 0, 1)).rotation_difference(Vector((-along_x, -along_y, 1))).to_matrix().to_4x4()
        return G.move(centre + Vector((0, 0, h))) @ turn @ G.move(-centre)


class GripVHollow(G.GripV):
    VARIANT = "GripV-hollow-cap_knob"
    CAPS_FROM = 51.8
    CASE_STLS = {"case_top": STLS + "case_top_hollow_cap_knob_top_grid.stl",
                 "case_middle_plate": STLS + "case_middle_plate.stl", "case_bottom": STLS + "case_bottom_hollow.stl"}
    FASTENED = False
    rest = {}                                # {part: (mesh, its points where they belong, their middle)}, kept by bend()
    BOTTOM_AWAY = [(0.0, -190), (6.6, -190), (7.9, 0)]
    # (time, mm up: front edge, right corner, left corner, middle of the edge at the player)
    PLATE_UP = [(0.0, 190, 190, 190, 190), (7.9, 190, 190, 190, 190), (9.3, 5, 13, 13, 13), (9.6, 5, 13, 13, 13),
                (9.9, 1.6, 10, 10, 10), (10.05, 0, 9, 9, 9), (11.7, 0, 8, 8, 8), (12.1, 0, 1.6, 7.5, 6.4),
                (12.25, 0, 0, 7, 5.6), (13.6, 0, 0, 7, 5.6), (14.0, 0, 0, 1.6, 4), (14.15, 0, 0, 0, 3.6),
                (15.2, 0, 0, 0, 3.6), (15.5, 0, 0, 0, 1.6), (15.65, 0, 0, 0, 0)]
    TOP_UP = [(0.0, 0, 0, 0, 0), (6.5, 0, 0, 0, 0), (7.8, 230, 230, 230, 230), (38.0, 230, 230, 230, 230),
              (39.5, 5, 12, 12, 12), (39.8, 5, 12, 12, 12), (40.1, 1.6, 9, 9, 9), (40.25, 0, 8, 8, 8), (41.9, 0, 7, 7, 7),
              (42.3, 0, 1.6, 6, 5), (42.45, 0, 0, 5.5, 4.4), (43.8, 0, 0, 5.5, 4.4), (44.2, 0, 0, 1.6, 3.3),
              (44.35, 0, 0, 0, 3), (45.4, 0, 0, 0, 3), (45.7, 0, 0, 0, 1.6), (45.85, 0, 0, 0, 0)]
    # The board on its way into the plate: (time, mm towards the front, mm up, degrees its front is up)
    BOARD = [(0.0, 5, 190, 12), (19.0, 5, 190, 12), (20.3, 5, 3, 12), (20.5, 5, 3, 12), (20.9, 4, 0.2, 12),
             (21.5, 0.3, 0.1, 12), (21.8, 0.3, 0.1, 12), (22.3, 0, 0, 1.5), (22.45, 0, 0, 1.5), (22.6, 0, 0, 0)]
    CAMERA_KEYS = [
        (0.0, 98, -54, (0, -44, 44), 200),
        (1.2, 96, -56, (0, -44, 44), 195),
        (2.8, 88, -58, (0, -40, 46), 190),
        (6.4, 80, -58, (0, -40, 46), 186),
        (7.8, 66, 42, (0, -40, 34), 225),
        (9.2, 62, 34, (0, -34, 40), 200),
        (9.9, 60, 28, (4, -20, 40), 165),
        (10.5, 58, 28, (4, -20, 40), 162),
        (11.7, -40, 22, (32, -50, 40), 135),
        (12.5, -44, 22, (32, -50, 40), 130),
        (13.6, -132, 22, (-32, -50, 40), 135),
        (14.4, -128, 22, (-32, -50, 40), 130),
        (15.1, -96, 18, (0, -62, 40), 105),
        (15.8, -94, 18, (0, -62, 40), 102),
        (16.5, -66, 50, (0, -44, 34), 225),
        (18.9, -62, 46, (0, -40, 34), 215),
        (19.7, -72, 40, (0, -44, 44), 205),
        (20.3, -76, 34, (22, -52, 44), 135),
        (20.9, -70, 28, (46, -58, 41), 64),
        (21.7, -70, 28, (46, -58, 41), 60),
        (22.4, -68, 34, (10, -44, 42), 175),
        (23.2, -66, 42, (8, -50, 40), 190),
        (24.2, -78, 34, (19, -98, 47), 50),
        (26.0, -76, 34, (19, -98, 47), 47),
        (27.3, -80, 36, (14, -92, 50), 84),
        (29.7, -80, 38, (14, -90, 50), 80),
        (30.6, -84, 44, (12, -54, 50), 66),
        (31.7, -84, 44, (12, -54, 50), 66),
        (32.6, -84, 46, (12, -66, 50), 92),
        (33.9, -84, 46, (13, -54, 50), 62),
        (34.8, -82, 46, (13, -54, 50), 62),
        (35.8, -60, 44, (4, -44, 46), 175),
        (37.7, -54, 40, (4, -44, 46), 185),
        (39.4, 54, 30, (0, -34, 46), 200),
        (40.1, 58, 24, (4, -20, 44), 170),
        (40.7, 56, 24, (4, -20, 44), 167),
        (41.9, -40, 18, (32, -50, 42), 138),
        (42.7, -44, 18, (32, -50, 42), 133),
        (43.8, -132, 18, (-32, -50, 42), 138),
        (44.6, -128, 18, (-32, -50, 42), 133),
        (45.3, -96, 16, (0, -62, 42), 112),
        (46.0, -94, 16, (0, -62, 42), 109),
        (48.2, 96, -52, (0, -42, 16), 225),
        (50.2, 84, -54, (0, -42, 20), 215),
        (51.8, -105.64, 46.65, G.WHOLE, G.WHOLE_WIDTH),
    ]

    @classmethod
    def group(cls, name, t):
        if G.in_top(name):
            return G.move((0, 0, at(cls.TOP_UP, t)[0]))
        if name == "case_middle_plate":
            return G.move((0, 0, at(cls.PLATE_UP, t)[0]))        # the front edge; bend() does the rest
        if name in G.BOARD_PARTS:
            front, up, degrees = at(cls.BOARD, t)
            return G.move(BOARD_EDGE + Vector((0, front, up))) @ Matrix.Rotation(math.radians(degrees), 4, "X") \
                @ G.move(-BOARD_EDGE)
        return super().group(name, t)

    @classmethod
    def bend(cls, parts, t):
        plate, top = Flex(*at(cls.PLATE_UP, t)), Flex(*at(cls.TOP_UP, t))
        for name, o in parts.objects.items():
            if name != "case_middle_plate" and not G.in_top(name):
                continue
            me, flex = o.data, plate if name == "case_middle_plate" else top
            if cls.rest.get(name, (None,))[0] != me:
                co = np.empty(3 * len(me.vertices), np.float32)
                me.vertices.foreach_get("co", co)
                co = co.reshape(-1, 3)
                cls.rest[name] = me, co, Vector([float(v) for v in (co.min(0) + co.max(0)) / 2])
            _, rest, middle = cls.rest[name]
            if name.startswith("case_"):
                co = rest.copy()
                co[:, 2] += flex.up(co[:, 0], co[:, 1]) - flex.front
                me.vertices.foreach_set("co", co.ravel())
                me.update()
            elif not flex.flat:
                o.matrix_world = flex.matrix(middle)

    @staticmethod
    def moves(parts):
        return {**G.top_moves(1.0), **G.trigger_moves(parts, 16.2), **G.board_moves(23.6), **G.battery_moves(48.7)}


if __name__ == "__main__":
    G.CASE_ANGLE = 44                        # with 36, thin faces on the exported case show as dark specks at its inner edges
    G.main(GripVHollow)
