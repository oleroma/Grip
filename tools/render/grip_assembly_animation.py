r"""How a GripV goes together (62 s): nuts, nut locks, bumpers, knob and button shafts into the case top; triggers,
board, scroll wheel, sticks and pins into the case bottom; then the case closes, the four screws go in from below,
the battery and its cover follow, and the caps go on last, because only a closed case gives something to press against.

  python tools/render/grip_assembly_animation.py [-fps 8] [-quality low|high] [-frames 1-60]
      Same options as grip_animation.py (there is no -setup). Frames may also be a list of seconds to look at:
      -at 3,12.5,30. Writes build/render/animation/assembly-<date-time>/ (frames, animation.mp4, animation.webp).

Grip.blend is only read. Every part is evaluated once into a plain mesh at its assembled place, and only moves
after that, so a frame costs nothing but its render. The look (material, lights) is the one of the scene "render";
the layer lines and dirt are tied to the part's assembled place ("rest_pos"), so they travel with the part.

Where things go is read from the file: the screw, nut and nut lock places from the "screw bools" cutter, the arc a
trigger slides on from the trigger itself. STEPS are the captions, the moves are in build_moves(), the camera is in
CAMERA_KEYS.

NOTES. The order is Olex's. Checked against the meshes:
  - nuts go into the case top through the seam and slide sideways onto the screw; the nut lock then fills the slot
  - shafts and the capacitive knob have a collar below the opening: they only go in from the inside
  - a cap has two ridges that snap into the notches at the long ends of its shaft; it is hooked on one side first
  - triggers have a step that stops them from the outside: they only go in from the inside, before the board
  - a screw slides freely up to its nut and turns only for the last bit, in the nut
  - the wheel tilts onto the peg of its support; together they slide in over the edge of the board, 2.3 mm or more up, and
    settle into its slot. The axle waits in the encoder, 2.5 mm to the left of its place, where it is clear of the wheel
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
SECONDS = 62.0
DEFAULT_FPS = 8
CAPTION_FONT = os.path.join(R.REPO, "blender", "fonts", "Rubik-Bold.ttf")
UNDER_LIGHT = 1.6                 # sun from below, only while the camera looks from there
STEEL, KEY, BATTERY = "assembly steel", "assembly hex key", "assembly battery"

STEPS = [  # start in s, caption
    (0.3, "1  Nuts: up into the slot, then sideways over the screw hole"),
    (6.6, "2  Nut lock: fills the slot, so the nut can't slide back"),
    (9.3, "1  Nuts: up into the slot, then sideways over the screw hole"),
    (11.3, "2  Nut lock: fills the slot, so the nut can't slide back"),
    (12.7, "1  Back nuts and their locks: the same way"),
    (17.2, "3  Bumpers into the case top"),
    (19.2, "4  Capacitive knob and button shafts, no caps yet"),
    (23.5, "5  Triggers, from the inside"),
    (27.0, "6  Board"),
    (28.6, "7  Scroll wheel: first into its support"),
    (31.9, "7  Axle: into the encoder, left until it stops"),
    (34.0, "7  Wheel in its support: slid in from the player's side"),
    (36.2, "7  Axle: back to the right, into the wheel"),
    (37.3, "8  Sticks"),
    (39.0, "9  Alignment pins"),
    (40.4, "10  Close the case"),
    (42.4, "11  Front screws, M2.5 x 12, turned into the nuts"),
    (50.0, "12  Back screws, M2.5 x 25"),
    (52.6, "13  Battery and cover"),
    (55.2, "14  Caps last: hook one notch, then press down and sideways"),
    (61.0, "GripV"),
]

# Camera: time, compass angle and height angle it looks from (degrees; -90 = the player's side, +90 = the
# trigger side), the point it looks at, the width of the picture there (mm). Eased from key to key.
CAMERA_KEYS = [
    (0.0, 76, -52, (0, -40, 46), 215),
    (0.9, 78, -54, (0, -35, 46), 200),
    (2.4, 86, -74, (22, -9, 42.5), 36),
    (8.6, 78, -70, (22, -9, 42.5), 34),
    (9.6, 88, -56, (-8, -12, 44), 76),
    (12.3, 94, -58, (-14, -12, 44), 70),
    (13.2, 100, -58, (62, -58, 42), 62),
    (16.3, 102, -58, (62, -58, 42), 62),
    (17.6, 96, -56, (0, -44, 44), 195),
    (19.2, 88, -58, (0, -40, 46), 190),
    (22.8, 80, -58, (0, -40, 46), 186),
    (24.2, -66, 52, (0, -44, 30), 235),
    (27.0, -58, 48, (0, -40, 30), 215),
    (28.4, -66, 42, (8, -50, 40), 190),
    (29.4, -80, 36, (14, -92, 50), 84),
    (31.8, -80, 38, (14, -90, 50), 80),
    (32.7, -84, 44, (12, -54, 50), 66),
    (33.8, -84, 44, (12, -54, 50), 66),
    (34.7, -84, 46, (12, -66, 50), 92),
    (36.0, -84, 46, (13, -54, 50), 62),
    (36.9, -82, 46, (13, -54, 50), 62),
    (37.9, -60, 44, (4, -44, 46), 175),
    (38.8, -54, 44, (4, -44, 46), 175),
    (40.4, -50, 40, (0, -42, 40), 205),
    (42.2, 96, 8, (4, -30, 40), 215),
    (43.4, 82, -40, (24, -8, 26), 84),
    (47.6, 76, -44, (24, -8, 28), 74),
    (48.8, 92, -50, (0, -24, 26), 160),
    (50.4, 96, -52, (0, -42, 16), 225),
    (54.2, 84, -54, (0, -42, 20), 215),
    (55.6, -84, 44, (50, -32, 60), 78),
    (58.0, -72, 46, (46, -32, 60), 80),
    (59.4, -90, 50, (0, -42, 50), 190),
    (62.0, -108, 44, (0, -42, 24), 225),
]
TOP_AWAY = [(0.0, 0), (22.9, 0), (24.2, 230), (40.4, 230), (42.0, 0)]      # case top and all in it, mm up
BOTTOM_AWAY = [(0.0, -190), (23.0, -190), (24.3, 0)]                       # case bottom and its parts
BOARD_AWAY = [(0.0, 170), (26.6, 170), (27.4, 45), (27.6, 45), (28.6, 0)]
ENTER_WIDTHS = 1.1                            # parts start this many picture widths away

BOARD_PARTS = ["PCB", "front buttons smds", "StickL smd", "stickR smd", "R1L1", "R2R4", "scrollwheel smd",
               "jst2p smd", "smds", "core"]
WHEEL, AXLE = "scrollwheel (alpakka)", "scrollwheel core (alpakka)"
COLOUR = {  # colour index in the render material (see grip_render.COLOURS); parts not named here: 1, the button colour
    "case_top": 0, "case_bottom": 0, "battery cover": 0,
    "StickL": 2, "StickR": 2, "capacitive": 2, "scrollwheel holder": 2,
    WHEEL: 2, AXLE: 2, **{n: -1 for n in BOARD_PARTS},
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
WHEEL_START = Vector((0, -45, 2.5))        # where the wheel gets its support: off the board, just above its height
WHEEL_FOOT = Vector((18.2, -51.5, 40.6))   # lowest point of the wheel; it tilts round it onto the peg of the support
WHEEL_TILT = 12
AXLE_LEFT = Vector((-2.5, 0, 0))           # the axle in the encoder as far as it goes, clear of the wheel
CAP_TILT = 22                     # degrees, while the first ridge is hooked in
SCREWS = {  # pair: axis and seat of the head read from "screw bools", the case's underside there (mm), how fast the key drops out, way the nut slides in
    "front": dict(x=26.0, y=-8.2, seat=34.2, length=12, surface=30.6, key_out=14, slide=Vector((1, 0, 0))),
    "back": dict(x=69.85, y=-62.81, seat=21.2, length=25, surface=0.6, key_out=14, slide=Vector((4.62, -2.15, 0)).normalized()),
}
NUT_FLOOR = 45.0                  # the nut pulls down onto this height in the case top
BACK_LOCK_OUT = 0.72              # the back pockets hold the lock this much further from the screw
NUT_SLIDE = 6.95                  # from the middle of the slot's mouth to the screw axis
SCREW_MODEL, SCREW_MODEL_SEAT = "screw M2.5-12 DIN912", -4.6      # points up; seat: the underside of its head
THREAD_RADIUS, THREAD_CORE, THREAD_PITCH = 1.25, 1.0, 0.45       # M2.5, mm
KEY_CORNER, KEY_LENGTH, KEY_ARM, KEY_TIP = 1.155, 58, 20, -0.4   # 2 mm hex key; its tip in the head, from the seat
NUT_MODEL, NUT_MODEL_BOTTOM = "nut M2.5 DIN912", 5.0
BATTERY_SIZE = (35.4, 62.85, 4.8)         # from "GripV cover parameters"; a plain block, the file has no battery
BATTERY_PLACE = Vector((0, -48, 31.0))
TRIGGERS = {  # way across the trigger, degrees on its arc at which it is clear of the case
    "R2": (Vector((0.5, 0.866, 0)), 62), "R4": (Vector((0.7934, 0.6088, 0)), 30),
}
LEVEL = 0.9995                    # faces this level are shaded flat: smooth shading streaks across long thin ones
KEY_LEAVES = 0.9                  # s the hex key needs to drop out of the picture
CAPS_IN_CLOSE_UP = 4              # the face buttons
PRESS_START = 61.0
MIRROR_X = Matrix.Scale(-1, 4, (1, 0, 0))


# --- parts -----------------------------------------------------------------------------------------------------

def evaluated_meshes(D, names):
    """{name: mesh}: every object evaluated once, in world space."""
    scene = D.scenes.new("assembly evaluate")
    before, bpy.context.window.scene = bpy.context.window.scene, scene
    for name in names:
        scene.collection.objects.link(D.objects[name])
        D.objects[name].hide_viewport = False
    dg = bpy.context.evaluated_depsgraph_get()
    out = {}
    for name in names:
        ev = D.objects[name].evaluated_get(dg)
        out[name] = D.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=dg)
        out[name].transform(ev.matrix_world)
    bpy.context.window.scene = before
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


def thread_mesh(bm, length):
    """The threaded shank of a screw, from its head's underside (z = 0) to the tip."""
    around, step = 24, THREAD_PITCH / 4
    rings = []
    for j in range(round(length / step) + 1):
        z, ring = j * step, []
        for i in range(around):
            wave = abs(((z / THREAD_PITCH - i / around) % 1) * 2 - 1)
            r = THREAD_CORE + (THREAD_RADIUS - THREAD_CORE) * wave * min((length - z) / THREAD_PITCH, 1)
            a = 2 * math.pi * i / around
            ring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z)))
        rings.append(ring)
    for low, high in zip(rings, rings[1:]):
        for i in range(around):
            k = (i + 1) % around
            bm.faces.new((low[i], low[k], high[k], high[i]))
    bm.faces.new(rings[-1])


