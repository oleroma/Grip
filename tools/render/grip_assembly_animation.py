r"""How a GripV goes together (about 40 s): nuts, buttons and caps into the case top, triggers, board, bumpers and
pins into the case bottom, then the case closes, the four screws go in from below, and the battery and its cover.

  python tools/render/grip_assembly_animation.py [-fps 8] [-quality low|high] [-frames 1-60]
      Same options as grip_animation.py (there is no -setup). Frames may also be a list of seconds to look at:
      -at 3,12.5,30. Writes build/render/animation/assembly-<date-time>/ (frames, animation.mp4, animation.webp).

Grip.blend is only read. Every part is evaluated once into a plain mesh at its assembled place, and only moves
after that, so a frame costs nothing but its render. The look (material, lights) is the one of the scene "render";
the layer lines and dirt are tied to the part's assembled place ("rest_pos"), so they travel with the part.

Where things go is read from the file: the screw, nut and nut lock places from the "screw bools" cutter, the arc a
trigger slides on from the trigger itself. STEPS are the captions, the moves are in build_moves(), the camera is in
CAMERA_KEYS. The order follows docs/assembly-guide.md, except where the parts only fit another way (see NOTES).

NOTES, checked against the meshes:
  - nuts go into the case top through the seam and slide sideways onto the screw; the nut lock then fills the slot
  - shafts and the capacitive knob have a collar below the opening: they only go in from the inside
  - a cap has two ridges that snap into the notches at the long ends of its shaft; it is hooked on one side first
    (Olex: straight down is very hard)
  - triggers have a step that stops them from the outside: they only go in from the inside, before the board
  - the bumpers reach over the edge of the board: the board has to be in before them
"""
import math
import os
import random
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

VARIANT = "GripV-standard-cap_knob"
SECONDS = 39.5
DEFAULT_FPS = 8
CAPTION_FONT = os.path.join(R.REPO, "blender", "fonts", "Rubik-Bold.ttf")
UNDER_LIGHT = 1.6                 # sun from below, only while the camera looks from there
STEEL, BATTERY = "assembly steel", "assembly battery"

STEPS = [  # start in s, caption
    (0.3, "1  Four M2.5 nuts, up into the slots, then sideways"),
    (3.1, "2  Nut locks behind the front nuts, then the back nuts"),
    (6.2, "3  Capacitive knob and button shafts, from the inside"),
    (10.4, "4  Caps: hook one notch, then press down and sideways"),
    (14.4, "5  Triggers, from the inside"),
    (17.3, "6  Cable holder"),
    (18.7, "7  Sticks and scroll wheel onto the board"),
    (22.7, "8  Board into the case bottom"),
    (24.4, "9  Bumpers"),
    (26.0, "10  Alignment pins"),
    (27.1, "11  Close the case"),
    (28.8, "12  Screws from below: 2 x M2.5 x 12 front, 2 x M2.5 x 25 back"),
    (32.6, "13  Battery and cover"),
    (35.4, "GripV"),
]

# Camera: time, compass angle and height angle it looks from (degrees; -90 = the player's side, +90 = the
# trigger side), the point it looks at, the width of the picture there (mm). Eased from key to key.
CAMERA_KEYS = [
    (0.0, 76, -52, (0, -40, 46), 215),
    (0.6, 78, -54, (0, -35, 46), 200),
    (1.5, 84, -58, (0, -12, 44), 92),
    (4.4, 94, -60, (0, -12, 44), 88),
    (5.3, 94, -60, (0, -42, 44), 190),
    (9.7, 80, -60, (0, -40, 46), 182),
    (11.2, -112, 50, (0, -44, 62), 200),
    (13.9, -78, 54, (0, -44, 60), 192),
    (15.0, -66, 52, (0, -44, 30), 235),
    (18.2, -58, 48, (0, -40, 30), 215),
    (19.4, -72, 36, (0, -40, 62), 215),
    (22.7, -54, 42, (0, -40, 50), 205),
    (25.0, 62, 42, (0, -34, 36), 200),
    (27.0, 82, 36, (0, -34, 40), 205),
    (28.6, 112, 22, (0, -40, 40), 230),
    (29.6, 104, -48, (0, -20, 30), 150),
    (30.6, 98, -54, (0, -24, 28), 160),
    (31.4, 92, -56, (0, -42, 20), 220),
    (35.0, 72, -56, (0, -42, 20), 215),
    (36.8, -66, 34, (0, -42, 22), 235),
    (39.5, -108, 44, (0, -42, 24), 225),
]
TOP_AWAY = [(0.0, 0), (13.9, 0), (15.1, 230), (27.0, 230), (28.5, 0)]      # case top and all in it, mm up
BOTTOM_AWAY = [(0.0, -190), (14.0, -190), (15.2, 0)]                       # case bottom and its parts
BOARD_AWAY = [(0.0, 170), (18.3, 170), (19.2, 52), (22.6, 52), (23.8, 0)]  # board, sticks and scroll wheel

