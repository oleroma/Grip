r"""The GripV sticks in one looping clip: how they tilt, what is inside, and what can be changed on them.

  python tools/render/grip_stick_story.py [-fps 12] [-quality low|medium|high] [-frames 1-60 | 10,50,90]
      Same options as grip_animation.py. -quality low is a quick look in plain colours, medium smooth plastic in the
      full light, high the printed plastic.
      Grip.blend is opened and never saved. Writes build/render/animation/stick-story-<date-time>/
      frame_####.png, animation.mp4 and animation.webp.

The story, in seconds (see SHOTS):
  1 tilt      both sticks roll round their full range
  2 inside    the front of the case top lifts away; the neck of the stick alone sets how far it can tilt:
              18, 10 and 20 degrees in the same hole, with a counter that rolls along. Then the stick lifts off its module
  3 change    the left stick grows, its round top goes from a dome to a bowl, then square tops, gently curved
  4 family    six versions fan out of the hole and fold back into one

Every part is baked once to a plain mesh in the look of the scene "render", so it can move freely. Only the
left stick is made again on each frame where a value changes.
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
import grip_quick_look as Q       # the low and medium quality
from mathutils import Matrix, Vector

VARIANT = "GripV-standard-cap_knob"
VALUES = "GripV stick L parameters"
QUICK = {"low": Q.apply, "medium": Q.apply_medium}     # high: the render material and settings as they are
BUTTON, DARK = 1, 2                        # colour indexes, see grip_render.COLOURS

PIVOT_Z = 45.2                             # the joystick modules turn about this height
PIVOT_L = Vector((-23.5, -52.5, PIVOT_Z))
PIVOT_R = Vector((34.0, -52.0, PIVOT_Z))
SHAFT_Z, SHAFT_REACH = 52.0, 6.0           # the module's shaft: what is above its box, this near the pivot
CUT_Y = -52.5                              # the section goes through the left stick
TOP = {"case top", "home cap", "abxy caps", "select caps", "dpad caps", "home", "abxy", "select", "dpad",
       "capacitive"}                       # what comes off with the case top; only these are cut
FAR = 400.0
BENT_AREA, BENT_ANGLE = 1.0, 14.0          # mm2 and degrees: more than the smoothing itself bends a face

SECONDS = 27.5
SHOTS = {"inside": 2.8, "range": 5.8, "opened": 11.4, "change": 14.5, "family": 23.1}   # start of each shot after the first


# ---------------------------------------------------------------- the motion

def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * x * (x * (6 * x - 15) + 10)


def track(t, keys):
    """Eased value at t between (time, value) keys; values are numbers or tuples."""
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, a), (t1, b) in zip(keys, keys[1:]):
        if t < t1:
            f = ease((t - t0) / (t1 - t0))
            if isinstance(a, tuple):
                return tuple(x + (y - x) * f for x, y in zip(a, b))
            return a + (b - a) * f
    return keys[-1][1]


# Camera: (time, (target x, y, z, turn from -Y in degrees, height angle in degrees, picture width in mm))
CAMERA_KEYS = [
    (0.0, (3, -48, 58, -32, 40, 118)),
    (3.0, (3, -48, 58, -14, 36, 112)),
    (3.3, (0, -49, 58, -12, 34, 108)),
    (4.4, (-19, -52, 55, -10, 20, 62)), (5.6, (-20, -52, 57, -4, 18, 62)),
    (11.3, (-21, -52, 57, 4, 18, 62)),
    (13.1, (-21, -52, 58, 14, 18, 72)),
    (14.7, (-23, -52, 60, -26, 38, 60)),
    (15.9, (-23, -52, 62, -30, 26, 54)),
    (17.3, (-23, -52, 62, -38, 24, 54)),
    (18.7, (-23, -52, 60, -30, 52, 52)), (19.5, (-23, -52, 60, -26, 52, 52)),
    (20.5, (-23, -52, 61, -34, 34, 56)),
    (22.7, (-23, -52, 60, -52, 38, 58)),
    (23.7, (-22, -50, 74, -20, 30, 130)),
    (25.5, (-22, -50, 74, 4, 30, 130)),
    (SECONDS, (3, -48, 58, -32, 40, 118)),
]

# Tilt of the sticks: (time, (share of the range, direction in degrees)). Direction 0 = right, 90 = away.
TILT_L = [
    (0.2, (0, -90)), (0.6, (1, -90)), (2.3, (1, 270)), (2.8, (0, 270)),
    (4.1, (0, 0)), (4.4, (1, 0)), (11.2, (1, 0)), (11.5, (0, 0)),     # leans on the hole edge; see CIRCLES
    (16.5, (0, 0)), (16.8, (0.7, 0)), (17.1, (-0.7, 0)), (17.4, (0, 0)),
    (18.7, (0, -90)), (19, (0.6, -120)), (19.35, (0.6, -60)), (19.65, (0, -90)),
    (26.4, (0, 90)), (26.7, (0.6, 90)), (27.1, (0, 90)),
]
TILT_R = [
    (0.0, (0, 90)), (0.5, (1, 90)), (2.2, (1, -270)), (2.6, (0, -270)),
    (26.4, (0, 90)), (26.7, (0.6, 90)), (27.1, (0, 90)),
]
# Quick full circles of the left stick along the hole edge, at 18, 10 and 20 degrees: (from, to).
CIRCLES = [(4.4, 5.8), (7.0, 8.4), (9.8, 11.2)]
TURNS, TURN_RAMP = 2, 0.15                                          # circles each time; share of it to get up to speed
LID = [(2.8, 0), (3.7, 1), (13.5, 1), (14.4, 0)]                    # the cut-off front of the case top
LID_MOVE = Vector((0, -25, 120))
TOP_OFF = [(11.4, 0), (12, 60), (13.1, 60), (13.8, 0)]              # mm the rest of the case top lifts
PULL_OFF = [(11.8, 0), (12.25, 12), (12.65, 12), (13.1, 0)]           # mm the left stick lifts off its module
PULL_TURN = [(11.85, 0), (13, 360)]

# Changes of the left stick. It stays on its module: at each switch it ducks and shrinks in a fast turn, the
# menus change at the lowest point, and it springs up in its new shape.
SWITCHES = [17.9, 20.0, 21.4, 22.8]
TURN_HALF = 0.36                                                     # s from the start of the turn to the switch
DUCK = [(-0.3, 0), (-0.05, -1), (0.05, -1), (0.28, 0.35), (0.5, 0)]  # (s from the switch, share)
DUCK_MM = {"stick heght": 3.0, "stick top radius": 2.2}
MENU_KEYS = {                                                        # None: as the file has it
    "top shape": [(20, "square"), (22.8, None)],
    "texture type": [(20, "grid"), (22.8, None)],
    "top curvature": [(17.9, "concave"), (20, "convex"), (21.4, "concave"), (22.8, None)],
}
# Added to the value in the file. The curvature offsets are as far as the tops stay clean: a round top takes a
# deep dome and bowl, a square one only a little (its corners fold and tear beyond that).
NUMBER_KEYS = {
    "stick heght": [(14.6, 0), (15, 6), (15.2, 6), (15.6, 0)],
    "stick top radius": [(14.9, 0), (15.3, 1.5), (15.6, 1.5), (16, 0), (18, 0), (18.4, 0.8), (19.6, 0.8), (20, 0)],
    "icosahedron curvature offset": [(15.7, 0), (16.5, 7), (17, 7), (17.8, -3), (18, -3), (18.8, 6.5),
                                     (19.4, 6.5), (19.8, 0)],
    "grid curvature offset": [(20.2, -4), (20.7, 4), (20.9, 4), (21.35, -4), (21.6, -8), (22.1, -1), (22.3, -1),
                              (22.7, -8), (22.9, 0)],
}

# The tilt range, added to the 18 degrees in the file. It changes between the circles.
RANGE_KEYS = [(5.9, 0), (6.9, -8), (8.5, -8), (9.7, 2), (11.6, 2), (11.9, 0)]

# The counter next to the stick shows the range: its digits roll like the wheels of a mechanical counter.
COUNTER_KEYS = [(4.1, 0.0), (4.4, 1.0), (11.2, 1.0), (11.5, 0.0)]    # its size: it grows in and shrinks away
COUNTER_PLACE, COUNTER_FONT = Vector((-4.0, -52.5, 73.0)), os.path.join(R.REPO, "blender", "fonts", "Rubik-Bold.ttf")
DIGIT_SIZE, DIGIT_DEPTH = 10.0, 1.2
TENS_X, ONES_X, DEGREE_X = -6.4, 0.6, 6.4
WHEEL_RADIUS, WHEEL_STEP, WHEEL_OPEN = 6.5, 55.0, 48.0               # mm, degrees between digits, degrees in view

# The family: (menus, values added). They fan out from left to right behind the stick in the hole.
FAMILY = [
    ({"top shape": "square", "texture type": "grid", "top curvature": "concave"}, {}),
    ({"top shape": "circle", "texture type": "grid", "top curvature": "convex"}, {"stick heght": 5}),
    ({"top shape": "square", "texture type": "icosahedron", "top curvature": "convex"}, {"stick top radius": 1.5}),
    ({"top shape": "circle", "texture type": "icosahedron", "top curvature": "concave"}, {"stick top radius": 2.0}),
    ({"top shape": "square", "texture type": "grid", "top curvature": "flat"}, {"stick heght": 4}),
    ({"top shape": "circle", "texture type": "icosahedron", "top curvature": "flat"}, {"stick top radius": -1.0}),
]
FAN_RADIUS, FAN_DEGREES, FAN_RISE = 45.0, 160.0, 17.0
FAN_START = 4.0          # mm above the pivot, inside the cap of the stick in the hole
FAN_STAGGER = 0.09


def tilt_matrix(pivot, share, direction, limit):
    a = math.radians(direction)
    axis = Vector((-math.sin(a), math.cos(a), 0))
    return Matrix.Translation(pivot) @ Matrix.Rotation(math.radians(share * limit), 4, axis) @ Matrix.Translation(-pivot)


def lift_matrix(pivot, up, turn):
    return (Matrix.Translation(pivot + Vector((0, 0, up))) @ Matrix.Rotation(math.radians(turn), 4, "Z")
            @ Matrix.Translation(-pivot))


def twirl(t):
    """Turn of the left stick in degrees, a full one round each switch."""
    return sum(360 * ease((t - at + TURN_HALF) / (2 * TURN_HALF)) for at in SWITCHES)


def range_at(t):
    """What is added to the tilt range at t; gentler than the other keys, so the counter doesn't race."""
    for (t0, a), (t1, b) in zip(RANGE_KEYS, RANGE_KEYS[1:]):
        if t0 <= t < t1:
            x = (t - t0) / (t1 - t0)
            return a + (b - a) * x * x * (3 - 2 * x)
    return 0