def screw_mesh(D, model, length):
    """The head of the file's screw with a thread of this length; the head's underside at z = 0."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(model)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z > 0], context="VERTS")
    bmesh.ops.translate(bm, verts=bm.verts, vec=(0, 0, -SCREW_MODEL_SEAT))
    thread_mesh(bm, length)
    me = D.meshes.new("screw")
    bm.to_mesh(me)
    bm.free()
    return me


def key_mesh(D):
    """An L-shaped hex key, standing in the head of a screw whose seat is at z = 0."""
    import bmesh
    bm = bmesh.new()
    bend = 4.0
    path = [(Vector((0, 0, KEY_TIP)), 0.0), (Vector((0, 0, KEY_TIP - KEY_LENGTH + bend)), 0.0)]
    path += [(Vector((bend * (1 - math.cos(a)), 0, KEY_TIP - KEY_LENGTH + bend - bend * math.sin(a))), a)
             for a in (math.pi * k / 12 for k in range(1, 7))]
    path.append((Vector((KEY_ARM, 0, KEY_TIP - KEY_LENGTH)), math.pi / 2))
    rings = []
    for centre, a in path:
        side = Vector((math.cos(a), 0, math.sin(a)))
        rings.append([bm.verts.new(centre + KEY_CORNER * (side * math.cos(b) + Vector((0, 1, 0)) * math.sin(b)))
                      for b in (math.pi * k / 3 for k in range(6))])
    for low, high in zip(rings, rings[1:]):
        for i in range(6):
            bm.faces.new((low[i], low[i - 1], high[i - 1], high[i]))
    bm.faces.new(rings[0])
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = D.meshes.new("hex key")
    bm.to_mesh(me)
    bm.free()
    return me


def without(D, me, cutter):
    """A new mesh: `me` without the closed mesh `cutter`."""
    scene = D.scenes.new("assembly nut hole")
    objects = [D.objects.new("assembly nut hole", m) for m in (me, cutter)]
    for o in objects:
        scene.collection.objects.link(o)
    mod = objects[0].modifiers.new("cut", "BOOLEAN")
    mod.object, mod.operation, mod.solver = objects[1], "DIFFERENCE", "MANIFOLD"
    before, bpy.context.window.scene = bpy.context.window.scene, scene
    dg = bpy.context.evaluated_depsgraph_get()
    out = D.meshes.new_from_object(objects[0].evaluated_get(dg), depsgraph=dg)
    bpy.context.window.scene = before
    for o in objects:
        D.objects.remove(o)
    D.scenes.remove(scene)
    return out


def nut_mesh(D, model):
    """The file's nut stands on z = 0 and gets the hole it lacks."""
    import bmesh
    body = model.copy()
    body.transform(Matrix.Translation((0, 0, -NUT_MODEL_BOTTOM)))
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=32, radius1=THREAD_RADIUS, radius2=THREAD_RADIUS, depth=10)
    hole = D.meshes.new("nut hole")
    bm.to_mesh(hole)
    bm.free()
    return without(D, body, hole)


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
    black = plain_material(D, KEY, (0.03, 0.03, 0.034), 0.9, 0.35)
    for name in names:
        if name in (SHAFT_MESH, "pin", "nut_lock", SCREW_MODEL, NUT_MODEL):
            continue
        me = meshes[name]
        direction = print_direction(me) if name in R.TRIGGERS else R.X if name in (WHEEL, AXLE) else R.Z
        tag(me, COLOUR.get(name, 1), direction)
        parts.add(name, me)

    home = Vector((*SHAFTS["abxy cap right"][:2], 0))        # where the shaft mesh sits in the file
    for cap, (x, y, turned) in SHAFTS.items():
        me = meshes[SHAFT_MESH].copy()
        turn = Matrix.Rotation(math.radians(90), 4, "Z") if turned else Matrix()
        me.transform(Matrix.Translation((x, y, 0)) @ turn @ Matrix.Translation(-home))
        tag(me, 1, R.Z)
        parts.add("shaft " + cap, me)

    front, back = SCREWS["front"], SCREWS["back"]            # the file has only the front right lock
    to_back = Matrix.Translation(Vector((back["x"], back["y"], 0)) - back["slide"] * BACK_LOCK_OUT) \
        @ Matrix.Rotation(math.atan2(back["slide"].y, back["slide"].x), 4, "Z") \
        @ Matrix.Translation((-front["x"], -front["y"], 0))
    for name, mesh, place in (("pin", "pin", Matrix()), ("nut_lock front", "nut_lock", Matrix()),
                              ("nut_lock back", "nut_lock", to_back)):
        for side in "RL":
            me = meshes[mesh].copy()
            me.transform(place)
            if side == "L":
                me.transform(MIRROR_X)
                me.flip_normals()
            tag(me, 1, R.Z)
            parts.add(f"{name} {side}", me)

    for pair, s in SCREWS.items():
        for side, x in both_sides(s["x"]):
            slide = Vector((math.copysign(1, x) * s["slide"].x, s["slide"].y, 0))
            turn = Matrix.Rotation(math.atan2(slide.y, slide.x), 4, "Z")
            nut = nut_mesh(D, meshes[NUT_MODEL])
            nut.shade_smooth()
            nut.set_sharp_from_angle(angle=math.radians(R.SMOOTH_ANGLE))
            parts.add(f"nut {pair} {side}", nut, Matrix.Translation((x, s["y"], NUT_FLOOR)) @ turn, steel)
            screw = screw_mesh(D, meshes[SCREW_MODEL], s["length"])
            screw.shade_smooth()
            screw.set_sharp_from_angle(angle=math.radians(R.SMOOTH_ANGLE))
            place = Matrix.Translation((x, s["y"], s["seat"]))
            parts.add(f"screw {pair} {side}", screw, place, steel)
            parts.add(f"key {pair} {side}", key_mesh(D), place, black)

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