BOARD_PARTS = ["PCB", "front buttons smds", "StickL smd", "stickR smd", "R1L1", "R2R4", "scrollwheel smd",
               "jst2p smd", "smds", "core"]
WHEEL_PARTS = ["scrollwheel (alpakka)", "scrollwheel core (alpakka)"]
COLOUR = {  # colour index in the render material (see grip_render.COLOURS); parts not named here: 1, the button colour
    "case_top": 0, "case_bottom": 0, "battery cover": 0,
    "StickL": 2, "StickR": 2, "capacitive": 2, "scrollwheel holder": 2, "cable holder": 2,
    **{n: 2 for n in WHEEL_PARTS}, **{n: -1 for n in BOARD_PARTS},
}
SHAFTS = {  # cap: switch place on the board (x, y), shaft turned a quarter (as its hole in the case top is)
    "abxy cap up": (49, -19, True), "abxy cap right": (61, -31, False), "abxy cap down": (49, -43, True),
    "abxy cap left": (37, -31, True), "dpad cap up": (-49, -22, True), "dpad cap right": (-40, -31, False),
    "dpad cap down": (-49, -40, True), "dpad cap left": (-58, -31, False), "select cap top left": (-20, -19, False),
    "select cap top right": (20, -19, False), "select cap down left": (-20, -31, False),
    "select cap down right": (20, -31, False), "home cap": (0, -52, False),
}
SHAFT_MESH = "abxy button"        # every button uses the same shaft
CAP_NOTCH_HEIGHT, CAP_NOTCH_REACH, CAP_NOTCH_DEPTH = 59.45, 2.94, 0.25     # mm, measured on the shaft and cap
CAP_TILT = 22                     # degrees, while the first ridge is hooked in
SCREWS = {  # pair: seat of the head and axis read from "screw bools" (mm), screw length, way the nut slides in
    "front": dict(x=26.0, y=-8.2, seat=34.2, length=12, slide=Vector((1, 0, 0))),
    "back": dict(x=69.85, y=-62.81, seat=21.2, length=25, slide=Vector((4.62, -2.15, 0)).normalized()),
}
NUT_FLOOR = 45.0                  # the nut pulls down onto this height in the case top
NUT_SLIDE = 6.95                  # from the middle of the slot's mouth to the screw axis
SCREW_MODEL = "screw M2.5-12 DIN912"      # points up, the underside of its head at z = -4.6
SCREW_MODEL_SEAT, SCREW_MODEL_LENGTH = -4.6, 12
NUT_MODEL, NUT_MODEL_BOTTOM = "nut M2.5 DIN912", 5.0
BATTERY_SIZE = (35.4, 62.85, 4.8)         # from "GripV cover parameters"; a plain block, the file has no battery
BATTERY_PLACE = Vector((0, -48, 31.0))
TRIGGERS = {  # way across the trigger, degrees on its arc at which it is clear of the case
    "R2": (Vector((0.5, 0.866, 0)), 62), "R4": (Vector((0.7934, 0.6088, 0)), 30),
}
LEVEL = 0.9995                    # faces this level are shaded flat: smooth shading streaks across long thin ones
MIRROR_X = Matrix.Scale(-1, 4, (1, 0, 0))


# --- parts -----------------------------------------------------------------------------------------------------

