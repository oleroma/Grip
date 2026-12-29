r"""GripV triggers and bumpers, one looping clip in three parts:
  1. the bumpers and triggers are pressed one after another while the camera drops from above to below
  2. the case bottom is wiped away on one side: the triggers slide on their arcs up to their switches
  3. closed again, the triggers are fitted to a hand with small moves: they turn a little, then their tops move
     over the grip, and the case openings follow

  python tools/render/grip_trigger_story.py [-fps 12] [-quality low|medium|high] [-frames 1-60] [-at 0.5,4.2,8.6]
      -quality  low: plain colours, for tests. medium: smooth plastic in the full light (grip_quick_look.py),
                for the final clip. high: with the printed layers.
      -at   only these moments (in seconds), as stills, to check the look
      The other options are those of grip_animation.py. Writes build/render/animation/trigger-story-<date-time>/.

Everything is set from this script frame by frame, in memory: Grip.blend is never saved. It uses the scene
"render" (same parts, lights and material as the pictures) with the case live.
"""
import math
import os
import sys
import time
from typing import NamedTuple

HERE = os.path.dirname(os.path.abspath(__file__))

try:
    import bpy
except ImportError:     # plain Python: start Blender headless with this script, like grip_render.py
    if "-help" in sys.argv[1:]:
        sys.exit(print(__doc__))
    import subprocess
    sys.path.insert(0, HERE)
    import glob, shutil
    blender = os.environ.get("BLENDER") or shutil.which("blender")
    if not blender:
        found = glob.glob(r"C:\Program Files\Blender Foundation\Blender *\blender.exe")
        found.sort(key=lambda p: [int(n) for n in os.path.basename(os.path.dirname(p)).split()[-1].split(".") if n.isdigit()])
        blender = found[-1] if found else None
    if not blender:
        sys.exit("Blender not found: put it on PATH or set BLENDER to blender.exe")
    sys.exit(subprocess.call([blender, "-b", "--python", os.path.abspath(__file__), "--"] + sys.argv[1:]))

sys.path.insert(0, HERE)
import grip_render as R
import grip_animation as A        # options, mp4 and webp
import numpy as np
import grip_quick_look           # the low and medium quality
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

VARIANT = "GripV-standard-cap_knob"
SECONDS = 12.0
CAMERA = "trigger story cam"
LENS_MM, SENSOR_MM = 70, 36

# Camera: time, azimuth (0 = straight at the trigger side, + = from the controller's +X side), elevation,
# picture width in mm at the target, target.
CAMERA_KEYS = [
    (0.0, 37, 35, 235, (0, -45, 26)),
    (1.3, 20, 6, 210, (0, -43, 26)),
    (2.4, 14, -14, 175, (4, -40, 24)),
    (3.5, 33, -11, 90, (45, -34, 27)),
    (5.4, 40, -9, 90, (45, -34, 27)),
    (6.8, 10, -26, 166, (0, -40, 23)),
    (9.8, -6, -27, 166, (0, -40, 23)),
    (12.0, 37, 35, 235, (0, -45, 26)),
]

# Presses: part, start, strength. 1 = the real travel to the switch (about 0.7 mm at the trigger).
# Seen from outside that is hardly visible, so it is shown a little larger there, but no top sinks into the case.
PRESS_SECONDS = 0.44
OUTSIDE = 1.5
PRESSES = [
    ("R1", 0.25, 1), ("L1", 0.55, 1), ("R1", 0.95, 1), ("L1", 0.95, 1),
    ("R2", 1.45, OUTSIDE), ("L2", 1.70, OUTSIDE), ("R4", 1.95, OUTSIDE), ("L4", 2.20, OUTSIDE),
]
# In the cutaway the triggers first slide out, then all the way in until they touch the switch, never through it.
CUTAWAY_SLIDES = {
    "R2": [(3.3, 0), (3.6, -2), (3.95, 1), (4.1, 1), (4.35, -2), (4.95, -2), (5.25, 1), (5.4, 1), (5.7, 0)],
    "R4": [(3.7, 0), (4.1, -2), (4.45, 1), (4.6, 1), (4.85, -2), (4.95, -2), (5.25, 1), (5.4, 1), (5.7, 0)],
}
CASE_NUDGE_MM, CASE_NUDGES = 0.03, 6
SURFACE_STEPS = 12
SLIDE_LIMIT = 0.3        # radians a top may slide on its arc to stay level with the grip
BUMPER_PIVOT = Vector((10.0, -9.0, 0.0))    # inner end of the flex arm of R1; it bends about there
BUMPER_TURN = math.radians(2.6)             # about 1.6 mm at the middle of the press face

