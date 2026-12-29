r"""How a GripD goes together: grip_assembly_animation.py with GripD's screws, nut pockets, triggers and camera.

  python tools/render/grip_assembly_gripd_animation.py [the options of grip_assembly_animation.py]

NOTES, checked against the meshes: the front nuts slide outwards as on GripV, the back ones towards the player. The back
pockets have the outline of the front ones but are 3.24 mm less deep, so their nut locks are shown that much shorter;
Grip.blend only has the front lock.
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

import grip_assembly_animation as G
from mathutils import Vector

SECONDS = G.SECONDS
WHOLE, WHOLE_WIDTH = (0, -60, 44), 216       # the view of the closed controller
CAPS_LOWER = 1.1                             # mm the caps sit lower than on GripV


class GripD(G.GripV):
    CONTROLLER, VARIANT = "GripD", "GripD-cap_knob"
    SCREWS = {
        "front": dict(x=21.303, y=-10.94, seat=34.6, length=12, surface=29.0, key_out=14, slide=Vector((1, 0, 0)),
                      nut_floor=45.0),
        "back": dict(x=59.0, y=-75.0, seat=18.76, length=25, surface=9.0, key_out=14, slide=Vector((0, -1, 0)),
                     nut_floor=41.76, lock_out=0.0, lock_shorter=3.24),
    }
    BATTERY_SIZE = (35.4, 62.0, 4.8)
    TRIGGERS = {"R2": (Vector((0.9997, -0.0244, 0)), 50), "R4": (Vector((0.225, 0.9744, 0)), 50)}
    CAMERA_KEYS = [
        (0.0, 76, -52, (0, -52, 46), 225),
        (0.9, 78, -54, (0, -47, 46), 210),
        (2.4, 86, -74, (17.3, -11.7, 42.5), 36),
        (8.6, 78, -70, (17.3, -11.7, 42.5), 34),
        (9.6, 88, -56, (-6, -14, 44), 76),
        (12.3, 94, -58, (-11, -14, 44), 70),
        (13.2, 100, -58, (56, -69, 42), 62),
        (16.3, 102, -58, (56, -69, 42), 62),
        (17.6, 96, -56, (0, -52, 44), 205),
        (19.2, 88, -58, (0, -48, 46), 198),
        (22.8, 80, -58, (0, -48, 46), 194),
        (24.2, -66, 52, (0, -52, 30), 240),
        (27.0, -58, 48, (0, -48, 30), 222),
        (28.4, -66, 42, (8, -54, 40), 195),
        (29.3, -78, 34, (19, -98, 47), 50),
        (31.1, -76, 34, (19, -98, 47), 47),
        (32.4, -80, 36, (14, -92, 50), 84),
        (34.8, -80, 38, (14, -90, 50), 80),
        (35.7, -84, 44, (12, -54, 50), 66),
        (36.8, -84, 44, (12, -54, 50), 66),
        (37.7, -84, 46, (12, -66, 50), 92),
        (39.0, -84, 46, (13, -54, 50), 62),
        (39.9, -82, 46, (13, -54, 50), 62),
        (40.9, -60, 44, (4, -50, 46), 185),
        (41.8, -54, 44, (4, -50, 46), 185),
        (43.4, -50, 40, (0, -50, 40), 215),
        (45.2, 96, 8, (4, -40, 40), 225),
        (46.4, 82, -40, (20, -11, 26), 84),
        (50.6, 76, -44, (20, -11, 28), 74),
        (51.8, 92, -50, (0, -32, 26), 165),
        (53.4, 96, -52, (0, -52, 16), 230),
        (57.2, 84, -54, (0, -52, 20), 222),
        (58.8, -105.64, 46.65, WHOLE, WHOLE_WIDTH),
    ]

    @staticmethod
    def set_up_caps():
        G.C.CUT_FRONT = -112
        near = max(k[3] for k in G.C.CAMERA_KEYS) - 1
        G.C.CAMERA_KEYS = [(t, WHOLE, d, WHOLE_WIDTH) if width > near else
                           (t, (x, y, z - CAPS_LOWER), d, width) for t, (x, y, z), d, width in G.C.CAMERA_KEYS]


if __name__ == "__main__":
    G.main(GripD)
