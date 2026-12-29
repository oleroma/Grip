r"""Animation of the case fitting itself to a hand, with the handles of its case rig: GripV here, GripD and GripX in
grip_case_rig_gripd_animation.py and grip_case_rig_gripx_animation.py, which run this script.

Two see-through hands take the controller the way it is held. GripV: index on R1, middle on R2, ring on
R4, the pinky round the handle, the palm on the palm swell. GripD and GripX, the classic shapes, in two
ways: one finger for R1 and R2 with the middle finger on R4, then a finger on each of them. The case starts
too slim, then grows to meet the fingers and the palm. After that a big hand and a small hand each get their own case.
It ends as it began, after one turn round the controller, so the clip loops. The rig moves the case; the hands keep
their bone lengths and their fingertips stay on the controls.

  python tools/render/grip_case_rig_animation.py [-hand hold.blend] [-fps 12] [-quality low|medium|high] [-frames 1-60] [-bones] [-out name]
      -hand is another posed hand to use instead of blender/hand_gripv.blend: a .blend in Grip.blend's own mm with the
      armature "hand rig" posed on GripV (pose turns it into the other holds) and its skin "hand scan" (right hand;
      the left one is its mirror image).
      The model and the hold come from the grip_scan project.
      -bones shows the bones inside the hands.
      The other options are the same as in grip_animation.py. -out names the folder, so several runs can share the frames of one clip.
      Everything is built in memory: Grip.blend is never saved.
      Writes build/render/animation/case-rig-<controller>-<date-time>/frame_####.png, animation.mp4 and animation.webp.
"""
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import bpy
except ImportError:     # plain Python: start Blender headless with this script, like grip_render.py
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
    sys.exit(subprocess.call([blender, "-b", "--python", os.path.abspath(sys.argv[0]), "--"] + sys.argv[1:]))

import grip_render as R
import grip_animation as A        # options, mp4 and webp
import grip_quick_look
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

HAND = os.path.join(R.REPO, "blender", "hand_gripv.blend")
PARTS_RIG = "parts rig"
FRAME_MM = 235.0                            # width of the picture at the controller

TIP = "handle tip"


class GripV:
    seconds = 12.0
    grip = "GripV grip with stick holes"    # light stand-in for the case: the hands rest on its surface
    rig = "case rig"
    variant = "GripV-standard-cap_knob"
    look_at = Vector((0, -47, 27))
    # Where each handle is pulled to: (time in s, value). A spring follows these steps, so the case overshoots and
    # settles. Local Y of the grip handles points out of the surface; case width X is mirrored (negative = wider).
    moves = {
        ("fin middle handle", 1): [(0.4, -9), (2.6, 0), (5.2, 8), (7.4, -8), (9.4, 0)],
        ("fin ring handle", 1):   [(0.45, -9), (3.0, 0), (5.25, 5), (7.45, -6), (9.45, 0)],
        ("fin pinky handle", 1):  [(0.5, -9), (3.4, 0), (5.3, 9), (7.5, -7), (9.5, 0)],
        ("stand handle", 1):      [(0.5, -4), (3.5, 0), (5.3, 12), (7.5, -5), (9.5, 0)],
        ("palm swell", 1):        [(0.4, -5), (3.9, 0), (5.2, 9), (7.4, -5), (9.4, 0)],
        ("thenar surface", 1):    [(0.4, -6), (4.1, 0), (5.2, 6), (7.4, -6), (9.4, 0)],
        ("case width", 0):        [(5.2, -7), (7.4, 4), (9.4, 0)],
    }
    hand_size = [(5.2, 1.0), (7.48, -1.0), (9.4, 0.0)]     # 1 big, -1 small
    palm = "palm swell"                     # the handle the palm goes with
    palm_flesh = 16.0                       # mm from the bones of the palm to its skin at most
    pose = None                             # the hand is stored in this hold
    # Holds the hands change to: (time in s, hold). "way" is what each joint bends more on the way there, in degrees:
    # halfway, and a quarter of the way (the opposite at three quarters). It takes the fingers round the case.
    other_holds = []
    # The hold of the scan has the index finger just above the bumper. Here it lies on the middle of R1's front.
    index_tip = Vector((26.5, 3.4, 41.5))
    index_down = Vector((0, -4, 7))         # mm its middle joints go down with it
    small_hand_forward = Vector((3.5, 5, 3))    # a small hand holds the case further forward,
    small_index_back = Vector((3, 1, 0))    # and its index finger ends sooner.
    big_index_back = Vector((8, -2, 0))     # So does the big hand's, whose palm sits further out.
    small_pinky_back = Vector()             # The pinky of a small hand doesn't get as far round a thick handle.
    # Middle of the skin patch each finger touches with in the hold. A thicker finger keeps its patch there.
    patch = {"index": (46.0, -4.16, 41.7), "middle": (37.65, -24.37, 20.44), "ring": (38.77, -37.88, 8.10),
             "pinky": (59.2, -49.5, -13.1)}
    pinky_with = "fin pinky handle"
    slides = ()                             # fingers that lie along the front: they slide outwards when the palm moves back
    on_case = {}                            # patches that rest on the case itself, with the way out of it there
    # Where the thumb goes: (time in s, point its tip bone ends at). None = as in the hold.
    thumb = [(0.0, None), (2.9, None), (3.3, "StickR"), (4.6, "StickR"), (5.0, None), (6.4, "abxy cap down"),
             (6.9, None), (8.2, "StickR"), (9.3, "StickR"), (9.7, None)]

    # Camera: (time, degrees round the controller, degrees up, distance). 0 = right side, 90 = trigger side.
    camera = [(0.0, -127, 37, 1.0), (1.6, -75, 30, 1.22), (3.0, 5, 6, 1.22), (4.4, 48, -8, 1.24), (6.2, 72, 4, 1.32),
              (8.3, 112, 6, 1.24), (10.0, 175, 24, 1.22), (12.0, 233, 37, 1.0)]