# The wipe: everything of the case below the seam and beyond this x is hidden.
WIPE_KEYS = [(2.45, 92.0), (3.35, 8.0), (5.55, 8.0), (6.35, 92.0)]
SEAM_Z = 39.95
WIPE_EDGE_MM = 1.1
WIPE_GLOW_KEYS = [(2.45, 3.0), (3.2, 3.0), (3.45, 0.0), (5.45, 0.0), (5.7, 3.0)]   # only while it moves

# Shapes, always for the right side; the left mirrors it.
class Fit(NamedTuple):
    """How a trigger differs from the one in the file. Its top always stands as far out of the grip as there."""
    turn: float = 0       # degrees about the vertical axis through its switch
    up: float = 0         # mm its top moves over the surface of the grip, towards the controller's face
    inward: float = 0     # the same, towards the middle of the controller


class Shape(NamedTuple):
    R2: Fit = Fit()
    R4: Fit = Fit()
    bumper: tuple = (0, 0)      # its press face: longer and further out (mm)


REST = Shape()
TURN_A = Shape(Fit(turn=9), Fit(turn=9))
TURN_B = Shape(Fit(turn=-9), Fit(turn=-9))
HIGHER = Shape(Fit(up=2.5, inward=5), Fit(up=2.5, inward=5), (1, 0))
LOWER = Shape(Fit(up=-3, inward=-2), Fit(up=-3, inward=-2), (-2, 0))
SHAPES = [REST, TURN_A, TURN_B, HIGHER, LOWER]
SHAPE_KEYS = [(6.6, REST), (7.2, TURN_A), (8.0, TURN_B), (8.8, HIGHER), (9.7, LOWER), (10.5, REST)]


def ease(x):
    return x * x * (3 - 2 * x)


def eased(keys, t):
    """Value at t of [(time, number)] keys that ease from one to the next."""
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, a), (t1, b) in zip(keys, keys[1:]):
        if t < t1:
            return a + (b - a) * ease((t - t0) / (t1 - t0))
    return keys[-1][1]


def press_amount(part, t):
    """Quick in, short hold, softer out."""
    total = eased(CUTAWAY_SLIDES[part], t) if part in CUTAWAY_SLIDES else 0.0
    for name, start, strength in PRESSES:
        if name == part:
            u = (t - start) / PRESS_SECONDS
            total += strength * eased([(0, 0), (0.3, 1), (0.5, 1), (1, 0)], u)
    return total


def shape_at(t):
    def between(pick):
        """One field of the shape at t; `pick` takes it out of a shape."""
        values = [(when, pick(shape)) for when, shape in SHAPE_KEYS]
        return [eased([(when, v[i]) for when, v in values], t) for i in range(len(values[0][1]))]
    return Shape(Fit(*between(lambda s: s.R2)), Fit(*between(lambda s: s.R4)), tuple(between(lambda s: s.bumper)))


def smooth_path(times, values, t):
    """Curve through the keys without stops, the same speed at both ends of the clip (it loops)."""
    n = len(times) - 1
    def slope(i):
        if i in (0, n):
            return (values[1] - values[n - 1]) / (times[1] - times[0] + times[n] - times[n - 1])
        return (values[i + 1] - values[i - 1]) / (times[i + 1] - times[i - 1])
    i = max(k for k in range(n) if times[k] <= t)
    h = times[i + 1] - times[i]
    u = (t - times[i]) / h
    return ((2 * u**3 - 3 * u**2 + 1) * values[i] + (u**3 - 2 * u**2 + u) * h * slope(i)
            + (3 * u**2 - 2 * u**3) * values[i + 1] + (u**3 - u**2) * h * slope(i + 1))


def place_camera(cam, t):
    times = [k[0] for k in CAMERA_KEYS]
    az, el, width, x, y, z = (smooth_path(times, column, t)
                              for column in zip(*[(*k[1:4], *k[4]) for k in CAMERA_KEYS]))
    az, el = math.radians(az), math.radians(el)
    d = Vector((math.cos(el) * math.sin(az), math.cos(el) * math.cos(az), math.sin(el)))
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    cam.location = Vector((x, y, z)) + d * (width * LENS_MM / SENSOR_MM)


