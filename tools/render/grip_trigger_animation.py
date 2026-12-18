r"""Short animation of the GripV right trigger, seen from 3/4 below: the R2 handle moves its press face and
turns it (press angle), then goes back so the clip loops. L2 follows (it mirrors).

  python tools/render/grip_trigger_animation.py [-setup] [-fps 12] [-quality low|high] [-frames 1-60]
      Same options as grip_animation.py. Writes build/render/animation/trigger-<date-time>/.

It is grip_stick_animation.py with its own scene ("trigger animation"), camera and keys: the same light
parts (grip with stick holes, caps, buttons, sticks, scroll wheel) plus triggers and bumpers, and only the
GripV rig's "R2 button top" handle moves (action "trigger animation rig", saved unassigned).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

try:
    import bpy
except ImportError:     # plain Python: start Blender headless with this script
    if "-help" in sys.argv[1:]:
        sys.exit(print(__doc__))
    import glob, shutil, subprocess
    blender = os.environ.get("BLENDER") or shutil.which("blender")
    if not blender:
        found = glob.glob(r"C:\Program Files\Blender Foundation\Blender *\blender.exe")
        found.sort(key=lambda p: [int(n) for n in os.path.basename(os.path.dirname(p)).split()[-1].split(".") if n.isdigit()])
        blender = found[-1] if found else None
    if not blender:
        sys.exit("Blender not found: put it on PATH or set BLENDER to blender.exe")
    sys.exit(subprocess.call([blender, "-b", "--python", os.path.abspath(__file__), "--"] + sys.argv[1:]))

sys.path.insert(0, HERE)
import grip_stick_animation as S
from mathutils import Vector

S.SCENE = "trigger animation"
S.OUT_PREFIX = "trigger-"
S.PARTS = "trigger animation parts"
S.CAMERA = "trigger animation cam"
S.RIG_ACTION = "trigger animation rig"
S.VALUES_ACTION = "trigger animation values"       # none: only the handle moves
S.SECONDS, S.STRETCH = 5.0, 1.0
S.LEAVES = S.LEAVES + [("triggers", 1), ("bumpers", 1)]
S.CAMERA_DIR = Vector((0.8, 0.7, -0.6))             # from the triggers to the camera: right, back, below
S.FRAME_MM = 110.0
S.NUMBER_KEYS, S.MENU_KEYS = {}, {}
# R2 button top: location moves the press face (mm, bone axes), rotation X / Z turn it (press angle).
S.BONE_KEYS = {
    ("R2 button top", "location", 0): [(0.4, 0), (1.3, 6), (2.6, 6), (3.4, -3), (4.0, -3), (4.6, 0)],
    ("R2 button top", "location", 2): [(0.4, 0), (1.3, -5), (2.6, -5), (3.4, 3), (4.0, 3), (4.6, 0)],
    ("R2 button top", "rotation_euler", 0): [(1.2, 0), (2.0, 0.35), (2.8, 0.35), (3.5, -0.25), (4.1, -0.25), (4.7, 0)],
}


def camera_target(D):
    b = D.objects[S.RIG].data.bones
    return (b["R2 button top"].head_local + b["R4 button top"].head_local) / 2


S.camera_target = camera_target

if __name__ == "__main__":
    S.main()