class Classic(GripV):
    """The classic handles of GripD and GripX. Their rig has four handles: handle tip (X out, Y longer), handle width
    (Z out), handle front (tilt) and case width. The handles stay close to their size when they get smaller:
    much slimmer ones let the board and the screw holes out. The hand holds them from the side, the thumb on the buttons,
    in two ways: first with one finger for R1 and R2 and the middle finger on R4, then with a finger on each of R1 and
    R2 and the ring finger on R4."""
    seconds = 16.0
    look_at = Vector((0, -53, 28))
    moves = {
        ("handle front", "tilt"): [(0.4, -0.05), (2.6, 0), (4.8, 0.12), (6.8, 0), (10.2, -0.05), (12.2, 0)],
        (TIP, 1):                 [(0.45, -5), (3.0, 0), (4.85, 11), (6.85, 0), (10.25, -5), (12.25, 0)],
        (TIP, 0):                 [(0.45, -1), (3.4, 0), (4.9, 6), (6.9, 0), (10.3, -1), (12.3, 0)],
        ("handle width", 2):      [(0.4, -1.5), (3.8, 0), (4.8, 8), (6.8, 0), (10.2, -1.5), (12.2, 0)],
        ("case width", 0):        [(4.8, -5), (6.8, 0)],
    }
    hand_size = [(4.8, 1.0), (6.8, 0.0), (10.35, -0.5), (12.2, 0.0)]
    palm = "handle width"
    palm_flesh = 16.0
    index_tip = None
    small_hand_forward = Vector((0, 4, 0))
    small_index_back = Vector((6, 0, 0))
    big_index_back = Vector((-8, 0, 0))     # a longer finger reaches further
    small_pinky_back = Vector((14, 0, 0))
    pinky_with = None
    slides = ("index",)
    thumb = [(0.0, None)]                   # it rests on the buttons
    # Lower than for GripV: some of the fingers are under the case.
    camera = [(0.0, -127, 37, 1.0), (1.6, -75, 30, 1.22), (3.0, 5, 4, 1.24), (4.5, 56, -28, 1.28), (6.4, 78, -28, 1.32),
              (8.2, 70, -20, 1.24), (10.0, 80, -10, 1.24), (12.2, 108, -4, 1.24), (14.0, 172, 22, 1.22), (16.0, 233, 37, 1.0)]


class GripD(Classic):
    grip = "GripX dualsense grip with stick holes"
    rig = "case rig X dualsense"
    variant = "GripD-cap_knob"
    # From the GripV hold to this one: turn and shift of the whole hand, then degrees each joint bends on
    # (root and sideways, middle, tip; for the thumb: base and sideways, middle, tip).
    pose = {"turn": (0.9891, -0.1444, -0.0291, -0.0007), "shift": (0.6, -6.44, -18.75),
            "index": (7.0, 2.8, 3.3, -20.0), "middle": (29.6, 9.5, 26.3, -72.5), "ring": (44.1, 17.3, -8.6, 11.3),
            "pinky": (55.2, 3.9, -29.1, 14.2), "thumb": (18.4, -7.2, -24.5, -21.4)}
    patch = {"index": (29.4, -4.7, 30.1), "middle": (37.5, -55.8, 19.0), "ring": (44.4, -67.1, 19.5),
             "pinky": (50.0, -82.9, 13.5)}
    on_case = {"ring": (-0.88, -0.15, -0.45), "pinky": (-0.88, -0.14, -0.45)}
    other_holds = [
        (7.9, {
            "pose": {"turn": (0.9954, -0.0848, -0.0202, 0.0406), "shift": (-5.46, -1.68, -7.42),
                     "index": (8.1, 0.1, 3.1, -20.2), "middle": (5.2, -11.7, -7.4, -76.0), "ring": (33.3, -8.8, -11.1, -1.6),
                     "pinky": (55.1, 0.7, -32.3, 9.1), "thumb": (21.2, -3.3, -23.1, -22.9)},
            "patch": {"index": (24.1, -4.2, 43.1), "middle": (17.5, -5.2, 26.7), "ring": (37.1, -54.7, 23.2),
                      "pinky": (49.1, -76.8, 14.1)},
            "on_case": {"pinky": (-0.81, -0.04, -0.59)},
            "slides": ("index", "middle"),
            "way": {"index": ((0.8, 7.0, -4.8, 0.4), (0.9, -2.1, -1.2, -0.1)),
                    "middle": ((-4.2, 9.8, -0.9, -0.2), (6.0, 2.4, 1.7, -0.3)),
                    "ring": ((-1.3, -1.3, -2.5, 0.1), (0.0, 0.0, -0.4, -0.1)),
                    "pinky": ((-0.8, 0.1, -0.5, -0.2), (0.0, 0.0, 0.0, 0.0))}}),
    ]


class GripX(Classic):
    grip = "GripX xbox grip with stick holes"
    rig = "case rig X xbox"
    variant = "GripX-cap_knob"
    pose = {"turn": (0.9817, -0.185, -0.0438, 0.0095), "shift": (6.1, -9.81, -23.02),
            "index": (13.2, -1.5, -4.6, -19.8), "middle": (32.6, 6.6, 22.3, -76.3), "ring": (45.0, 14.6, -13.8, 9.9),
            "pinky": (55.3, 6.7, -33.8, 15.2), "thumb": (25.5, -12.7, -34.5, -22.1)}
    patch = {"index": (29.4, -4.6, 30.2), "middle": (40.2, -56.2, 21.2), "ring": (47.7, -66.9, 21.4),
             "pinky": (55.0, -82.1, 15.7)}
    on_case = {"ring": (-0.77, -0.07, -0.64), "pinky": (-0.86, -0.23, -0.46)}
    other_holds = [
        (7.9, {
            "pose": {"turn": (0.9926, -0.091, -0.0257, 0.0767), "shift": (-4.71, -6.28, -7.24),
                     "index": (8.2, 0.3, 0.2, -20.2), "middle": (5.1, -11.6, -11.0, -76.1), "ring": (32.7, -11.3, -13.7, -3.8),
                     "pinky": (55.2, -0.5, -34.7, 5.8), "thumb": (24.9, -4.3, -28.0, -25.2)},
            "patch": {"index": (24.0, -4.4, 43.1), "middle": (17.6, -5.2, 26.7), "ring": (39.4, -54.8, 24.6),
                      "pinky": (53.9, -76.8, 15.5)},
            "on_case": {"pinky": (-0.82, -0.13, -0.56)},
            "slides": ("index", "middle"),
            "way": {"index": ((-1.1, 0.7, -1.8, 0.2), (0.1, -0.4, 0.3, -0.2)),
                    "middle": ((-9.2, 7.6, -2.6, 0.6), (1.7, 1.4, 0.9, 0.2)),
                    "ring": ((1.7, 1.5, -2.4, -1.5), (-0.3, -0.6, 1.1, 0.5)),
                    "pinky": ((-0.7, 0.1, -0.3, 0.0), (0.0, 0.0, 0.0, 0.0))}}),
    ]