def add_wipe(mat):
    """Hide the case part beyond the wipe, with a thin glowing edge. Returns the sockets with its x and its glow."""
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    out = next(n for n in N if n.type == "OUTPUT_MATERIAL")
    surface = out.inputs["Surface"].links[0].from_socket

    def op(operation, a, b):
        n = N.new("ShaderNodeMath")
        n.operation = operation
        for sock, v in zip(n.inputs, (a, b)):
            if isinstance(v, (int, float)):
                sock.default_value = v
            else:
                L.new(v, sock)
        return n.outputs[0]

    where = N.new("ShaderNodeSeparateXYZ")
    L.new(N.new("ShaderNodeNewGeometry").outputs["Position"], where.inputs[0])
    index = N.new("ShaderNodeAttribute")
    index.attribute_name = "grip_color"
    edge = N.new("ShaderNodeValue")
    case_below = op("MULTIPLY", op("LESS_THAN", index.outputs["Fac"], 0.5), op("LESS_THAN", where.outputs["Z"], SEAM_Z))
    hidden = op("MULTIPLY", case_below, op("GREATER_THAN", where.outputs["X"], edge.outputs[0]))
    near = op("GREATER_THAN", where.outputs["X"], op("SUBTRACT", edge.outputs[0], WIPE_EDGE_MM))
    glow = N.new("ShaderNodeEmission")
    glow.inputs["Color"].default_value = (*R.COLOURS[1][1], 1)
    lit, cut = N.new("ShaderNodeMixShader"), N.new("ShaderNodeMixShader")
    strength = N.new("ShaderNodeValue")
    L.new(strength.outputs[0], glow.inputs["Strength"])
    glowing = op("GREATER_THAN", strength.outputs[0], 0.0)
    L.new(op("MULTIPLY", glowing, op("MULTIPLY", case_below, near)), lit.inputs[0])
    L.new(surface, lit.inputs[1])
    L.new(glow.outputs[0], lit.inputs[2])
    L.new(hidden, cut.inputs[0])
    L.new(lit.outputs[0], cut.inputs[1])
    L.new(N.new("ShaderNodeBsdfTransparent").outputs[0], cut.inputs[2])
    L.new(cut.outputs[0], out.inputs["Surface"])
    return edge.outputs[0], strength.outputs[0]


class Trigger:
    """R2 or R4 (and the left one, its mirror): moves and shapes the press face and presses the trigger."""

    def __init__(self, D, name, switch, grip):
        self.name = name
        self.right, self.left = D.objects[name], D.objects[name.replace("R", "L")]
        tree = D.node_groups[f"GripV {name} parameters (rig)"]
        control = tree.nodes["button top control"]
        # The rig's handle moves the press face. Its drivers turn the face as
        # rest * cos(x) + tilt * sin(x) + side * tan(z), x and z being the handle's rotation.
        self.handle = D.objects["parts rig"].pose.bones[f"{name} button top"]
        self.handle.rotation_euler = (0, 0, 0)
        turning = [next(d.driver.expression for d in tree.animation_data.drivers if d.array_index == i
                        and d.data_path == 'nodes["button top control"].inputs[2].default_value') for i in range(3)]
        def face(x, z):
            return Vector([eval(e, {**vars(math), "x": x, "z": z, "abs": abs}) for e in turning])
        self.tilt = face(math.pi / 2, 0)
        self.side = face(math.pi / 2, math.pi / 4) - self.tilt
        self.top_rest = Vector(control.inputs["original button top"].default_value)
        self.normal_rest = Vector(control.inputs["original face normal"].default_value)
        values = D.node_groups[f"GripV {name} parameters"].nodes[f"GripV {name} parameters"].inputs
        self.action = values["action"]
        self.switch = switch
        self.grip = grip
        self.stands_out = self.above_grip(self.top_rest)
        self.place(self.top_rest, self.normal_rest)
        self.arc = self.measure_press()     # centre, axis and press angle of its arc, as it is in the file

    def above_grip(self, point):
        """How far a point is out of the surface of the grip (mm)."""
        spot, normal, *_ = self.grip.find_nearest(point)
        return (point - spot).dot(normal)

    def over_grip(self, top, up, inward):
        """`top` moved over the surface of the grip, as far out of it as at rest."""
        for _ in range(SURFACE_STEPS):      # small steps, each back onto the surface
            _, normal, *_ = self.grip.find_nearest(top)
            upward = (Vector((0, 0, 1)) - normal * normal.z).normalized()
            sideways = upward.cross(normal)
            if sideways.x > 0:              # the right side: the middle is towards -X
                sideways = -sideways
            spot, normal, *_ = self.grip.find_nearest(top + (upward * up + sideways * inward) / SURFACE_STEPS)
            top = spot + normal * self.stands_out
        return top

    def turned(self, turn):
        """The press face with the trigger turned about its switch: where it is, and its rotation. The grip is
        not round about the switch, so the top slides on its arc until it stands out as far as at rest."""
        centre, axis, press_angle = self.arc
        about = Matrix.Rotation(math.radians(turn), 3, "Z")
        def slid(angle):                    # + = out of the case
            slide = Matrix.Rotation(-angle * math.copysign(1, press_angle), 3, axis)
            return self.switch + about @ (centre + slide @ (self.top_rest - centre) - self.switch), about @ slide
        low, high = -SLIDE_LIMIT, SLIDE_LIMIT
        for _ in range(20):
            middle = (low + high) / 2
            if self.above_grip(slid(middle)[0]) > self.stands_out:
                high = middle
            else:
                low = middle
        return slid(middle)

    def reshape(self, fit):
        """The face, seen from the top, keeps its angle to the line from its switch to the press face."""
        placed, rotation = self.turned(fit.turn)
        top = self.over_grip(placed, fit.up, fit.inward)
        def heading(p):
            return math.atan2(p.y - self.switch.y, p.x - self.switch.x)
        self.place(top, Matrix.Rotation(heading(top) - heading(placed), 3, "Z") @ rotation @ self.normal_rest)

    def place(self, top, normal):
        self.top = top
        socket = self.handle.parent.matrix.to_3x3()
        self.handle.location = socket.inverted() @ (top - self.top_rest)
        ahead, tilted, sideways = (normal.dot(v) for v in (self.normal_rest, self.tilt, self.side))
        self.handle.rotation_euler = (math.atan2(tilted, ahead), 0, math.atan2(sideways, math.hypot(ahead, tilted)))

    def points(self):
        return mesh_points(self.right)

    def measure_press(self):
        """The turn about the arc's centre that brings the trigger to its switch, from its 'action' input."""
        a = self.points()
        self.action.default_value = True
        b = self.points()
        self.action.default_value = False
        ca, cb = a.mean(0), b.mean(0)
        U, _, Vt = np.linalg.svd((a - ca).T @ (b - cb))
        M = Vt.T @ np.diag([1, 1, np.sign(np.linalg.det(Vt.T @ U.T))]) @ U.T
        centre = np.linalg.pinv(np.eye(3) - M, rcond=1e-2) @ (cb - M @ ca)
        axis, angle = Matrix(M.tolist()).to_quaternion().to_axis_angle()
        return Vector(centre), axis, angle

    def press(self, press, right, left):
        centre, axis, angle = press
        def turned(amount):
            return Matrix.Translation(centre) @ Matrix.Rotation(angle * amount, 4, axis) @ Matrix.Translation(-centre)
        mirror = Matrix.Scale(-1, 4, (1, 0, 0))
        self.right.matrix_world = turned(right)
        self.left.matrix_world = mirror @ turned(left) @ mirror