def stages(keys):
    """Eased from offset to offset; keys are (seconds since the start of the move, offset)."""
    def at(seconds):
        return Vector([along([(t, offset[i]) for t, offset in keys], seconds) for i in range(3)])
    return at


def wheel_paths(slide, seconds, on_peg):
    """The support waits off the board, the wheel comes down beside its peg and tilts onto it (upright `on_peg` s after the
    support started); `slide` s after that start both go along Y over the board and settle in its slot."""
    along_y = Vector((WHEEL_START.x, 0, WHEEL_START.z))
    both = stages([(slide, WHEEL_START), (slide + 1.6, along_y), (slide + 1.7, along_y), (slide + 2.1, Vector())])
    down = stages([(on_peg - 1.7, Vector((-6, 0, 30))), (on_peg - 0.9, Vector((-4, 0, 4))), (on_peg - 0.5, Vector())])

    def support(u):
        return move(both(u * seconds))

    def wheel(u, late):
        t = u * seconds + late
        tilt = Matrix.Rotation(-math.radians(along([(on_peg - 0.45, WHEEL_TILT), (on_peg, 0)], t)), 4, "Y")
        return move(both(t) + down(t)) @ move(WHEEL_FOOT) @ tilt @ move(-WHEEL_FOOT)
    return support, wheel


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