SECONDS = GripV.seconds                     # for the render workflow
C = GripV                                   # the controller being shown: main() sets it
TRIGGER_BONES = ("R2 button top", "R4 button top")    # of the parts rig: they go sideways with the case width
HAND_GROWTH = 0.15                          # a big hand is this much longer than the measured one
SPRING_HZ, SPRING_DAMPING = 1.9, 0.42
STEP_S = 0.45                               # how long a step takes, so neither the case nor a hand jumps to a new size
HAND_IN = 0.9                               # when the hands start to come
HAND_OUT = 2.1                              # and how long before the end they start to go
CHANGE_S = 1.1                              # how long they take to change to another hold
RIDE = (4.7, 5.2)                           # from here on the palm goes where the palm swell goes


NUDGES_MM = (0.03, -0.03, 0.08, -0.08)
CASE_WHOLE = 0.75                           # a case part with less than this share of its usual area is broken


def smooth(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def pop(x):
    """0 to 1 with a small overshoot."""
    x = min(max(x, 0.0), 1.0) - 1
    return 1 + 2.7 * x ** 3 + 1.7 * x ** 2


def spring(steps, dt=1 / 480):
    """Damped spring that chases the eased steps: a function of time. Eased to 0 in the last second, so the clip loops."""
    t_end = C.seconds
    w = 2 * math.pi * SPRING_HZ
    x = v = 0.0
    out = []
    keys = [(0.0, 0.0)] + list(steps)
    for n in range(round(t_end / dt) + 1):
        goal = sum((b[1] - a[1]) * smooth((n * dt - b[0]) / STEP_S) for a, b in zip(keys, keys[1:]))
        v += (w * w * (goal - x) - 2 * SPRING_DAMPING * w * v) * dt
        x += v * dt
        out.append(x * smooth(t_end - n * dt))
    return lambda t: out[min(round(t / dt), len(out) - 1)]


def through(keys, t):
    """Smooth curve through keys (Catmull-Rom); the ends run on into each other for the turn of the camera."""
    lap = [k[1:] for k in keys]
    before = (keys[-2][0] - C.seconds, keys[-2][1] - 360, *keys[-2][2:])
    after = (keys[1][0] + C.seconds, keys[1][1] + 360, *keys[1][2:])
    pts = [before] + list(keys) + [after]
    i = max(1, min(next((n for n in range(1, len(pts)) if pts[n][0] > t), len(pts) - 2) - 1, len(pts) - 3))
    p0, p1, p2, p3 = pts[i - 1:i + 3]
    h = p2[0] - p1[0]
    u = (t - p1[0]) / h
    res = []
    for k in range(1, len(lap[0]) + 1):
        m1, m2 = (p2[k] - p0[k]) / (p2[0] - p0[0]) * h, (p3[k] - p1[k]) / (p3[0] - p1[0]) * h
        res.append((2*u**3 - 3*u**2 + 1) * p1[k] + (u**3 - 2*u**2 + u) * m1 + (3*u**2 - 2*u**3) * p2[k] + (u**3 - u**2) * m2)
    return res


# ---------------------------------------------------------------- hands

FINGERS = ("index", "middle", "ring", "pinky")
CHAINS = {"thumb": ["wrist", "thumb_cmc", "thumb_mcp", "thumb_ip", "thumb_tip"]}
for f in FINGERS:
    CHAINS[f] = ["wrist"] + [f"{f}_{part}" for part in ("mcp", "pip", "dip", "tip")]
JOINTS = list(dict.fromkeys(j for chain in CHAINS.values() for j in chain))
BONES = [(a, b) for c in CHAINS.values() for a, b in zip(c, c[1:])]
BONES += [("index_mcp", "middle_mcp"), ("middle_mcp", "ring_mcp"), ("ring_mcp", "pinky_mcp")]
PALM = Vector((80, -75, 30))                # about the middle of the palm
AWAY = Vector((55, -45, 4))                 # where the hands come from
SEGMENTS = {"thumb": ["thumb_metacarpal", "thumb_proximal", "thumb_distal"]}      # bones of the hand rig
for f in FINGERS:
    SEGMENTS[f] = [f"{f}_{part}" for part in ("proximal", "middle", "distal")]
FLESH = (9.4, 8.4, 7.4)                     # mm from the middle of a finger bone to its skin at most: root, middle, tip
SAMPLES = (0.15, 0.4, 0.65, 0.9)            # where along a bone the distance to the case is checked
CLEAR_ROUNDS = 25
PALM_STEP = 60                              # every so many points of the skin are checked on the palm
THUMB_LIFT = 8.0                            # mm from a cap to the middle of the thumb tip
SKIN_CLEAR, SKIN_EDGE = 0.10, 0.9          # how solid the skin is face on and at its outline
WRIST_FADE = (7.0, -20.0)                   # mm behind the wrist where the skin is gone, and where it is full
JOINT_R, BONE_R = 3.4, 1.9


class Hold:
    """One way to hold the controller: where the hand rig and its bones are, the joints, and how the skin touches."""
    room = palm_points = None
    way = {}                                # see other_holds

    def __init__(self, rig, scan, pose, patch, on_case, slides):
        """scan: matrices of the stored hand, "world" and the pose of each bone. pose turns it into this hold."""
        self.pose, self.patch, self.on_case = pose, {f: Vector(p) for f, p in patch.items()}, on_case
        self.slides = slides
        self.basis = dict(scan)
        if pose:
            turn = Quaternion(pose["turn"]).to_matrix().to_4x4()
            self.basis["world"] = Matrix.Translation(pose["shift"]) @ turn @ scan["world"]
            for finger, bones in SEGMENTS.items():
                bend, aside, *more = pose[finger]
                for bone, (x, z) in zip(bones, [(bend, aside)] + [(x, 0.0) for x in more]):
                    turn = Matrix.Rotation(math.radians(z), 4, "Z") @ Matrix.Rotation(math.radians(x), 4, "X")
                    self.basis[bone] = scan[bone] @ turn
        M = self.basis["world"]
        self.rest = {"world": M}
        for b in rig.data.bones:            # parents come first
            up = self.rest[b.parent.name] @ b.parent.matrix_local.inverted() if b.parent else Matrix()
            self.rest[b.name] = up @ b.matrix_local @ self.basis[b.name]
        self.joints = {"wrist": M @ self.rest["palm"].translation}
        for finger, bones in SEGMENTS.items():
            names = CHAINS[finger][1:]
            for joint, bone in zip(names, bones):
                self.joints[joint] = M @ self.rest[bone].translation
            self.joints[names[-1]] = M @ self.rest[bones[-1]] @ Vector((0, rig.data.bones[bones[-1]].length, 0))
        self.scan = dict(self.joints)

    def show(self, rig):
        """Put the hand rig in this hold."""
        rig.matrix_world = self.basis["world"]
        for pb in rig.pose.bones:
            pb.matrix_basis = self.basis[pb.name]


def between(rig, scan, a, b, u):
    """The hold on the way from a to b."""
    if u <= 0 or u >= 1:
        return b if u >= 1 else a
    qa, qb = (Quaternion(h.pose["turn"]).normalized() for h in (a, b))
    # The palm turns about its own middle.
    ca, cb = (q @ PALM + Vector(h.pose["shift"]) for q, h in ((qa, a), (qb, b)))
    turn = qa.slerp(qb, u)
    pose = {"turn": turn, "shift": ca.lerp(cb, u) - turn @ PALM}
    for finger in SEGMENTS:
        half, quarter = b.way.get(finger, ((0,) * 4,) * 2)
        pose[finger] = [x + (y - x) * u + p * math.sin(math.pi * u) + q * math.sin(2 * math.pi * u)
                        for x, y, p, q in zip(a.pose[finger], b.pose[finger], half, quarter)]
    h = Hold(rig, scan, pose, a.patch, a.on_case, a.slides)
    h.room = {j: [x + (y - x) * u for x, y in zip(a.room[j], b.room[j])] for j in a.room}
    ways = [k.basis["world"].inverted() for k in (a, b)]
    h.palm_points = [h.basis["world"] @ (ways[0] @ p).lerp(ways[1] @ q, u) for p, q in zip(a.palm_points, b.palm_points)]
    return h


def load_hand(D, path):
    """The hand rig, its skin and the matrices of the hold it is stored in."""
    with D.libraries.load(path) as (src, dst):
        dst.objects = ["hand rig", "hand scan"]
    rig, skin = dst.objects
    D.scenes[A.SCENE].collection.objects.link(rig)
    bpy.context.window.scene = D.scenes[A.SCENE]
    bpy.context.view_layer.update()
    scan = {"world": rig.matrix_world.copy(), **{b.name: b.matrix_basis.copy() for b in rig.pose.bones}}
    D.scenes[A.SCENE].collection.objects.unlink(rig)
    return rig, skin, scan


def reach(chain, target, rounds=12):
    """Bend a chain of joints so its end meets the target and every bone keeps its length (FABRIK)."""
    lengths = [(b - a).length for a, b in zip(chain, chain[1:])]
    pts = [p.copy() for p in chain]
    for _ in range(rounds):
        pts[-1] = target.copy()
        for i in range(len(pts) - 2, -1, -1):
            pts[i] = pts[i + 1] + (pts[i] - pts[i + 1]).normalized() * lengths[i]
        pts[0] = chain[0].copy()
        for i in range(len(pts) - 1):
            pts[i + 1] = pts[i] + (pts[i + 1] - pts[i]).normalized() * lengths[i]
    return pts


def grip_surface(D):
    ev = D.objects[C.grip].evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    tree = BVHTree.FromPolygons([ev.matrix_world @ v.co for v in me.vertices], [tuple(p.vertices) for p in me.polygons])
    ev.to_mesh_clear()
    return tree


def height(tree, p):
    """How far a point is above the grip's surface (negative inside), and the way out."""
    near, normal, _, _ = tree.find_nearest(p)
    return (p - near).dot(normal), normal


def flesh_in_hold(tree, hold):
    """How far each checked spot has to stay off the case: its distance in the hold, where the skin just touches, or the
    thickness of the flesh there if that is less."""
    room = {}
    for finger in FINGERS:
        names = CHAINS[finger]
        for i, (a, b) in enumerate(zip(names, names[1:])):
            most = C.palm_flesh if i == 0 else FLESH[i - 1]
            room[b] = [min(height(tree, hold[a].lerp(hold[b], u))[0], most) for u in SAMPLES]
    return room


def palm_skin(D, rig, skin):
    """Points on the skin of the palm in the hold, spread over it."""
    ps = D.scenes.new("animation palm")
    for o in (rig, skin):
        ps.collection.objects.link(o)
    bpy.context.window.scene = ps
    ps.view_layers[0].update()
    ev = skin.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    bones = {g.index: g.name for g in skin.vertex_groups if g.name in rig.pose.bones}
    palm = {i for i, name in bones.items() if name == "palm" or name.endswith("metacarpal")}
    points = [ev.matrix_world @ me.vertices[v.index].co for v in skin.data.vertices.values()[::PALM_STEP]
              if max(((g.weight, g.group) for g in v.groups if g.group in bones), default=(0, None))[1] in palm]
    ev.to_mesh_clear()
    D.scenes.remove(ps)
    return points


def palm_push(tree, J, room, grow, skin):
    """The shift that brings the palm out of the case."""
    shift = Vector()
    spots = [(J["wrist"].lerp(J[f"{f}_mcp"], u), off * grow) for f in FINGERS for u, off in zip(SAMPLES, room[f"{f}_mcp"])]
    spots += [(p, 0.0) for p in skin]
    for _ in range(CLEAR_ROUNDS):
        worst, way = 0.05, None
        for p, off in spots:
            h, normal = height(tree, p + shift)
            if off - h > worst:
                worst, way = off - h, normal
        if way is None:
            break
        shift += way * worst * 0.7
    return shift


def reach_around(tree, chain, goal, room, grow):
    """reach(), with the finger bent round the case instead of through it. The root and the tip stay."""
    pts = reach(chain, goal)
    for _ in range(CLEAR_ROUNDS):
        push = [Vector() for _ in pts]
        worst = 0.0
        for i, offs in enumerate(room):
            for u, off in zip(SAMPLES, offs):
                h, normal = height(tree, pts[i].lerp(pts[i + 1], u))
                deep = off * grow - h
                if deep > 0.05:
                    worst = max(worst, deep)
                    push[i] += normal * deep * (1 - u)
                    push[i + 1] += normal * deep * u
        if worst <= 0.05:
            break
        start = [chain[0]] + [p + d * 0.6 for p, d in zip(pts[1:], push[1:])]
        # back to the true bone lengths before reaching again
        lengths = [(b - a).length for a, b in zip(chain, chain[1:])]
        for k, length in enumerate(lengths):
            start[k + 1] = start[k] + (start[k + 1] - start[k]).normalized() * length
        pts = reach(start, goal)
    return pts


def unbend(bones, straight, hinge, amount):
    """Open a finger the way it bends: the root turns towards straight, the other joints turn back on their hinge."""
    bends = [math.atan2(a.cross(b).dot(hinge), a.dot(b)) for a, b in zip(bones, bones[1:])]
    root = Quaternion().slerp(bones[0].rotation_difference(straight), amount)
    axis, back = root @ hinge, 0.0
    out = [root @ bones[0]]
    for d, bend in zip(bones[1:], bends):
        back += bend * amount
        out.append(Quaternion(axis, -back) @ (root @ d))
    return out


def hand_shape(tree, now, a_hold, b_hold, change, arm, tops, width, size, t):
    """Every joint of the right hand for the shape the grip has now, and how the palm moved: (joints, matrix).
    now is the hold on the way from a_hold to b_hold, change how far it has got."""
    hold, room = now.joints, now.room
    def moved(bone):
        pb = arm.pose.bones[bone]
        return pb.matrix.translation - pb.bone.matrix_local.translation
    out = Vector((width, 0, 0))
    ride = smooth((t - RIDE[0]) / (RIDE[1] - RIDE[0]))
    away = 1 - smooth((t - HAND_IN) / 1.1) + smooth((t - (C.seconds - HAND_OUT) - 0.25) / 0.6)
    opened = 1 - smooth((t - HAND_IN - 0.7) / 0.8) + smooth((t - (C.seconds - HAND_OUT)) / 0.5)
    swell = arm.data.bones[C.palm].matrix_local.translation
    grow = 1 + HAND_GROWTH * size
    palm = (Matrix.Translation(swell + (moved(C.palm) + out) * ride)
            @ Matrix.Scale(grow, 4) @ Matrix.Translation(-swell))
    small = max(0.0, -size)
    palm = Matrix.Translation(C.small_hand_forward * small) @ palm
    J = {j: palm @ p for j, p in hold.items()}
    if ride:
        push = palm_push(tree, J, room, grow, [palm @ p for p in now.palm_points])
        palm = Matrix.Translation(push) @ palm
        J = {j: p + push for j, p in J.items()}
    spot = {None: hold["thumb_tip"], **tops}
    a, b, u = next(((p[1], q[1], smooth((t - p[0]) / (q[0] - p[0]))) for p, q in zip(C.thumb, C.thumb[1:])
                    if p[0] <= t < q[0]), (None, None, 0.0))
    goals = {"thumb": spot[a].lerp(spot[b], u) + Vector((0, 0, 9 * math.sin(math.pi * u) if a != b else 0))}
    def touch(h):
        """Where the fingertips go in this hold."""
        follow = {"index": Vector(), "middle": out, "ring": out, "pinky": out}
        if C.pinky_with:
            follow["pinky"] = out + moved(C.pinky_with) * (0.7 * ride)
        ends = {}
        for finger, patch in h.patch.items():
            tip = (h.joints[f"{finger}_tip"] - patch) * grow
            if finger == "pinky":
                patch = patch + C.small_pinky_back * small
            if finger in h.on_case and ride:
                way = Vector(h.on_case[finger])
                hit = tree.ray_cast(patch + out + way * 40, -way)[0]
                if hit:
                    follow[finger] = out.lerp(hit - patch, ride)
            ends[finger] = patch + tip + follow[finger]
            if finger in h.slides:
                back = J[f"{finger}_mcp"] - now.joints[f"{finger}_mcp"]
                ends[finger].x += max(0.0, back.x - back.y) * ride
        return ends
    # On the way to another hold the joints turn from one hold to the other, and the fingertips keep the small distance
    # they have from there to the spots they touch.
    ends = touch(a_hold), touch(b_hold)
    for finger in FINGERS:
        tip = f"{finger}_tip"
        goals[finger] = J[tip] + (ends[0][finger] - palm @ a_hold.joints[tip]).lerp(ends[1][finger] - palm @ b_hold.joints[tip], change)
    for finger in {"index", *b_hold.slides}:
        goals[finger] += C.small_index_back * small + C.big_index_back * max(0.0, size)
    hold_turn = (palm @ now.rest["world"]).to_3x3().normalized()
    for finger, goal in goals.items():
        names = CHAINS[finger][1:]
        chain = [J[n] for n in names]
        if ride and finger != "thumb":
            pts = reach_around(tree, chain, goal, [room[n] for n in names[1:]], grow)
        else:
            pts = reach(chain, goal)
        # Open hand: every bone turns towards the way the finger leaves the palm.
        straight = (J[names[0]] - J["wrist"]).normalized()
        bent = [b - a for a, b in zip(pts, pts[1:])]
        if finger == "thumb":
            for i, d in enumerate(bent):
                bent[i] = Quaternion().slerp(d.rotation_difference(straight), 0.25 * opened) @ d
        else:
            hinge = hold_turn @ now.rest[SEGMENTS[finger][0]].to_3x3().col[0]
            hinge.rotate((palm.to_3x3().normalized() @ (now.scan[names[1]] - now.scan[names[0]])).rotation_difference(bent[0]))
            bent = unbend(bent, straight, hinge, 0.75 * opened)
        for i, d in enumerate(bent):
            pts[i + 1] = pts[i] + d
        J.update(zip(names, pts))
    return {j: p + AWAY * away for j, p in J.items()}, Matrix.Translation(AWAY * away) @ palm


def pose_skin(rig, now, J, palm):
    """Pose the hand rig on the joints. The rig itself carries the move and size of the palm; the finger bones turn from
    their place in the hold by the smallest turn that meets their new direction, so they never twist."""
    rest, hold = now.rest, now.scan
    rig.matrix_world = palm @ rest["world"]
    inv = rig.matrix_world.inverted()
    posed = {}
    for finger, bones in SEGMENTS.items():
        names = CHAINS[finger][1:]
        for bone, a, b in zip(bones, names, names[1:]):
            held = palm @ rest["world"] @ rest[bone]
            turn = (palm.to_3x3() @ (hold[b] - hold[a])).rotation_difference(J[b] - J[a]).to_matrix().to_4x4()
            m = turn @ held
            m.translation = J[a]
            posed[bone] = inv @ m
    for bones in SEGMENTS.values():
        for bone in bones:
            pb = rig.pose.bones[bone]
            parent = pb.parent.name
            above = posed.get(parent, rest[parent])
            joint = pb.parent.bone.matrix_local.inverted() @ pb.bone.matrix_local
            pb.rotation_mode = "QUATERNION"
            pb.matrix_basis = (above @ joint).inverted() @ posed[bone]


def glow_material(D, name, colour, glow):
    m = D.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*colour, 1)
    b.inputs["Roughness"].default_value = 0.35
    b.inputs["Emission Color"].default_value = (*colour, 1)
    b.inputs["Emission Strength"].default_value = glow
    return m