def mesh_points(o):
    ev = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    world = np.array(ev.matrix_world)
    ev.to_mesh_clear()
    return co.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3]


def keep_case_whole(D, triggers):
    """At a few exact trigger positions Blender can't cut the openings and leaves out the whole case bottom.
    A nudge too small to see brings it back."""
    for tries in range(CASE_NUDGES + 1):
        if len(mesh_points(D.objects["case_bottom"])):
            return
        for trigger in triggers.values():
            trigger.handle.location.x += CASE_NUDGE_MM
        print("NUDGE", tries + 1, flush=True)
    sys.exit("The case bottom is empty, also after nudging the triggers")


def switches(D):
    """Centre of the R2 and R4 switches on the board."""
    p = mesh_points(D.objects["R2R4"])
    p = p[p[:, 0] > 0]
    middle = (p[:, 1].min() + p[:, 1].max()) / 2
    return {"R2": Vector(p[p[:, 1] > middle].mean(0)), "R4": Vector(p[p[:, 1] < middle].mean(0))}


def press_bumpers(D, right, left):
    for name, side, amount in (("R1", 1, right), ("L1", -1, left)):
        pivot = Vector((side * BUMPER_PIVOT.x, BUMPER_PIVOT.y, 0))
        turn = Matrix.Rotation(-side * BUMPER_TURN * amount, 4, "Z")
        D.objects[name].matrix_world = Matrix.Translation(pivot) @ turn @ Matrix.Translation(-pivot)


def moments():
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    return [float(x) for x in raw[raw.index("-at") + 1].split(",")] if "-at" in raw else None


