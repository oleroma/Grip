r"""Short animation of the GripV right trigger, the whole controller seen from 3/4 below: the R2 and R4 handles move
their press faces (turning them only a little), then go back so the clip loops. L2 / L4 mirror.

  python tools/render/grip_trigger_animation.py [-setup] [-fps 12] [-quality low|high] [-frames 1-60]
      Same options as grip_animation.py. Writes build/render/animation/trigger-<date-time>/.

It is grip_stick_animation.py with its own scene ("trigger animation"), camera and keys: the same light
parts (grip with stick holes, caps, buttons, sticks, scroll wheel) plus triggers and bumpers, and only the
parts rig's "R2 button top" and "R4 button top" handles move (action "trigger animation rig", saved unassigned).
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
S.CAMERA_DIR = Vector((0.75, 1.0, -0.95))           # 3/4 from below, from the front (trigger side)
S.FRAME_MM = 230.0                                  # the whole controller
S.NUMBER_KEYS, S.MENU_KEYS = {}, {}
# R2 and R4 button top: location moves the press face (mm, bone axes: -X = inward and back); a small turn
# about X tilts the press angle. The turn about Z (it tilts the face normal sideways, see the rig's
# "face normal" drivers) keeps the face, seen from the top, turned to the line from its SMD switch
# (R2_pcb_button / R4_pcb_button) to the trigger top as it was at rest; the values were solved for each
# pose from those drivers. R4 starts a little later.
def _trigger(name, dt, turn_in, turn_out):
    def keys(a, b):
        return [(0.4 + dt, 0), (1.3 + dt, a), (2.4 + dt, a), (3.2 + dt, b), (3.8 + dt, b), (4.5, 0)]
    return {
        (name, "location", 0): keys(-7, 3),
        (name, "location", 2): keys(-4, 2),
        (name, "rotation_euler", 0): keys(0.08, -0.05),
        (name, "rotation_euler", 2): keys(turn_in, turn_out),
    }


S.BONE_KEYS = {**_trigger("R2 button top", 0.0, 0.41, -0.19), **_trigger("R4 button top", 0.3, 0.314, -0.107)}


def camera_target(D):
    o = D.objects["basemesh GripV"]
    pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
    return Vector([(min(p[i] for p in pts) + max(p[i] for p in pts)) / 2 for i in range(3)])


S.camera_target = camera_target

if __name__ == "__main__":
    S.main()