def skin_material(D):
    """See-through skin: clear where you look straight at it, soft white at the outline. Its "fade" value hides it."""
    m = D.materials.new("animation hand skin")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    N, L = nt.nodes.new, nt.links.new
    out, mix, clear, solid = (N("ShaderNode" + k) for k in ("OutputMaterial", "MixShader", "BsdfTransparent", "BsdfPrincipled"))
    solid.inputs["Base Color"].default_value = (0.36, 0.33, 0.30, 1)
    solid.inputs["Roughness"].default_value = 0.45
    solid.inputs["Emission Color"].default_value = (0.36, 0.33, 0.30, 1)
    solid.inputs["Emission Strength"].default_value = 0.06
    edge = N("ShaderNodeLayerWeight")
    edge.inputs["Blend"].default_value = 0.5
    amount = N("ShaderNodeMapRange")
    amount.interpolation_type = "SMOOTHSTEP"
    amount.inputs["From Min"].default_value = 0.3
    amount.inputs["To Min"].default_value, amount.inputs["To Max"].default_value = SKIN_CLEAR, SKIN_EDGE
    front, fade, times = N("ShaderNodeNewGeometry"), N("ShaderNodeValue"), N("ShaderNodeMath")
    fade.name = "fade"
    facing = N("ShaderNodeMath")            # only the near side of the hand shows
    facing.operation, facing.inputs[0].default_value = "SUBTRACT", 1.0
    both = N("ShaderNodeMath")
    times.operation = both.operation = "MULTIPLY"
    L(edge.outputs["Facing"], amount.inputs["Value"])
    L(front.outputs["Backfacing"], facing.inputs[1])
    L(amount.outputs[0], both.inputs[0])
    L(facing.outputs[0], both.inputs[1])
    L(both.outputs[0], times.inputs[0])
    L(fade.outputs[0], times.inputs[1])
    shown, end = N("ShaderNodeAttribute"), N("ShaderNodeMath")
    shown.attribute_name, end.operation = "shown", "MULTIPLY"
    L(times.outputs[0], end.inputs[0])
    L(shown.outputs["Fac"], end.inputs[1])
    L(end.outputs[0], mix.inputs["Fac"])
    L(clear.outputs[0], mix.inputs[1])
    L(solid.outputs[0], mix.inputs[2])
    L(mix.outputs[0], out.inputs["Surface"])
    return m