def values_at(t):
    """What to add to the left stick's values at t."""
    added = {k: track(t, keys) for k, keys in NUMBER_KEYS.items()}
    duck = sum(track(t - at, DUCK) for at in SWITCHES)
    for k, mm in DUCK_MM.items():
        added[k] += mm * duck
    added["range degrees"] = range_at(t)
    return added


def counter_matrix(t, x, steps):
    """Where a sign of the counter is at t: x mm from its middle, `steps` digits away from the front of its wheel.
    None: out of view."""
    size = track(t, COUNTER_KEYS)
    angle = steps * WHEEL_STEP
    if size <= 0 or abs(angle) >= WHEEL_OPEN:
        return None
    turn = track(t, CAMERA_KEYS)[3]
    fade = min(1.0, 2.2 * (1 - abs(angle) / WHEEL_OPEN))
    return (Matrix.Translation(COUNTER_PLACE) @ Matrix.Rotation(math.radians(turn), 4, "Z") @ Matrix.Scale(size, 4)
            @ Matrix.Translation((x, WHEEL_RADIUS, 0)) @ Matrix.Rotation(math.radians(angle), 4, "X")
            @ Matrix.Translation((0, -WHEEL_RADIUS, 0)) @ Matrix.Scale(fade, 4))


def wheel_steps(value, digit):
    """(ones, tens): how many digits `digit` is away from the front of each wheel when the counter shows `value`.
    The wheels rest a little on each number, and the tens wheel moves only while the ones go from 9 to 0."""
    near = math.floor(value + 0.5)
    value = near + 4 * (value - near) ** 3
    tens = value // 10 + max(0.0, value % 10 - 9)
    return (digit - value + 5) % 10 - 5, digit - tens


