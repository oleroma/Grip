r"""Looping animation (13.5 s) of the GripV face buttons, D-pad and caps: pressed in rhythm, cut open to show the
shafts working under the caps, then reshaped live (height, dome, size with its case hole, arrow or round D-pad).

  python tools/render/grip_buttons_animation.py [-fps 12] [-quality test|low|high] [-frames 1-60]
      Same options as grip_animation.py, without -setup: nothing is ever saved in Grip.blend. Quality "test" is
      480x360, for a quick look without a graphics card.
      Writes build/render/animation/buttons-<date-time>/frame_####.png, animation.mp4 and animation.webp.

Every shape is made by Grip.blend's own node groups. The script sets the values of "GripV abxy parameters" and
"GripV dpad parameters" for one part at a time and copies the resulting mesh into a stand-in object, so each cap can
be at its own point of a change and move on its own. The lights, material and settings are those of the scene "render".

What to edit: the timeline below (times in s), with PRESSES, the *_KEYS tracks and CAMERA_KEYS.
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
import grip_render as R
import grip_animation as A        # options, mp4 and webp
from mathutils import Matrix, Vector

SCENE = "buttons animation"
OUT_PREFIX = "buttons-"
VARIANT = "GripV-standard-cap_knob"
SECONDS = 13.5

FAMILIES = {"abxy": "abxy caps", "dpad": "dpad caps", "select": "select caps", "home": "home cap"}   # shaft family: caps
DPAD = ["dpad cap up", "dpad cap right", "dpad cap down", "dpad cap left"]
ABXY = ["abxy cap up", "abxy cap right", "abxy cap down", "abxy cap left"]
SELECT = ["select cap top left", "select cap top right", "select cap down right", "select cap down left"]
RIPPLE = ["dpad cap left", "dpad cap up", "dpad cap down", "dpad cap right",       # left to right
          "abxy cap left", "abxy cap up", "abxy cap down", "abxy cap right"]
RIPPLE_STEP = 0.07               # s between neighbours when a change runs across the caps

# ---- presses: cap -> [(time, how long it is held)]
TRAVEL = 1.1                     # mm a button goes down
PRESS_DOWN, PRESS_UP = 0.09, 0.22


def in_turn(caps, start, step, hold=0.08):
    return [(cap, start + i * step, hold) for i, cap in enumerate(caps)]


PRESSES = (
    in_turn(DPAD, 0.7, 0.22) + in_turn(ABXY, 1.6, 0.2) + in_turn(SELECT, 2.4, 0.1) + [("home cap", 2.8, 0.1)]
    + [("abxy cap left", 4.6, 0.25), ("abxy cap right", 5.15, 0.25), ("abxy cap left", 5.75, 0.3), ("abxy cap right", 5.75, 0.3)]
    + in_turn(RIPPLE, 12.55, 0.05, 0.03)
)

# ---- shape: value added to the one in Grip.blend. "spring" overshoots a little, "ease" does not.
HEIGHT_KEYS = [(7.3, 0.0), (7.8, 3.4), (8.5, 3.4), (9.0, 2.4), (11.8, 2.4), (12.2, 0.0)]
DOME_KEYS = [(8.5, 0.0), (9.0, 1.4), (11.8, 1.4), (12.2, 0.0)]                  # cap bevel
SIZE_KEYS = [(9.3, 0.0), (9.9, 1.3), (10.3, 1.3), (10.9, -1.5), (11.2, -1.5), (11.7, 0.0)]   # ABXY only; the case hole follows
HOPS = [(9.4, 0.75), (10.85, 0.75)]     # the D-pad caps jump off (start, length) and land in the other shape
HOP_HEIGHT = 13.0
HOP_TURN = math.pi / 2

# ---- section: everything in front of this Y is cut away
CUT_KEYS = [(3.2, -96.0), (4.3, -31.01), (6.4, -31.01), (7.2, -96.0)]

# ---- camera: time, target, direction from the target to the camera, width of the picture in mm at the target
CAMERA_KEYS = [
    (0.0, (0, -46, 36), (-0.45, -1.0, 0.95), 205),
    (0.9, (0, -32, 57), (-0.30, -1.0, 0.75), 143),
    (2.9, (2, -32, 57), (-0.05, -1.0, 0.70), 140),
    (4.2, (49, -31, 53), (-0.30, -1.0, 0.42), 52),
    (6.3, (49, -31, 53), (0.12, -1.0, 0.34), 47),
    (7.4, (2, -32, 59), (0.10, -1.0, 0.72), 142),
    (9.6, (0, -32, 61), (-0.20, -1.0, 0.66), 140),
    (12.5, (0, -32, 58), (-0.42, -1.0, 0.80), 143),
    (13.5, (0, -46, 36), (-0.45, -1.0, 0.95), 205),
]
LENS, SENSOR = 70, 36
LIGHT_QUALITY = {"test": (30, 16, 8), "low": (50, 24, 8)}     # resolution percent of 1600x1200, samples, fewest samples


# ---------------------------------------------------------------- timing

def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def spring(x):
    """0 to 1 with a small overshoot that settles by the end."""
    x = min(max(x, 0.0), 1.0)
    return 1 - math.exp(-6 * x) * math.cos(2.5 * math.pi * x) if x < 1 else 1.0


def track(keys, t, curve=ease):
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, a), (t1, b) in zip(keys, keys[1:]):
        if t < t1:
            return a + (b - a) * curve((t - t0) / (t1 - t0))
    return keys[-1][1]


def press_depth(cap, t):
    depth = 0.0
    for name, start, hold in PRESSES:
        if name != cap or t < start:
            continue
        up = start + PRESS_DOWN + hold
        depth = max(depth, ease((t - start) / PRESS_DOWN) if t < up else 1 - ease((t - up) / PRESS_UP))
    return depth * TRAVEL


def hop(cap, t):
    """(height, turn, landed or falling in the round shape) of a D-pad cap."""
    round_shape, lift, turn = False, 0.0, 0.0
    delay = DPAD.index(cap) * RIPPLE_STEP
    for i, (start, length) in enumerate(HOPS):
        x = (t - start - delay) / length
        if x >= 0.5:
            round_shape = i % 2 == 0
        if 0 < x < 1:
            lift = HOP_HEIGHT * 4 * x * (1 - x)
            turn = HOP_TURN * ease(x)
    return lift, turn, round_shape


def dpad_holes_round(t):
    """The holes change while every cap is in the air."""
    middle = [start + length / 2 + 1.5 * RIPPLE_STEP for start, length in HOPS]
    return middle[0] <= t < middle[1]


def camera_at(t):
    keys = [(k, Vector(target), Vector(d).normalized(), width) for k, target, d, width in CAMERA_KEYS]
    for a, b in zip(keys, keys[1:]):
        if t <= b[0]:
            x = ease((t - a[0]) / (b[0] - a[0]))
            return a[1].lerp(b[1], x), a[2].lerp(b[2], x).normalized(), a[3] * (b[3] / a[3]) ** x
    return keys[-1][1:]


# ---------------------------------------------------------------- shapes

def bundle(D, family):
    name = f"GripV {family} parameters"
    return D.node_groups[name].nodes[name].inputs


class Shapes:
    """Meshes of parts for given values of their node groups, each made once."""

    def __init__(self, D):
        self.D, self.cache, self.scenes = D, {}, {}
        self.saved = {(f, k): bundle(D, f)[k].default_value for f in ("abxy", "dpad")
                      for k in ("button height", "cap bevel", "caps additional size", "custom cap")}

    def scene(self, name):
        """One scratch scene per part, so a change recomputes only the part that is asked for."""
        if name not in self.scenes:
            sc = self.D.scenes.new("shape " + name)
            sc.collection.objects.link(self.D.objects[name])
            self.scenes[name] = sc
        return self.scenes[name]

    def mesh(self, name, changes=()):
        """changes: ((family, input, value added, or the new value of a tick), ...)"""
        changes = tuple((f, k, v if isinstance(v, bool) else round(v, 3)) for f, k, v in changes)
        key = (name, changes)
        if key not in self.cache:
            for (f, k), v in self.saved.items():
                bundle(self.D, f)[k].default_value = v
            for f, k, v in changes:
                bundle(self.D, f)[k].default_value = v if isinstance(v, bool) else self.saved[f, k] + v
            bpy.context.window.scene = self.scene(name)
            dg = bpy.context.evaluated_depsgraph_get()
            ev = self.D.objects[name].evaluated_get(dg)
            me = self.D.meshes.new_from_object(ev, depsgraph=dg)
            me.transform(ev.matrix_world)
            self.cache[key] = me
        return self.cache[key]


def centre(me):
    xs, ys = [v.co.x for v in me.vertices], [v.co.y for v in me.vertices]
    return Vector(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, 0))


def closed(me):
    """True when every edge has two faces: only such a mesh can be cut cleanly."""
    uses = [0] * len(me.edges)
    for loop in me.loops:
        uses[loop.edge_index] += 1
    return all(n == 2 for n in uses)


class Stage:
    """The scene with the stand-ins: one object per part, coloured like the scene "render", with the section cut."""

    def __init__(self, D):
        self.D, self.parts = D, {}
        src = D.scenes[R.SCENE]
        sc = self.scene = D.scenes.new(SCENE)
        for k in ("system", "scale_length", "length_unit"):
            setattr(sc.unit_settings, k, getattr(src.unit_settings, k))
        R.render_settings(sc)
        sc.world = src.world
        sc.collection.children.link(D.collections[R.STAGE])
        sc.view_layers[0].material_override = src.view_layers[0].material_override
        self.box = D.objects.new("section box", box_mesh(D))
        self.box.hide_render = True
        sc.collection.objects.link(self.box)
        cd = D.cameras.new(SCENE)
        cd.lens, cd.sensor_width, cd.clip_start, cd.clip_end = LENS, SENSOR, 1, 20000
        self.camera = D.objects.new(SCENE, cd)
        sc.collection.objects.link(self.camera)
        sc.camera = self.camera

    def add(self, name, me, colour, direction):
        o = self.D.objects.new("anim " + name, me)
        if closed(me):
            cut = o.modifiers.new("section", "BOOLEAN")
            cut.operation, cut.object, cut.solver = "DIFFERENCE", self.box, "MANIFOLD"
        m = o.modifiers.new(R.TAGS, "NODES"); m.node_group = self.D.node_groups[R.TAGS]
        R.set_input(m, "Colour", float(colour))
        R.set_input(m, "Layer direction", direction)
        m = o.modifiers.new(R.SMOOTH, "NODES"); m.node_group = self.D.node_groups[R.SMOOTH]
        R.set_input(m, "Angle", math.radians(R.SMOOTH_ANGLE))
        R.set_input(m, "Ignore Sharpness", True)
        self.scene.collection.objects.link(o)
        self.parts[name] = o
        return o

    def cut_at(self, y):
        on = y > CUT_KEYS[0][1]
        self.box.location.y = y
        for o in self.parts.values():
            cut = o.modifiers.get("section")
            if cut:
                cut.show_viewport = cut.show_render = on
            else:                    # open board parts and the lower triggers: out of sight here, left out if in the way
                o.hide_render = on and min(v.co.y for v in o.data.vertices) < y

    def look(self, t):
        target, d, width = camera_at(t)
        self.camera.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        self.camera.location = target + d * (width * LENS / SENSOR)


def box_mesh(D):
    """A big box whose back face is at the object's Y."""
    me = D.meshes.new("section box")
    x, y, z = 300, -300, 300
    co = [(-x, y, -z), (x, y, -z), (x, 0, -z), (-x, 0, -z), (-x, y, z), (x, y, z), (x, 0, z), (-x, 0, z)]
    me.from_pydata(co, [], [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])
    return me