def evaluated_meshes(D, names):
    """{name: mesh}: every object evaluated once, in world space."""
    scene = D.scenes.new("assembly evaluate")
    bpy.context.window.scene = scene
    for name in names:
        scene.collection.objects.link(D.objects[name])
        D.objects[name].hide_viewport = False
    dg = bpy.context.evaluated_depsgraph_get()
    out = {}
    for name in names:
        ev = D.objects[name].evaluated_get(dg)
        out[name] = D.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=dg)
        out[name].transform(ev.matrix_world)
    bpy.context.window.scene = D.scenes[R.SCENE]
    D.scenes.remove(scene)
    return out


def print_direction(me):
    """Normal of the biggest flat area: the face a trigger is printed on."""
    bins = {}
    for poly in me.polygons:
        key = tuple(round(c * 25) for c in poly.normal)
        area, total = bins.get(key, (0.0, Vector()))
        bins[key] = (area + poly.area, total + poly.normal * poly.area)
    return max(bins.values(), key=lambda b: b[0])[1].normalized()


def tag(me, colour, layer_dir):
    """The attributes the render material reads, and shading split at the same angle as in the scene "render"."""
    names = [m.name.lower() if m else "" for m in me.materials]
    board = {i: 6 if n.startswith("led") else 4 if n.startswith("pcb") else 5 for i, n in enumerate(names)}
    colours = [float(colour if colour >= 0 else board.get(p.material_index, 5)) for p in me.polygons]
    for name, kind, domain in (("grip_color", "FLOAT", "FACE"), ("grip_layer_dir", "FLOAT_VECTOR", "POINT"),
                               ("rest_pos", "FLOAT_VECTOR", "POINT")):
        if name in me.attributes:
            me.attributes.remove(me.attributes[name])
        me.attributes.new(name, kind, domain)
    me.attributes["grip_color"].data.foreach_set("value", colours)
    me.attributes["grip_layer_dir"].data.foreach_set("vector", list(layer_dir) * len(me.vertices))
    rest = [0.0] * (3 * len(me.vertices))
    me.vertices.foreach_get("co", rest)
    me.attributes["rest_pos"].data.foreach_set("vector", rest)
    me.shade_smooth()
    me.set_sharp_from_angle(angle=math.radians(R.SMOOTH_ANGLE))
    for poly in me.polygons:
        if abs(poly.normal.z) > LEVEL:
            poly.use_smooth = False


def travelling_material(D):
    """The render material with its maps read from "rest_pos" instead of the place in the world. Only the wall
    rays keep the real place, because they look for the outline of the part where it is now."""
    mat = D.materials[R.MATERIAL].copy()
    nt = mat.node_tree
    rest = nt.nodes.new("ShaderNodeAttribute")
    rest.attribute_type, rest.attribute_name = "GEOMETRY", "rest_pos"
    ray_starts = {link.from_node for link in nt.links if link.to_node.bl_idname == "ShaderNodeRaycast"
                  and link.to_socket.name == "Position"}
    for link in list(nt.links):
        if link.from_node.bl_idname == "ShaderNodeNewGeometry" and link.from_socket.name == "Position" \
                and link.to_node not in ray_starts:
            nt.links.new(rest.outputs["Vector"], link.to_socket)
    return mat


def plain_material(D, name, colour, metallic, roughness):
    mat = D.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (*colour, 1)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    return mat


def battery_mesh(D):
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Diagonal((*BATTERY_SIZE, 1)))
    bmesh.ops.bevel(bm, geom=bm.edges[:], offset=1.2, segments=4, profile=0.5, affect="EDGES")
    me = D.meshes.new("battery")
    bm.to_mesh(me)
    bm.free()
    me.transform(Matrix.Translation(BATTERY_PLACE))
    return me


def screw_mesh(model, length):
    """The 12 mm screw of the file, its thread end moved out for longer ones; the head's underside at z = 0."""
    me = model.copy()
    for v in me.vertices:
        if v.co.z > 0:
            v.co.z += length - SCREW_MODEL_LENGTH
    me.transform(Matrix.Translation((0, 0, -SCREW_MODEL_SEAT)))
    return me