def circling(t):
    """Degrees the left stick has gone round the hole edge at t: an even speed, with a short start and stop."""
    for begin, end in CIRCLES:
        if begin < t < end:
            x = (t - begin) / (end - begin)
            top = 1 / (1 - TURN_RAMP)                               # speed between the ramps
            from_end = min(x, 1 - x)
            done = top * from_end ** 2 / (2 * TURN_RAMP) if from_end < TURN_RAMP else top * (from_end - TURN_RAMP / 2)
            return 360 * TURNS * (done if x < 0.5 else 1 - done)
    return 0.0


def fan_matrix(i, t):
    """Where version i of the family is at t, or None while it is folded away."""
    out = SHOTS["family"] + FAN_STAGGER * i
    back = SHOTS["family"] + 2.35 + FAN_STAGGER * i
    f = track(t, [(out, 0.0), (out + 0.7, 1.0), (back, 1.0), (back + 0.6, 0.0)])
    if f <= 0:
        return None
    angle = math.radians(90 + FAN_DEGREES * (0.5 - i / (len(FAMILY) - 1)))
    bob = 1.2 * math.sin(3.0 * (t - out) + i)
    up, side = 1 - (1 - f) ** 3, f ** 1.5         # up first, then to the side, so no stick cuts through the case
    height = FAN_RISE + math.sin(angle) * FAN_RADIUS * 0.75 + bob
    place = Vector((math.cos(angle) * FAN_RADIUS * side, 6 * side, FAN_START + (height - FAN_START) * up))
    size = 0.3 + 0.7 * f
    return (Matrix.Translation(PIVOT_L + place) @ Matrix.Rotation(math.radians(25 * f), 4, "X")
            @ Matrix.Rotation(math.radians(200 * (t - out)), 4, "Z") @ Matrix.Scale(size, 4) @ Matrix.Translation(-PIVOT_L))