def build_skin(D, sc, rig, skin):
    """The skinned right hand, and the left one as its mirror image. Returns the fade value."""
    coll = D.collections.new("animation hand skin")
    sc.collection.children.link(coll)
    for o in (rig, skin):
        coll.objects.link(o)
    rig.hide_render = True
    mat = skin_material(D)
    skin.data.materials.clear()
    skin.data.materials.append(mat)
    skin.visible_shadow = False
    # The scan ends in a cut behind the wrist: fade the skin out before it.
    wrist = rig.data.bones["palm"]
    along = (wrist.tail_local - wrist.head_local).normalized()
    to_rig = skin.matrix_parent_inverse @ skin.matrix_basis        # the skin hangs on the rig
    shown = skin.data.attributes.new("shown", "FLOAT", "POINT")
    shown.data.foreach_set("value", [smooth(((to_rig @ v.co - wrist.head_local).dot(along) + WRIST_FADE[0]) / (WRIST_FADE[0] - WRIST_FADE[1]))
                                     for v in skin.data.vertices])
    left = D.objects.new("animation left hand", None)
    left.instance_type, left.instance_collection, left.scale = "COLLECTION", coll, (-1, 1, 1)
    left.visible_shadow = False
    sc.collection.objects.link(left)
    return mat.node_tree.nodes["fade"].outputs[0]