def nut_path(slide):
    """Up the slot, a stop, then slowly sideways over the screw hole."""
    def path(u):
        return move(Vector((0, 0, -20)) * (1 - ease(u / 0.45)) - slide * NUT_SLIDE * (1 - ease((u - 0.55) / 0.4)))
    return path


def screw_path(pair, place, key_leaves):
    """Straight up through its hole until the tip meets the nut, then turned in, one pitch a turn. With key_leaves,
    the key does the same and then drops out."""
    s, axis = SCREWS[pair], place.to_translation()
    in_nut = s["seat"] + s["length"] - NUT_FLOOR
    reach = s["seat"] + s["length"] - s["surface"] + 6       # starts with its tip 6 mm below the case

    def path(u):
        left = in_nut * (1 - min(max((u - 0.42) / 0.43, 0), 1)) + (reach - in_nut) * (1 - ease(u / 0.38))
        turn = -min(left, in_nut) / THREAD_PITCH * 2 * math.pi
        out = 160 * max(u - 0.9, 0) ** 2 * s["key_out"] if key_leaves else 0
        return move(axis + Vector((0, 0, -left - out))) @ Matrix.Rotation(turn, 4, "Z") @ move(-axis)
    return path


class Move:
    """One part's way in, always at full size: it comes from outside the picture (`enters` is the way back out) and
    arrives after `seconds`. With `leaves` it is gone after its path has carried it out of the picture again."""
    ENTER = 0.55        # share of the time the part needs from the edge of the picture to the start of its path

    def __init__(self, start, seconds, path, enters=Vector((0, 0, -1)), leaves=0.0):
        self.start, self.seconds, self.path, self.enters = start, seconds, path, enters
        self.gone = start + seconds + leaves if leaves else math.inf

    def hidden(self, t):
        return t <= self.start or t >= self.gone

    def matrix(self, t, rest):
        u = (t - self.start) / self.seconds
        far = ENTER_WIDTHS * camera_width(self.start) * (1 - min(max(u / self.ENTER, 0), 1)) ** 3
        return move(self.enters * far) @ self.path(u) @ rest