# ---------------------------------------------------------------- baked parts

def moving_material(D):
    """The render material, with its maps and layer lines tied to each object instead of the world, so they
    travel with a part that moves. The parts are baked with their origin at the world origin."""
    mat = D.materials[R.MATERIAL].copy()
    nt = mat.node_tree
    N, L = nt.nodes, nt.links

    def convert(socket, kind, source, target, keep=lambda node: False):
        links = [l for l in socket.links if not keep(l.to_node)]
        if not links:
            return
        n = N.new("ShaderNodeVectorTransform")
        n.vector_type, n.convert_from, n.convert_to = kind, source, target
        ends = [l.to_socket for l in links]
        for end in ends:
            L.new(n.outputs[0], end)
        L.new(socket, n.inputs[0])

    ray_start = {l.from_node for n in N if n.bl_idname == "ShaderNodeRaycast" for l in n.inputs["Position"].links}
    ray_dirs = {l.from_node for n in N if n.bl_idname == "ShaderNodeRaycast" for l in n.inputs["Direction"].links}
    into_part = {l.from_node for n in ray_start for i in n.inputs for l in i.links}
    for n in [n for n in N if n.bl_idname == "ShaderNodeNewGeometry"]:
        convert(n.outputs["Position"], "POINT", "WORLD", "OBJECT", lambda to: to in ray_start)
        convert(n.outputs["True Normal"], "NORMAL", "WORLD", "OBJECT", lambda to: to in into_part)
    for n in ray_dirs:
        convert(n.outputs["Vector"], "VECTOR", "OBJECT", "WORLD")
    return mat


def bake(o, dg, colour, direction):
    """The evaluated object as a plain mesh in world coordinates, tagged for the render material."""
    ev = o.evaluated_get(dg)
    me = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=dg)
    if me is None or not me.polygons:
        return None
    me.transform(ev.matrix_world)
    return tag(me, colour, direction)


def tag(me, colour, direction):
    count = len(me.polygons)
    if colour >= 0:
        colours = [float(colour)] * count
    else:                                   # board parts: by their material
        index = {"led": 6.0, "pcb": 4.0}
        by_slot = [index.get((m.name if m else "").split(".")[0], 5.0) for m in me.materials] or [5.0]
        colours = [by_slot[min(p.material_index, len(by_slot) - 1)] for p in me.polygons]
    for name, kind, domain in (("grip_color", "FLOAT", "FACE"), ("grip_layer_dir", "FLOAT_VECTOR", "POINT")):
        if name in me.attributes:
            me.attributes.remove(me.attributes[name])
        me.attributes.new(name, kind, domain)
    me.attributes["grip_color"].data.foreach_set("value", colours)
    me.attributes["grip_layer_dir"].data.foreach_set("vector", list(direction) * len(me.vertices))
    me.shade_smooth()
    me.set_sharp_from_angle(angle=math.radians(R.SMOOTH_ANGLE))
    # A sliver on the edge of a big flat face can bend the shading over the whole face: such faces are flat.
    normals = me.corner_normals
    bent = [p for p in me.polygons if p.area > BENT_AREA
            and min(normals[i].vector.dot(p.normal) for i in p.loop_indices) < math.cos(math.radians(BENT_ANGLE))]
    for p in bent:
        p.use_smooth = False
    return me