def build_hands(D, sc):
    import bmesh
    coll = D.collections.new("animation hands")
    sc.collection.children.link(coll)
    skin = glow_material(D, "animation hand", (0.85, 0.80, 0.70), 0.25)
    meshes = {}
    for kind in ("ball", "rod"):
        bm = bmesh.new()
        if kind == "rod":
            bmesh.ops.create_cone(bm, segments=20, radius1=1, radius2=1, depth=1)
        else:
            bmesh.ops.create_uvsphere(bm, u_segments=28, v_segments=16, radius=1)
        for f in bm.faces:
            f.smooth = True
        me = meshes[kind] = D.meshes.new(f"animation {kind}")
        bm.to_mesh(me)
        bm.free()
        me.materials.append(skin)
    parts = []
    for side in (1, -1):
        for j in JOINTS:
            parts.append((side, j, None, D.objects.new(f"hand {j}", meshes["ball"])))
        for a, b in BONES:
            parts.append((side, a, b, D.objects.new(f"hand {a} - {b}", meshes["rod"])))
    for *_, o in parts:
        o.rotation_mode = "QUATERNION"
        coll.objects.link(o)
    return parts


def grown(joint, t):
    """How far a joint has appeared (0 to 1): wrist first, fingertips last, and back the other way."""
    finger, n = next((f, c.index(joint)) for f, c in CHAINS.items() if joint in c)
    late = 0.09 * n + (0.05 * list(CHAINS).index(finger) if n else 0)
    return min((t - HAND_IN - late) / 0.6, (C.seconds - HAND_OUT + 0.55 - late - t) / 0.5)