class Parts:
    """The parts as objects of one collection. rest[name] is where the part ends up."""

    def __init__(self, D, coll):
        self.D, self.coll, self.objects, self.rest = D, coll, {}, {}
        self.printed = travelling_material(D)

    def add(self, name, me, rest=Matrix(), material=None):
        me.materials.clear()
        me.materials.append(material or self.printed)
        me.polygons.foreach_set("material_index", [0] * len(me.polygons))
        o = self.D.objects.new("assembly " + name, me)
        self.coll.objects.link(o)
        self.objects[name], self.rest[name] = o, rest


def both_sides(x):
    return (("R", x), ("L", -x))


def build_parts(D, coll):
    names = list(COLOUR) + list(SHAFTS) + ["L1", "R1", "L2", "R2", "L4", "R4", SHAFT_MESH, "pin", "nut_lock",
                                           SCREW_MODEL, NUT_MODEL]
    meshes = evaluated_meshes(D, names)
    parts = Parts(D, coll)
    steel = plain_material(D, STEEL, (0.55, 0.56, 0.58), 1.0, 0.3)
    for name in names:
        if name in (SHAFT_MESH, "pin", "nut_lock", SCREW_MODEL, NUT_MODEL):
            continue
        me = meshes[name]
        direction = print_direction(me) if name in R.TRIGGERS else R.X if name in WHEEL_PARTS else R.Z
        tag(me, COLOUR.get(name, 1), direction)
        parts.add(name, me)

    home = Vector((*SHAFTS["abxy cap right"][:2], 0))        # where the shaft mesh sits in the file
    for cap, (x, y, turned) in SHAFTS.items():
        me = meshes[SHAFT_MESH].copy()
        turn = Matrix.Rotation(math.radians(90), 4, "Z") if turned else Matrix()
        me.transform(Matrix.Translation((x, y, 0)) @ turn @ Matrix.Translation(-home))
        tag(me, 1, R.Z)
        parts.add("shaft " + cap, me)

    for name in ("pin", "nut_lock"):
        for side in "RL":
            me = meshes[name].copy()
            if side == "L":
                me.transform(MIRROR_X)
                me.flip_normals()
            tag(me, 1, R.Z)
            parts.add(f"{name} {side}", me)

    for pair, s in SCREWS.items():
        for side, x in both_sides(s["x"]):
            slide = Vector((math.copysign(1, x) * s["slide"].x, s["slide"].y, 0))
            turn = Matrix.Rotation(math.atan2(slide.y, slide.x), 4, "Z")
            nut = meshes[NUT_MODEL].copy()
            nut.transform(Matrix.Translation((0, 0, -NUT_MODEL_BOTTOM)))
            parts.add(f"nut {pair} {side}", nut, Matrix.Translation((x, s["y"], NUT_FLOOR)) @ turn, steel)
            screw = screw_mesh(meshes[SCREW_MODEL], s["length"])
            screw.shade_smooth()
            screw.set_sharp_from_angle(angle=math.radians(R.SMOOTH_ANGLE))
            parts.add(f"screw {pair} {side}", screw, Matrix.Translation((x, s["y"], s["seat"])), steel)

    battery = battery_mesh(D)
    battery.shade_smooth()
    parts.add("battery", battery, material=plain_material(D, BATTERY, (0.42, 0.44, 0.47), 0.6, 0.42))
    return parts


# --- motion ----------------------------------------------------------------------------------------------------

def ease(u):
    u = min(max(u, 0.0), 1.0)
    return u * u * (3 - 2 * u)


def along(keys, t):
    """Eased value between (time, value) keys; holds before the first and after the last."""
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, a), (t1, b) in zip(keys, keys[1:]):
        if t < t1:
            return a + (b - a) * ease((t - t0) / (t1 - t0))
    return keys[-1][1]


def move(offset):
    return Matrix.Translation(Vector(offset))


def straight(offset, gap=0.12):
    """From offset to the part's place: quickly to just before it (gap: share of the way), a short stop, then the
    last push. u runs 0..1."""
    offset = Vector(offset)

    def path(u):
        left = 1 - (1 - gap) * ease(u / 0.62) - gap * ease((u - 0.74) / 0.26)
        return move(offset * left)
    return path


def corner(first, second):
    """In along `first` to the point `second` away from the place, then along `second`."""
    first, second = Vector(first), Vector(second)

    def path(u):
        return move(first * (1 - ease(u / 0.55)) + second * (1 - ease((u - 0.6) / 0.4)))
    return path