def sign_mesh(text):
    """A digit or the degree sign as a printed plastic part, upright, its middle on the origin."""
    D = bpy.data
    curve = D.curves.new("counter", "FONT")
    curve.font = D.fonts.load(COUNTER_FONT, check_existing=True)
    curve.body, curve.size, curve.extrude, curve.bevel_depth = text, DIGIT_SIZE, DIGIT_DEPTH, 0.15
    curve.align_x = "CENTER"
    o = D.objects.new("counter", curve)
    me = D.meshes.new_from_object(o)
    D.objects.remove(o)
    me.transform(Matrix.Rotation(math.radians(90), 4, "X") @ Matrix.Translation((0, -0.35 * DIGIT_SIZE, 0)))
    return tag(me, BUTTON, R.Z)


def cut_all(meshes):
    """For each mesh: (its part in front of the section, towards the player; its part behind it), both closed.
    All in one empty scene, so nothing else is evaluated again."""
    D = bpy.data
    workshop = D.scenes.new("section workshop")
    bpy.context.window.scene = workshop

    def add(name, me):
        o = D.objects.new(name, me)
        workshop.collection.objects.link(o)
        return o

    bodies = []
    for y0, y1 in ((CUT_Y - FAR, CUT_Y), (CUT_Y, CUT_Y + FAR)):
        box = D.meshes.new("section box")
        corners = [(x, y, z) for x in (-FAR, FAR) for y in (y0, y1) for z in (-FAR, FAR)]
        box.from_pydata(corners, [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
        tool = add("section box", box)
        tool.hide_render = True
        for me in meshes:
            body = add("section body", me)
            m = body.modifiers.new("section", "BOOLEAN")
            m.object, m.operation, m.solver = tool, "INTERSECT", "MANIFOLD"
            bodies.append(body)
    dg = bpy.context.evaluated_depsgraph_get()
    halves = [D.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg) for o in bodies]
    return list(zip(halves[:len(meshes)], halves[len(meshes):]))


class Stage:
    """The scene that is rendered, and the few parts of it that move."""

    def __init__(self, D):
        src = D.scenes[R.SCENE]
        self.scene = sc = D.scenes.new("stick story")
        for k in ("system", "scale_length", "length_unit"):
            setattr(sc.unit_settings, k, getattr(src.unit_settings, k))
        R.render_settings(sc)
        sc.world = src.world
        sc.collection.children.link(D.collections[R.STAGE])
        sc.view_layers[0].material_override = moving_material(D)
        cd = D.cameras.new("stick story cam")
        cd.lens, cd.sensor_width, cd.clip_start, cd.clip_end = 70, 36, 1, 20000
        self.camera = sc.camera = D.objects.new(cd.name, cd)
        sc.collection.objects.link(self.camera)
        self.top, self.lid, self.behind, self.uncut = [], [], [], []
        self.shafts = {}

    def add(self, name, me):
        o = bpy.data.objects.new("story " + name, me)
        self.scene.collection.objects.link(o)
        return o

    def aim(self, t):
        x, y, z, turn, up, width = track(t, CAMERA_KEYS)
        turn, up = math.radians(turn), math.radians(up)
        d = Vector((math.sin(turn) * math.cos(up), -math.cos(turn) * math.cos(up), math.sin(up)))
        cd = self.camera.data
        self.camera.location = Vector((x, y, z)) + d * (width * cd.lens / cd.sensor_width)
        self.camera.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()


class Shaft:
    """The shaft of a joystick module, which tilts with its stick while the module's box stays."""

    def __init__(self, o, pivot):
        self.mesh = o.data
        self.rest = {v.index: v.co.copy() for v in o.data.vertices
                     if v.co.z > SHAFT_Z and (v.co.xy - pivot.xy).length < SHAFT_REACH}

    def tilt(self, matrix):
        for i, co in self.rest.items():
            self.mesh.vertices[i].co = matrix @ co
        self.mesh.update()


class LeftStick:
    """The live left stick: sets its values and bakes it again when they change."""

    def __init__(self, D):
        self.tree = D.node_groups[VALUES]
        self.node = self.tree.nodes[VALUES]
        self.numbers = {k: self.node.inputs[k].default_value for k in [*NUMBER_KEYS, "range degrees"]}
        self.menus = {k: self.tree.nodes[k].inputs["Menu"].default_value for k in MENU_KEYS}
        self.scene = D.scenes.new("stick story live")
        self.scene.collection.objects.link(D.objects["StickL"])

    def bake(self, menus, added):
        for k, v in self.numbers.items():
            self.node.inputs[k].default_value = v + added.get(k, 0)
        for k, v in self.menus.items():
            self.tree.nodes[k].inputs["Menu"].default_value = menus.get(k) or v
        bpy.context.window.scene = self.scene
        dg = bpy.context.evaluated_depsgraph_get()
        return bake(bpy.data.objects["StickL"], dg, DARK, R.Z)


def menus_at(t):
    out = {}
    for name, keys in MENU_KEYS.items():
        out[name] = next((v for at, v in reversed(keys) if t >= at), None)
    return out


def build(D):
    """Bake every part of the variant once and lay them out in the story scene."""
    start = time.time()
    source = D.scenes[R.SCENE]
    bpy.context.window.scene = source
    R.set_trigger_dirs(D)
    directions = {leaf_empty["grip_leaf"]: leaf_empty for leaf_empty in D.collections[R.PARTS].objects if "grip_leaf" in leaf_empty}
    parts = []
    for leaf, colour, direction, _ in R.LEAVES:
        if leaf not in directions or directions[leaf].hide_render:
            continue
        for o in list(D.collections[leaf].all_objects):
            if o.type == "MESH" and not o.hide_render:
                o.hide_viewport = False
                parts.append((leaf, o, colour, direction or R.Z))
    dg = bpy.context.evaluated_depsgraph_get()
    stage = Stage(D)
    baked = [(leaf, o.name, bake(o, dg, colour, direction)) for leaf, o, colour, direction in parts]
    baked = [b + p[2:] for b, p in zip(baked, parts)]
    print("BAKED", len(baked), "parts", f"{time.time() - start:.0f} s", flush=True)
    for leaf, name, me, colour, direction in baked:
        if me is None:
            continue
        o = stage.add(name, me)
        o["colour"], o["direction"] = colour, direction
        if leaf == "stick smds":
            left = min(v.co.x for v in me.vertices) < 0
            stage.shafts["left" if left else "right"] = Shaft(o, PIVOT_L if left else PIVOT_R)
        if name == "StickL":
            stage.left = o
        elif name == "StickR":
            stage.right = o
        elif leaf in TOP:
            stage.top.append(o)
            ys = [v.co.y for v in me.vertices]
            if max(ys) <= CUT_Y:
                stage.lid.append(o)
            elif min(ys) < CUT_Y:
                stage.uncut.append(o)
    for o, (front, back) in zip(stage.uncut, cut_all([o.data for o in stage.uncut])):
        for half in (front, back):
            tag(half, o["colour"], o["direction"])            # the new section faces have no tags yet
        for name, me, group in ((" front", front, stage.lid), (" back", back, stage.behind)):
            piece = stage.add(o.name + name, me)
            group.append(piece)
            stage.top.append(piece)
        print("CUT", o.name, len(front.polygons), len(back.polygons), f"{time.time() - start:.0f} s", flush=True)
    live = LeftStick(D)
    stage.left_rest = stage.left.data
    stage.left_rest.use_fake_user = True
    stage.family = [stage.add(f"family {i}", live.bake(menus, added)) for i, (menus, added) in enumerate(FAMILY)]
    stage.ones = [stage.add(f"ones {d}", sign_mesh(str(d))) for d in range(10)]
    stage.tens = [stage.add(f"tens {d}", sign_mesh(str(d))) for d in range(3)]
    stage.degree = stage.add("degree sign", sign_mesh("\u00b0"))
    print("STAGE READY", f"{time.time() - start:.0f} s", flush=True)
    return stage, live


def pose(stage, live, t):
    """Put everything where it is at t seconds."""
    stage.aim(t)
    changing = SHOTS["range"] <= t <= SHOTS["opened"] + 0.5 or SHOTS["change"] <= t < SHOTS["family"]
    added = values_at(t)
    limit = live.numbers["range degrees"] + added["range degrees"]
    old = stage.left.data
    stage.left.data = live.bake(menus_at(t), added) if changing else stage.left_rest
    if old != stage.left_rest and old != stage.left.data:
        bpy.data.meshes.remove(old)

    lid = track(t, LID)
    apart = lid > 0
    top_off = Vector((0, 0, track(t, TOP_OFF)))
    for o in stage.top:
        o.matrix_world = Matrix.Translation(top_off)
    for o in stage.lid:
        o.matrix_world = Matrix.Translation(LID_MOVE * lid + top_off)
    for o in stage.behind + [o for o in stage.lid if o.name.endswith(" front")]:
        o.hide_render = not apart
    for o in stage.uncut:
        o.hide_render = apart

    up, turn = track(t, PULL_OFF), twirl(t) + track(t, PULL_TURN)
    share, direction = track(t, TILT_L)
    left = tilt_matrix(PIVOT_L, share, direction + circling(t), limit)
    right = tilt_matrix(PIVOT_R, *track(t, TILT_R), live.numbers["range degrees"])
    stage.shafts["left"].tilt(left)
    stage.shafts["right"].tilt(right)
    stage.left.matrix_world = left @ lift_matrix(PIVOT_L, up, turn)
    stage.right.matrix_world = right
    places = [(o, fan_matrix(i, t)) for i, o in enumerate(stage.family)]
    places += [(o, counter_matrix(t, ONES_X, wheel_steps(limit, d)[0])) for d, o in enumerate(stage.ones)]
    places += [(o, counter_matrix(t, TENS_X, wheel_steps(limit, d)[1])) for d, o in enumerate(stage.tens)]
    places.append((stage.degree, counter_matrix(t, DEGREE_X, 0)))
    for o, place in places:
        o.hide_render = place is None
        o.matrix_world = place or Matrix.Identity(4)


def picked_frames(text, count):
    """1-60 or 10,50,90; everything when nothing is given."""
    if not text:
        return list(range(1, count + 1))
    if "-" in text:
        a, b = (int(x) for x in text.split("-"))
        return list(range(a, b + 1))
    return [int(x) for x in text.split(",")]


def main():
    opt = A.options()
    bpy.ops.wm.open_mainfile(filepath=R.BLEND, load_ui=False)
    bpy.context.window.scene = bpy.data.scenes.new("empty")         # not the file's: Blender would work out its live case
    D = bpy.data
    gp = D.node_groups["global"].nodes["global parameters"]
    keep = {k: gp.inputs[k].default_value for k in ("subdivision level", "voxel resolution")}
    R.apply_variant("GripV", next(v for v in R.VARIANTS["GripV"] if v["name"] == VARIANT))
    if opt["quality"] == "low":
        for k, value in keep.items():
            gp.inputs[k].default_value = value
    stage, live = build(D)
    sc = stage.scene
    if not R.enable_gpu():
        sc.cycles.device = "CPU"
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    if opt["quality"] in QUICK:
        QUICK[opt["quality"]](sc, sc.view_layers[0].material_override)
    out = os.path.join(R.REPO, "build", "render", "animation", "stick-story-" + time.strftime("%Y%m%d-%H%M"))
    os.makedirs(out, exist_ok=True)
    frames = picked_frames(opt["frames"], round(SECONDS * opt["fps"]))
    print(f"PLAN: {len(frames)} frames at {opt['fps']} fps, quality {opt['quality']} -> {out}", flush=True)
    start = time.time()
    for n in frames:
        pose(stage, live, (n - 1) / opt["fps"])
        sc.render.filepath = os.path.join(out, f"frame_{n:04d}.png")
        bpy.ops.render.render(write_still=True, scene=sc.name)
        print("RENDERED", n, f"{time.time() - start:.0f} s", flush=True)
    print("DONE", len(frames), "frames in", f"{time.time() - start:.0f} s", "->", out, flush=True)
    if not opt["frames"]:
        A.make_mp4(out, opt["fps"])


if __name__ == "__main__":
    main()