def place_hands(parts, J, size, t):
    scale = {j: max(pop(g), 0.0) if (g := grown(j, t)) > 0 else 0.0 for j in J}
    thick = 1 + 0.25 * size
    for side, a, b, o in parts:
        s = scale[a] if b is None else min(scale[a], scale[b])
        o.hide_render = s <= 0.01
        if o.hide_render:
            continue
        pa = Vector((J[a].x * side, J[a].y, J[a].z))
        if b is None:
            o.location, o.scale = pa, (JOINT_R * s * thick,) * 3
        else:
            pb = Vector((J[b].x * side, J[b].y, J[b].z))
            d = pb - pa
            o.location = (pa + pb) / 2
            o.rotation_quaternion = d.to_track_quat("Z", "Y")
            o.scale = (BONE_R * s * thick, BONE_R * s * thick, d.length)


# ---------------------------------------------------------------- scene

def case_areas(D, scene):
    """Surface area of the case top and bottom for the shape the rig has now."""
    bpy.context.window.scene = scene
    scene.view_layers[0].update()
    dg = bpy.context.evaluated_depsgraph_get()
    areas = []
    for name in R.CASE_OBJECTS:
        ev = D.objects[name].evaluated_get(dg)
        me = ev.to_mesh()
        areas.append(sum(p.area for p in me.polygons))
        ev.to_mesh_clear()
    return areas


def keep_case_whole(D, scene, parts_rig, usual):
    """At a few exact spots the cutter of a trigger makes the boolean drop the whole case bottom. Moving that trigger by
    less than anyone can see brings it back."""
    if all(a > CASE_WHOLE * u for a, u in zip(case_areas(D, scene), usual)):
        return
    for name in reversed(TRIGGER_BONES):
        bone = parts_rig.pose.bones[name]
        start = bone.location.x
        for nudge in NUDGES_MM:
            bone.location.x = start + nudge
            if all(a > CASE_WHOLE * u for a, u in zip(case_areas(D, scene), usual)):
                return
        bone.location.x = start
    print("WARNING: part of the case is missing in this frame", flush=True)


def own_material(D, sc):
    """The parts carry the print material themselves instead of the view layer's override, so the hands keep theirs."""
    mat = sc.view_layers[0].material_override
    sc.view_layers[0].material_override = None
    ng = D.node_groups[R.TAGS]
    out = next(n for n in ng.nodes if n.type == "GROUP_OUTPUT")
    link = out.inputs["Geometry"].links[0]
    sm = ng.nodes.new("GeometryNodeSetMaterial")
    sm.inputs["Material"].default_value = mat
    src = link.from_socket
    ng.links.new(src, sm.inputs["Geometry"])
    ng.links.new(sm.outputs["Geometry"], out.inputs["Geometry"])


def pull_handle(arm, bone, axis, value):
    pb = arm.pose.bones[bone]
    if axis == "tilt":
        pb.rotation_euler.x = value
    else:
        pb.location[axis] = value