def cap_path(x, y, turned):
    """The way a cap goes on by hand: tilted, one ridge hooked into a notch of the shaft, then pressed down and
    sideways until the other ridge snaps in. The notches are at both ends of the long side of the shaft."""
    long_side = Vector((-1, 0, 0)) if turned else Vector((0, 1, 0))
    axis = Vector((0, 0, 1)).cross(long_side)          # turning round it by a positive angle lifts the free side
    notch = Vector((x, y, CAP_NOTCH_HEIGHT)) + long_side * CAP_NOTCH_REACH

    def path(u):
        fly, press = 1 - ease(u / 0.5), 1 - min(max((u - 0.72) / 0.22, 0), 1) ** 2
        tilt = move(notch) @ Matrix.Rotation(math.radians(CAP_TILT) * press, 4, axis) @ move(-notch)
        return move(Vector((0, 0, 38 * fly)) - long_side * CAP_NOTCH_DEPTH * press) @ tilt
    return path


def trigger_path(me, width_axis, degrees):
    """Down from above, then along the arc the trigger is bent on. The arc is found in the mesh: the circle most
    of its points lie on, seen from the side."""
    w = width_axis.normalized()
    up, side = Vector((0, 0, 1)), w.cross(Vector((0, 0, 1)))
    pts = [(v.co.dot(side), v.co.z) for v in me.vertices]
    rng, best = random.Random(1), (0, None)
    for _ in range(3000):
        (x1, y1), (x2, y2), (x3, y3) = rng.sample(pts, 3)
        det = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
        if abs(det) < 20:
            continue
        s1, s2, s3 = x1 * x1 + y1 * y1, x2 * x2 + y2 * y2, x3 * x3 + y3 * y3
        cx = (s1 * (y2 - y3) + s2 * (y3 - y1) + s3 * (y1 - y2)) / det
        cy = (s1 * (x3 - x2) + s2 * (x1 - x3) + s3 * (x2 - x1)) / det
        r = math.hypot(x1 - cx, y1 - cy)
        on_circle = sum(abs(math.hypot(x - cx, y - cy) - r) < 0.05 for x, y in pts)
        if r < 200 and on_circle > best[0]:
            best = (on_circle, side * cx + up * cy)
    centre = best[1]

    def turned(angle):
        return move(centre) @ Matrix.Rotation(angle, 4, w) @ move(-centre)
    middle = sum((v.co for v in me.vertices), Vector()) / len(me.vertices)
    angle = math.radians(degrees)
    if (turned(angle) @ middle).z < middle.z:        # the way that lifts it out of the case
        angle = -angle

    def path(u):
        return move((0, 0, 50 * (1 - ease(u / 0.5)))) @ turned(angle * (1 - ease((u - 0.48) / 0.52)))
    return path


def screw_path(length):
    """Up from below, then turned in."""
    reach, turns = length + 14, length / 2.2

    def path(u):
        left = 1 - 0.62 * ease(u / 0.4) - 0.38 * min(max((u - 0.45) / 0.55, 0), 1)
        spin = min(left / 0.38, 1.0) * turns * 2 * math.pi
        return move((0, 0, -reach * left)) @ Matrix.Rotation(spin, 4, "Z")
    return path


class Move:
    """One part's way in. It is hidden before `start`, pops up at the far end and arrives after `seconds`."""
    POP = 0.25

    def __init__(self, start, seconds, path):
        self.start, self.seconds, self.path = start, seconds, path

    def matrix(self, t, rest, centre):
        size = max(ease((t - self.start) / self.POP), 1e-3)
        pop = move(centre) @ Matrix.Scale(size, 4) @ move(-centre)
        return self.path((t - self.start) / self.seconds) @ rest @ pop


