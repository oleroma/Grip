r"""GripV triggers and bumpers, one looping clip in three parts:
  1. the bumpers and triggers are pressed one after another while the camera drops from above to below
  2. the case bottom is wiped away on one side: the triggers slide on their arcs up to their switches
  3. the triggers and bumpers move and change shape to fit other fingers, and the case openings follow

  python tools/render/grip_trigger_story.py [-fps 12] [-quality low|high] [-frames 1-60] [-at 0.5,4.2,7.6]
      -at   only these moments (in seconds), as stills, to check the look
      The other options are those of grip_animation.py. Writes build/render/animation/trigger-story-<date-time>/.

Everything is set from this script frame by frame, in memory: Grip.blend is never saved. It uses the scene
"render" (same parts, lights and material as the pictures) with the case live.
"""
import math
import os
import sys
import time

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
from mathutils import Matrix, Vector

VARIANT = "GripV-standard-cap_knob"
SECONDS = 11.0
CAMERA = "trigger story cam"
LENS_MM, SENSOR_MM = 70, 36
LOW_PERCENT, LOW_SAMPLES = 35, 16       # 560 x 420

# Camera: time, azimuth (0 = straight at the trigger side, + = from the controller's +X side), elevation,
# picture width in mm at the target, target.
CAMERA_KEYS = [
    (0.0, 37, 35, 235, (0, -45, 26)),
    (1.3, 20, 6, 210, (0, -43, 26)),
    (2.4, 14, -14, 175, (4, -40, 24)),
    (3.5, 33, -11, 84, (45, -34, 30)),
    (5.6, 42, -7, 80, (45, -34, 30)),
    (6.9, 8, -26, 164, (0, -40, 24)),
    (9.2, -8, -28, 164, (0, -40, 24)),
    (11.0, 37, 35, 235, (0, -45, 26)),
]

# Presses: part, start, strength. 1 = the real travel to the switch (about 0.7 mm at the trigger).
# Seen from outside that is hardly visible, so it is shown larger there.
PRESS_SECONDS = 0.44
OUTSIDE = 3.2
PRESSES = [
    ("R1", 0.25, 1), ("L1", 0.55, 1), ("R1", 0.95, 1), ("L1", 0.95, 1),
    ("R2", 1.45, OUTSIDE), ("L2", 1.70, OUTSIDE), ("R4", 1.95, OUTSIDE), ("L4", 2.20, OUTSIDE),
    ("R2", 7.20, OUTSIDE), ("L2", 7.20, OUTSIDE), ("R4", 7.45, OUTSIDE), ("L4", 7.45, OUTSIDE),
    ("R2", 8.95, OUTSIDE), ("L2", 8.95, OUTSIDE), ("R4", 9.15, OUTSIDE), ("L4", 9.15, OUTSIDE),
    ("R1", 10.45, 1), ("L1", 10.45, 1),
]
# In the cutaway the triggers first slide out, then all the way in until they touch the switch, never through it.
CUTAWAY_SLIDES = {
    "R2": [(3.3, 0), (3.6, -3), (3.95, 1), (4.1, 1), (4.35, -3), (4.95, -3), (5.25, 1), (5.4, 1), (5.7, 0)],
    "R4": [(3.7, 0), (4.1, -3), (4.45, 1), (4.6, 1), (4.85, -3), (4.95, -3), (5.25, 1), (5.4, 1), (5.7, 0)],
}
BUMPER_PIVOT = Vector((10.0, -9.0, 0.0))    # inner end of the flex arm of R1; it bends about there
BUMPER_TURN = math.radians(2.6)             # about 1.6 mm at the middle of the press face

# The wipe: everything of the case below the seam and beyond this x is hidden.
WIPE_KEYS = [(2.45, 92.0), (3.35, 8.0), (5.55, 8.0), (6.35, 92.0)]
SEAM_Z = 39.95
WIPE_EDGE_MM = 1.1
WIPE_GLOW_KEYS = [(2.45, 3.0), (3.2, 3.0), (3.45, 0.0), (5.45, 0.0), (5.7, 3.0)]   # only while it moves