def lines_move_with_parts(D):
    """The material places its print lines by world position; a part that moves would slide under them. The
    stand-ins' own coordinates are their rest position, so those give the same picture and stay put."""
    nt = D.materials[R.MATERIAL].node_tree
    own = nt.nodes.new("ShaderNodeTexCoord")
    for link in [l for l in nt.links if l.from_node.type == "NEW_GEOMETRY" and l.from_socket.name == "Position"]:
        ray_start = link.to_node.type == "VECT_MATH" and link.to_node.operation == "ADD"
        if not ray_start:            # the Raycast nodes do need the world position
            nt.links.new(own.outputs["Object"], link.to_socket)


# ---------------------------------------------------------------- the clip

def build(D):
    shapes, stage = Shapes(D), Stage(D)
    lines_move_with_parts(D)
    hidden = {e.get("grip_leaf") for e in D.collections[R.PARTS].objects if e.hide_render}
    shafts = {f"{family} button" for family in FAMILIES}
    for leaf, colour, direction, _offset in R.LEAVES:
        if leaf in hidden:
            continue
        for o in D.collections[leaf].all_objects:
            if o.type != "MESH" or o.hide_render or o.name in shafts or o.name in stage.parts:
                continue
            me = shapes.mesh(o.name)
            if me.vertices:
                stage.add(o.name, me, colour, direction or R.largest_flat_normal(o))
    for family, caps in FAMILIES.items():             # one shaft under every cap
        shaft = shapes.mesh(f"{family} button")
        for cap in D.collections[caps].objects:
            me = shaft.copy()
            me.transform(Matrix.Translation(centre(shapes.mesh(cap.name)) - centre(shaft)))
            stage.add("shaft " + cap.name, me, 1, R.Z)
    return shapes, stage