def main():
    opt, at = A.options(), moments()
    bpy.ops.wm.open_mainfile(filepath=R.BLEND, load_ui=False)
    bpy.context.window.scene = bpy.data.scenes.new("empty")         # not the file's: Blender would work out its live case
    D = bpy.data
    gp = D.node_groups["global"].nodes["global parameters"]
    keep = {k: gp.inputs[k].default_value for k in ("subdivision level", "voxel resolution")}
    R.apply_variant("GripV", next(v for v in R.VARIANTS["GripV"] if v["name"] == VARIANT))
    if opt["quality"] == "low":
        for k, value in keep.items():
            gp.inputs[k].default_value = value
    gp.inputs[R.CASE_BAKE].default_value = False      # live: the openings follow the triggers
    gp.inputs["use rig"].default_value = True

    # Measure the presses in a scene with only the triggers, so the case is not worked out each time.
    small = D.scenes.new("trigger story measure")
    D.objects["parts rig"].animation_data_clear()       # only the handles set here count
    for name in ("R2", "R4", "R2R4", "basemesh GripV", "parts rig"):
        small.collection.objects.link(D.objects[name])
    bpy.context.window.scene = small
    switch = switches(D)
    grip = BVHTree.FromObject(D.objects["basemesh GripV"], bpy.context.evaluated_depsgraph_get())
    triggers = {name: Trigger(D, name, switch[name], grip) for name in ("R2", "R4")}
    presses = {}
    for shape in SHAPES:
        for name, trigger in triggers.items():
            trigger.reshape(getattr(shape, name))
            presses[shape, name] = trigger.measure_press()
            print("TOP", SHAPES.index(shape), name, [round(x, 1) for x in trigger.top], flush=True)

    sc = D.scenes[R.SCENE]
    bpy.context.window.scene = sc
    D.scenes.remove(small)
    cd = D.cameras.new(CAMERA)
    cd.lens, cd.sensor_width, cd.clip_start, cd.clip_end = LENS_MM, SENSOR_MM, 1, 20000
    cam = D.objects.new(CAMERA, cd)
    sc.collection.objects.link(cam)
    sc.collection.objects.link(D.objects["parts rig"])
    sc.camera = cam
    material = D.materials[R.MATERIAL]
    if opt["quality"] == "low":
        grip_quick_look.apply(sc, material)
    elif opt["quality"] == "medium":
        grip_quick_look.apply_medium(sc, material)
    elif not R.enable_gpu():
        sc.cycles.device, sc.cycles.denoiser = "CPU", "OPENIMAGEDENOISE"
    wipe, glow = add_wipe(material)       # after the quality, which clears the material
    sc.cycles.transparent_max_bounces = 24
    bumper = D.objects["parts rig"].pose.bones
    times = at or [i / opt["fps"] for i in range(round(SECONDS * opt["fps"]))]
    picked = range(1, len(times) + 1)
    if opt["frames"]:
        first, last = (int(x) for x in opt["frames"].split("-"))
        picked = range(first, last + 1)
    out = os.environ.get("GRIP_OUT") or os.path.join(R.REPO, "build", "render", "animation", "trigger-story-" + time.strftime("%Y%m%d-%H%M"))
    os.makedirs(out, exist_ok=True)
    print(f"PLAN: {len(picked)} frames, quality {opt['quality']} -> {out}", flush=True)
    start, shown = time.time(), None
    for n in picked:
        t = times[n - 1]
        place_camera(cam, t)
        for socket, value in ((wipe, eased(WIPE_KEYS, t)), (glow, eased(WIPE_GLOW_KEYS, t))):
            if socket.default_value != value:       # setting it, even to the same value, makes Blender redo the material
                socket.default_value = value
        shape = shape_at(t)
        held = max((k for k in SHAPE_KEYS if k[0] <= t), default=(0, REST))[1]     # the last shape reached
        if shape != shown:
            for trigger in triggers.values():
                trigger.press(presses[REST, trigger.name], 0, 0)
                trigger.reshape(getattr(shape, trigger.name))
            longer, further = shape.bumper
            bumper["R1 button X"].location[0] = -longer
            bumper["R1 button height"].location[2] = further
            keep_case_whole(D, triggers)
            R.set_trigger_dirs(D)
            shown = shape
        for name, trigger in triggers.items():
            trigger.press(presses[held, name], press_amount(name, t), press_amount(name.replace("R", "L"), t))
        press_bumpers(D, press_amount("R1", t), press_amount("L1", t))
        sc.render.filepath = os.path.join(out, f"frame_{n:04d}.png")
        bpy.ops.render.render(write_still=True, scene=sc.name)
        print("RENDERED", n, f"{time.time() - start:.0f} s", flush=True)
    print("DONE", len(picked), "frames in", f"{time.time() - start:.0f} s", "->", out, flush=True)
    if not at and not opt["frames"]:
        A.make_mp4(out, opt["fps"])


if __name__ == "__main__":
    main()