# Shapes. Triggers: how far the press face moves from where it is (x, y, z in mm, right side; the left mirrors
# it), then how much wider and thicker it gets (mm). Bumper: its press face longer and further out (mm).
REST, REACH, TUCK = "rest", "reach", "tuck"
SHAPES = {
    REST: {"R2": (0, 0, 0, 0, 0), "R4": (0, 0, 0, 0, 0), "bumper": (0, 0)},
    REACH: {"R2": (-8, 7, -5, 4, 0), "R4": (-8, 0, -7, 3, 0), "bumper": (8, 4)},
    TUCK: {"R2": (3, -2, 5, -2, 2), "R4": (3, -5, 5, -2, 2), "bumper": (-7, 0)},
}
SHAPE_KEYS = [(6.1, REST), (7.1, REACH), (7.9, REACH), (8.85, TUCK), (9.6, TUCK), (10.4, REST)]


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


def shape_at(t, what):
    keys = [(time_, SHAPES[name][what]) for time_, name in SHAPE_KEYS]
    return [eased([(time_, value[i]) for time_, value in keys], t) for i in range(len(keys[0][1]))]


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

    def __init__(self, D, name, switch):
        self.name = name
        self.right, self.left = D.objects[name], D.objects[name.replace("R", "L")]
        tree = D.node_groups[f"GripV {name} parameters (rig)"]
        control = tree.nodes["button top control"]
        for path in ('nodes["button top control"].inputs[0].default_value', 'nodes["button top control"].inputs[2].default_value'):
            tree.driver_remove(path)            # the rig's handles; this script sets the values itself
        self.top, self.normal = control.inputs["button top"], control.inputs["face normal"]
        self.top_rest = Vector(control.inputs["original button top"].default_value)
        self.normal_rest = Vector(control.inputs["original face normal"].default_value)
        values = D.node_groups[f"GripV {name} parameters"].nodes[f"GripV {name} parameters"].inputs
        self.action, self.width, self.height = values["action"], values["width"], values["trigger height"]
        self.width_rest, self.height_rest = self.width.default_value, self.height.default_value
        self.switch = switch

    def reshape(self, shape):
        """The face, seen from the top, keeps its angle to the line from its switch to the press face."""
        x, y, z, wider, thicker = shape
        self.width.default_value = self.width_rest + wider
        self.height.default_value = self.height_rest + thicker
        top = self.top_rest + Vector((x, y, z))
        def heading(p):
            return math.atan2(p.y - self.switch.y, p.x - self.switch.x)
        self.top.default_value = top
        self.normal.default_value = Matrix.Rotation(heading(top) - heading(self.top_rest), 3, "Z") @ self.normal_rest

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
    for name in ("R2", "R4", "R2R4"):
        small.collection.objects.link(D.objects[name])
    bpy.context.window.scene = small
    switch = switches(D)
    triggers = {name: Trigger(D, name, switch[name]) for name in ("R2", "R4")}
    presses = {}
    for shape in SHAPES:
        for name, trigger in triggers.items():
            trigger.reshape(SHAPES[shape][name])
            presses[shape, name] = trigger.measure_press()
            print("PRESS", shape, name, f"{math.degrees(presses[shape, name][2]):.2f} deg", flush=True)

    sc = D.scenes[R.SCENE]
    bpy.context.window.scene = sc
    D.scenes.remove(small)
    cd = D.cameras.new(CAMERA)
    cd.lens, cd.sensor_width, cd.clip_start, cd.clip_end = LENS_MM, SENSOR_MM, 1, 20000
    cam = D.objects.new(CAMERA, cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    wipe, glow = add_wipe(D.materials[R.MATERIAL])
    sc.cycles.transparent_max_bounces = 24
    bumper = D.node_groups["GripV lever R1L1 (rig)"]
    longer, further = (bumper.nodes[f"move: {n}"] for n in ("button front shift X", "bumper button height"))
    for node in (longer, further):
        bumper.driver_remove(f'nodes["{node.name}"].outputs[0].default_value')
    if not R.enable_gpu():
        sc.cycles.device, sc.cycles.denoiser = "CPU", "OPENIMAGEDENOISE"
    if opt["quality"] == "low":
        sc.render.resolution_percentage = LOW_PERCENT
        sc.cycles.samples, sc.cycles.adaptive_min_samples = LOW_SAMPLES, 8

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
        shape = {what: shape_at(t, what) for what in SHAPES[REST]}
        held = max((k for k in SHAPE_KEYS if k[0] <= t), default=(0, REST))[1]     # the last shape reached
        if shape != shown:
            for trigger in triggers.values():
                trigger.press(presses[REST, trigger.name], 0, 0)
                trigger.reshape(shape[trigger.name])
            longer.outputs[0].default_value, further.outputs[0].default_value = shape["bumper"]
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