def pose(D, shapes, stage, t):
    for family, caps in FAMILIES.items():
        for name in [o.name for o in D.collections[caps].objects]:
            cap, depth = stage.parts[name], press_depth(name, t)
            stage.parts["shaft " + name].location.z = -depth
            cap.location = (0, 0, -depth)
            cap.rotation_euler.z = 0
            if name not in RIPPLE:
                continue
            late = t - RIPPLE.index(name) * RIPPLE_STEP
            changes = [(family, "button height", track(HEIGHT_KEYS, late, spring)), (family, "cap bevel", track(DOME_KEYS, late))]
            if family == "abxy":
                changes.append((family, "caps additional size", track(SIZE_KEYS, t)))
            else:
                lift, turn, round_shape = hop(name, t)
                changes.append((family, "custom cap", not round_shape))
                cap.data = shapes.mesh(name, changes)
                turn_about(cap, centre(shapes.mesh(name)), turn)
                cap.location.z += lift
            cap.data = shapes.mesh(name, changes)
    stage.parts["case_top"].data = shapes.mesh("case_top", [
        ("abxy", "caps additional size", track(SIZE_KEYS, t)), ("dpad", "custom cap", not dpad_holes_round(t))])
    stage.cut_at(track(CUT_KEYS, t))
    stage.look(t)