def build_moves(parts):
    """{part: Move}. Parts not in it are there from the start and only follow their group."""
    m = {}
    for pair, start in (("front", 1.0), ("back", 4.4)):
        for i, side in enumerate("RL"):
            slide = parts.rest[f"nut {pair} {side}"].to_3x3() @ Vector((1, 0, 0))
            m[f"nut {pair} {side}"] = Move(start + 0.35 * i, 1.7, corner((0, 0, -32), -slide * NUT_SLIDE))
    for i, side in enumerate("RL"):
        m[f"nut_lock {side}"] = Move(3.1 + 0.3 * i, 1.1, straight((0, 0, -26), 0.25))
    m["capacitive"] = Move(6.3, 1.1, straight((0, 0, -45)))
    for i, cap in enumerate(SHAFTS):
        m["shaft " + cap] = Move(6.8 + 0.16 * i, 1.0, straight((0, 0, -45)))
        m[cap] = Move(10.7 + 0.15 * i, 1.35, cap_path(*SHAFTS[cap]))
    for i, name in enumerate(("R4", "L4", "R2", "L2")):
        axis, degrees = TRIGGERS["R" + name[1]]
        axis = Vector((-axis.x, axis.y, 0)) if name[0] == "L" else axis
        m[name] = Move(15.0 + 0.35 * i, 1.5, trigger_path(parts.objects[name].data, axis, degrees))
    m["cable holder"] = Move(17.3, 1.1, straight((0, 0, 60)))
    for i, name in enumerate(("StickR", "StickL")):
        m[name] = Move(19.1 + 0.35 * i, 1.1, straight((0, 0, 45), 0.18))
    for name in WHEEL_PARTS:
        m[name] = Move(20.5, 1.2, corner((0, 0, 45), (4.6, 0, 0)))
    m["scrollwheel holder"] = Move(21.4, 1.1, straight((0, 0, 45), 0.18))
    for i, name in enumerate(("R1", "L1")):
        m[name] = Move(24.5 + 0.35 * i, 1.1, straight((0, 0, 50)))
        m["pin " + name[0]] = Move(26.0 + 0.2 * i, 0.9, straight((0, 0, 40), 0.2))
    for pair, start in (("front", 29.0), ("back", 30.4)):
        for i, side in enumerate("RL"):
            m[f"screw {pair} {side}"] = Move(start + 0.3 * i, 1.9, screw_path(SCREWS[pair]["length"]))
    m["battery"] = Move(32.6, 1.0, straight((0, 0, -60)))
    m["battery cover"] = Move(33.5, 1.2, straight((0, 0, -60), 0.1))
    return m


def group_keys(name):
    if name in ("case_top", "capacitive") or name in SHAFTS or name.startswith(("shaft ", "nut")):
        return TOP_AWAY
    if name in BOARD_PARTS or name in WHEEL_PARTS or name in ("StickL", "StickR", "scrollwheel holder"):
        return BOARD_AWAY
    return BOTTOM_AWAY


def last_press(cap, t):
    """In the last seconds the buttons are pressed one after the other, 0.5 mm down."""
    start = 37.2 + 0.09 * list(SHAFTS).index(cap)
    return -0.5 * math.sin(math.pi * min(max((t - start) / 0.45, 0), 1))


def pose(parts, moves, centres, t):
    for name, o in parts.objects.items():
        mv, away = moves.get(name), along(group_keys(name), t)
        o.hide_render = (mv is not None and t <= mv.start) or abs(away) > 165
        m = mv.matrix(t, parts.rest[name], centres[name]) if mv else parts.rest[name]
        cap = name.removeprefix("shaft ")
        o.matrix_world = move((0, 0, away + (last_press(cap, t) if cap in SHAFTS else 0))) @ m


def aim(cam, t):
    az, el, width = (along([(k[0], k[i]) for k in CAMERA_KEYS], t) for i in (1, 2, 4))
    target = Vector([along([(k[0], k[3][i]) for k in CAMERA_KEYS], t) for i in range(3)])
    az, el = math.radians(az), math.radians(el)
    d = Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    cam.location = target + d * (width * cam.data.lens / cam.data.sensor_width)
    return el


# --- scene and render ------------------------------------------------------------------------------------------