def main(controller=GripV):
    global C
    C = controller
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    opt = A.options()
    if opt["setup"]:
        sys.exit("no -setup here: this animation is built in memory only")
    hand_file = os.path.abspath(raw[raw.index("-hand") + 1]) if "-hand" in raw else HAND
    bpy.ops.wm.open_mainfile(filepath=R.BLEND, load_ui=False)
    bpy.context.window.scene = bpy.data.scenes.new("empty")         # not the file's: Blender would work out its live case
    D = bpy.data
    sc = D.scenes[A.SCENE]
    gp = D.node_groups["global"].nodes["global parameters"]
    keep = {k: gp.inputs[k].default_value for k in ("subdivision level", "voxel resolution")}
    R.apply_variant(C.__name__, next(v for v in R.VARIANTS[C.__name__] if v["name"] == C.variant))
    if opt["quality"] == "low":
        for k, val in keep.items():
            gp.inputs[k].default_value = val
    gp.inputs[R.CASE_BAKE].default_value = False     # the case is live: the rig changes it
    gp.inputs["use rig"].default_value = True
    arm = D.objects[C.rig]
    arm.animation_data_create()
    arm.animation_data.action = None
    parts_rig = D.objects[PARTS_RIG]
    for o in (arm, parts_rig):
        if o.name not in sc.objects:
            D.collections["animation rig"].objects.link(o)
    bpy.context.window.scene = sc
    R.led_lights(D)
    R.set_trigger_dirs(D)
    dg = bpy.context.evaluated_depsgraph_get()
    tops = {}
    for name in {k[1] for k in C.thumb} - {None}:
        ev = D.objects[name].evaluated_get(dg)
        box = [ev.matrix_world @ Vector(c) for c in ev.bound_box]
        tops[name] = Vector((sum(p.x for p in box) / 8, sum(p.y for p in box) / 8, max(p.z for p in box) + THUMB_LIFT))
    own_material(D, sc)
    rig, skin, scan = load_hand(D, hand_file)
    holds = [Hold(rig, scan, C.pose, C.patch, C.on_case, C.slides)]
    for _, other in C.other_holds:
        holds.append(Hold(rig, scan, other["pose"], other["patch"], other["on_case"], other["slides"]))
        holds[-1].way = other["way"]
    for h in reversed(holds):
        h.show(rig)
        h.palm_points = palm_skin(D, rig, skin) if h.pose else []
    hold = holds[0].joints
    names = CHAINS["index"][1:]
    if C.index_tip:
        lowered = [hold[n] - C.index_down if n in ("index_pip", "index_dip") else hold[n] for n in names]
        lengths = [(hold[b] - hold[a]).length for a, b in zip(names, names[1:])]
        for i, length in enumerate(lengths):
            lowered[i + 1] = lowered[i] + (lowered[i + 1] - lowered[i]).normalized() * length
        hold.update(zip(names, reach(lowered, C.index_tip)))
    fade = build_skin(D, sc, rig, skin)
    parts = build_hands(D, sc) if "-bones" in raw else None
    if not R.enable_gpu():
        sc.cycles.device = "CPU"
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    if opt["quality"] == "low":
        grip_quick_look.apply(sc, D.materials[R.MATERIAL])
    elif opt["quality"] == "medium":
        grip_quick_look.apply_medium(sc, D.materials[R.MATERIAL])
    moves = {k: spring(v) for k, v in C.moves.items()}
    hand_size = spring(C.hand_size)
    # Only the light grip and its rig, so the whole controller is evaluated once a frame, by the render.
    ps = D.scenes.new("animation probe")
    for name in (C.rig, C.grip):
        ps.collection.objects.link(D.objects[name])
    bpy.context.window.scene = ps
    for bone, axis in C.moves:
        pull_handle(arm, bone, axis, 0.0)
    ps.view_layers[0].update()
    for h in holds:
        h.room = flesh_in_hold(grip_surface(D), h.joints)
    cases = D.scenes.new("animation case check")
    for name in (C.rig, *R.CASE_OBJECTS):
        cases.collection.objects.link(D.objects[name])
    usual = case_areas(D, cases)
    cam = sc.camera
    cam.rotation_mode = "XYZ"

    count = round(C.seconds * opt["fps"])
    picked = range(1, count + 1)
    if opt["frames"]:
        # 1-40 = every frame, 1-144/12 = every twelfth
        span, _, step = opt["frames"].partition("/")
        a, b = (int(x) for x in span.split("-"))
        picked = range(a, b + 1, int(step or 1))
    name = raw[raw.index("-out") + 1] if "-out" in raw else f"case-rig-{C.__name__.lower()}-" + time.strftime("%Y%m%d-%H%M")
    out = os.path.join(R.REPO, "build", "render", "animation", name)
    os.makedirs(out, exist_ok=True)
    start = time.time()
    print(f"PLAN: {len(picked)} frames at {opt['fps']} fps, quality {opt['quality']} -> {out}", flush=True)
    for n in picked:
        t = (n - 1) / opt["fps"]
        pull = {bone: f(t) for (bone, axis), f in moves.items()}
        for (bone, axis), f in moves.items():
            pull_handle(arm, bone, axis, f(t))
        for bone in TRIGGER_BONES:
            parts_rig.pose.bones[bone].location.x = -pull["case width"]
        keep_case_whole(D, cases, parts_rig, usual)
        bpy.context.window.scene = ps
        ps.view_layers[0].update()
        size = hand_size(t)
        k = max(1, sum(t >= at for at, _ in C.other_holds))
        a, b = holds[k - 1], holds[min(k, len(holds) - 1)]
        change = smooth((t - C.other_holds[k - 1][0]) / CHANGE_S) if C.other_holds else 0.0
        now = between(rig, scan, a, b, change)
        J, palm = hand_shape(grip_surface(D), now, a, b, change, arm, tops, -pull["case width"], size, t)
        pose_skin(rig, now, J, palm)
        fade.default_value = smooth((t - HAND_IN) / 0.7) * smooth((C.seconds - HAND_OUT + 0.75 - t) / 0.45)
        if parts:
            place_hands(parts, J, size, t)
        az, el, far = through(C.camera, t)
        az, el = math.radians(az), math.radians(el)
        d = Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)))
        cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        cam.location = C.look_at + d * far * FRAME_MM * cam.data.lens / cam.data.sensor_width
        sc.render.filepath = os.path.join(out, f"frame_{n:04d}.png")
        bpy.ops.render.render(write_still=True, scene=sc.name)
        print("RENDERED", n, f"{time.time() - start:.0f} s", flush=True)
    print("DONE", len(picked), "frames in", f"{time.time() - start:.0f} s", "->", out, flush=True)
    if len([f for f in os.listdir(out) if f.startswith("frame_")]) == count:
        A.make_mp4(out, opt["fps"])


if __name__ == "__main__":
    main()