UP, DOWN = Vector((0, 0, 1)), Vector((0, 0, -1))


def camera_width(t):
    return along([(k[0], k[4]) for k in CAMERA_KEYS], t)


def build_moves(parts):
    """{part: Move}. Parts not in it are there from the start and only follow their group."""
    m = {}
    for name, start, seconds in (("front R", 2.2, 4.4), ("front L", 9.4, 2.0), ("back R", 13.0, 1.9), ("back L", 13.0, 1.9)):
        slide = parts.rest["nut " + name].to_3x3() @ Vector((1, 0, 0))
        m["nut " + name] = Move(start, seconds, nut_path(slide))
    m["nut_lock front R"] = Move(6.6, 1.5, straight((0, 0, -13), 0.25))
    m["nut_lock front L"] = Move(11.3, 1.1, straight((0, 0, -18), 0.25))
    for side in "RL":
        m["nut_lock back " + side] = Move(15.0, 1.3, straight((0, 0, -18), 0.25))
    for i, name in enumerate(("R1", "L1")):
        m[name] = Move(17.4 + 0.5 * i, 1.4, straight((0, 0, -45), 0.15))
    m["capacitive"] = Move(19.2, 1.2, straight((0, 0, -45)))
    for i, cap in enumerate(SHAFTS):
        m["shaft " + cap] = Move(19.9 + 0.14 * i, 1.0, straight((0, 0, -45)))
        slow = i < CAPS_IN_CLOSE_UP
        m[cap] = Move(55.4 + 0.65 * i, 1.7, cap_path(*SHAFTS[cap]), UP) if slow else \
            Move(58.6 + 0.12 * (i - CAPS_IN_CLOSE_UP), 1.3, cap_path(*SHAFTS[cap]), UP)
    for i, name in enumerate(("R4", "L4", "R2", "L2")):
        axis, degrees = TRIGGERS["R" + name[1]]
        axis = Vector((-axis.x, axis.y, 0)) if name[0] == "L" else axis
        m[name] = Move(24.2 + 0.4 * i, 1.6, trigger_path(parts.objects[name].data, axis, degrees), UP)
    support, wheel = wheel_paths(slide=5.3, seconds=1.2, on_peg=2.9)
    m["scrollwheel holder"] = Move(28.7, 1.2, support, UP)
    m[WHEEL] = Move(29.8, 1.2, lambda u: wheel(u, late=1.1), UP)
    axle = stages([(0.0, Vector((6, 0, 40))), (0.9, Vector((6, 0, 0))), (1.0, Vector((6, 0, 0))), (1.8, AXLE_LEFT),
                   (4.3, AXLE_LEFT), (5.0, Vector())])
    m[AXLE] = Move(32.0, 1.2, lambda u: move(axle(1.2 * u)), UP)
    for i, name in enumerate(("StickR", "StickL")):
        m[name] = Move(37.3 + 0.4 * i, 1.2, straight((0, 0, 45), 0.18), UP)
        m["pin " + name[-1]] = Move(39.0 + 0.2 * i, 1.0, straight((0, 0, 40), 0.2), UP)
    for name, start, seconds in (("front R", 43.3, 4.4), ("front L", 48.4, 2.3), ("back R", 50.0, 2.5), ("back L", 50.3, 2.5)):
        for kind in ("screw", "key"):
            path = screw_path(name.split()[0], parts.rest["screw " + name], kind == "key")
            m[f"{kind} {name}"] = Move(start, seconds, path, leaves=KEY_LEAVES if kind == "key" else 0.0)
    m["battery"] = Move(52.7, 0.9, straight((0, 0, -60)))
    m["battery cover"] = Move(53.4, 1.1, straight((0, 0, -60), 0.1))
    return m


def group_keys(name):
    if name in ("capacitive", "L1", "R1") or name in SHAFTS or name.startswith(("case_top", "shaft ", "nut")):
        return TOP_AWAY
    if name in BOARD_PARTS:
        return BOARD_AWAY
    return BOTTOM_AWAY


def last_press(cap, t):
    """At the end the buttons are pressed one after the other, 0.5 mm down."""
    start = PRESS_START + 0.05 * list(SHAFTS).index(cap)
    return -0.5 * math.sin(math.pi * min(max((t - start) / 0.45, 0), 1))


def pose(parts, moves, t):
    for name, o in parts.objects.items():
        mv, away = moves.get(name), along(group_keys(name), t)
        o.hide_render = (mv is not None and mv.hidden(t)) or abs(away) > 165
        m = mv.matrix(t, parts.rest[name]) if mv else parts.rest[name]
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
    for node in nt.nodes:
        if node.bl_idname == "ShaderNodeAmbientOcclusion":
            node.samples = 1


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
    bpy.context.window.scene = sc        # not "render": Blender would work out its whole live case again
    parts = build_parts(D, coll)
    moves = build_moves(parts)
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
        pose(parts, moves, t)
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