def build_scene(D):
    src = D.scenes[R.SCENE]
    sc = D.scenes.new("assembly animation")
    for k in ("system", "scale_length", "length_unit"):
        setattr(sc.unit_settings, k, getattr(src.unit_settings, k))
    R.render_settings(sc)
    sc.world = src.world
    sc.collection.children.link(D.collections[R.STAGE])
    coll = D.collections.new("assembly parts")
    sc.collection.children.link(coll)
    cd = D.cameras.new("assembly cam")
    cd.lens, cd.sensor_width, cd.clip_start, cd.clip_end = 70, 36, 1, 20000
    sc.camera = D.objects.new("assembly cam", cd)
    sc.collection.objects.link(sc.camera)
    return sc, coll


def lighten(sc, mat):
    """Low quality: 640x480 and few samples, without the shading that is finer than such a picture shows (the rays
    that find the wall lines, the rounded edges). Fast enough for a computer without a graphics card."""
    sc.render.resolution_percentage = 40
    sc.cycles.samples = 10
    sc.cycles.adaptive_min_samples = 4
    sc.cycles.max_bounces = 4
    nt = mat.node_tree
    for link in list(nt.links):
        if link.from_node.bl_idname in ("ShaderNodeRaycast", "ShaderNodeBevel"):
            nt.links.remove(link)


def write_caption(path, text):
    """The step at the bottom of the picture. Needs Pillow; without it the frames stay as rendered."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return
    with Image.open(path) as im:
        im = im.convert("RGBA")
    size = round(im.height * 0.038)
    font = ImageFont.truetype(CAPTION_FONT, size)
    layer = Image.new("RGBA", im.size)
    draw = ImageDraw.Draw(layer)
    x, y = im.width / 2, im.height - 1.7 * size
    half = draw.textlength(text, font=font) / 2 + 0.8 * size
    draw.rounded_rectangle((x - half, y - 0.95 * size, x + half, y + 0.95 * size), 0.95 * size, fill=(20, 21, 24, 215))
    draw.text((x, y), text, font=font, anchor="mm", fill=(240, 240, 240, 255))
    Image.alpha_composite(im, layer).save(path)


def main():
    opt = A.options()
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    fps = opt["fps"] if "-fps" in raw else DEFAULT_FPS
    bpy.ops.wm.open_mainfile(filepath=R.BLEND, load_ui=False)
    D = bpy.data
    R.apply_variant("GripV", next(v for v in R.VARIANTS["GripV"] if v["name"] == VARIANT))
    D.node_groups["global"].nodes["global parameters"].inputs[R.CASE_BAKE].default_value = False
    sc, coll = build_scene(D)
    parts = build_parts(D, coll)
    moves = build_moves(parts)
    centres = {n: sum((Vector(c) for c in o.bound_box), Vector()) / 8 for n, o in parts.objects.items()}
    bpy.context.window.scene = sc
    if not R.enable_gpu():
        sc.cycles.device = "CPU"
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    if opt["quality"] == "low":
        lighten(sc, parts.printed)
    times = [i / fps for i in range(round(SECONDS * fps))]
    picked = range(len(times))
    if "-at" in raw:
        times = [float(s) for s in raw[raw.index("-at") + 1].split(",")]
        picked = range(len(times))
    elif opt["frames"]:
        a, b = (int(x) for x in opt["frames"].split("-"))
        picked = range(a - 1, b)
    out = os.path.join(R.REPO, "build", "render", "animation", "assembly-" + time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(out, exist_ok=True)
    under = D.objects["render under"]
    under.hide_render = False
    start = time.time()
    print(f"PLAN: {len(picked)} frames at {fps} fps, quality {opt['quality']} -> {out}", flush=True)
    for i in picked:
        t = times[i]
        pose(parts, moves, centres, t)
        under.data.energy = UNDER_LIGHT * ease(-math.sin(aim(sc.camera, t)) * 2)      # only while looking from below
        sc.render.filepath = os.path.join(out, f"frame_{i + 1:04d}.png")
        bpy.ops.render.render(write_still=True, scene=sc.name)
        step = [text for begin, text in STEPS if t >= begin]
        if step:
            write_caption(sc.render.filepath, step[-1])
        print("RENDERED", i + 1, f"{time.time() - start:.0f} s", flush=True)
    print("DONE", len(picked), "frames in", f"{time.time() - start:.0f} s", "->", out, flush=True)
    if len(picked) == len(times) and "-at" not in raw:
        A.make_mp4(out, fps)


if __name__ == "__main__":
    main()