def turn_about(o, c, angle):
    """Turn a stand-in about the vertical through c (its mesh is at its place on the board, not at its origin)."""
    o.rotation_euler.z = angle
    x, y = c.x * math.cos(angle) - c.y * math.sin(angle), c.x * math.sin(angle) + c.y * math.cos(angle)
    o.location.x, o.location.y = c.x - x, c.y - y


def main():
    opt = A.options()
    bpy.ops.wm.open_mainfile(filepath=R.BLEND, load_ui=False)
    D = bpy.data
    v = next(v for v in R.VARIANTS["GripV"] if v["name"] == VARIANT)
    gp = D.node_groups["global"].nodes["global parameters"]
    keep = {k: gp.inputs[k].default_value for k in ("subdivision level", "voxel resolution")}
    R.apply_variant("GripV", v)
    if opt["quality"] in LIGHT_QUALITY:                       # the file's own (lighter) subdivision
        for k, val in keep.items():
            gp.inputs[k].default_value = val
    gp.inputs[R.CASE_BAKE].default_value = False      # the case is live: its button holes change
    shapes, stage = build(D)
    sc = stage.scene
    if not R.enable_gpu():
        sc.cycles.device = "CPU"
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    if opt["quality"] in LIGHT_QUALITY:
        percent, sc.cycles.samples, sc.cycles.adaptive_min_samples = LIGHT_QUALITY[opt["quality"]]
        sc.render.resolution_percentage = percent
    count = round(SECONDS * opt["fps"])
    first, last = (int(x) for x in opt["frames"].split("-")) if opt["frames"] else (1, count)
    out = os.path.join(R.REPO, "build", "render", "animation", OUT_PREFIX + time.strftime("%Y%m%d-%H%M"))
    os.makedirs(out, exist_ok=True)
    start = time.time()
    print(f"PLAN: frames {first}-{last} at {opt['fps']} fps, quality {opt['quality']} -> {out}", flush=True)
    for n in range(first, last + 1):
        pose(D, shapes, stage, (n - 1) / opt["fps"])
        bpy.context.window.scene = sc
        sc.render.filepath = os.path.join(out, f"frame_{n:04d}.png")
        bpy.ops.render.render(write_still=True, scene=sc.name)
        print("RENDERED", n, f"{time.time() - start:.0f} s", flush=True)
    print("DONE", last - first + 1, "frames in", f"{time.time() - start:.0f} s", "->", out, flush=True)
    A.make_mp4(out, opt["fps"])


if __name__ == "__main__":
    main()
