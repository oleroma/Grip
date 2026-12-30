r"""How a GripV goes together (73 s): nuts, nut locks, bumpers, knob and button shafts into the case top; triggers,
board, scroll wheel, sticks and pins into the case bottom; then the case closes, the four screws go in from below,
the battery and its cover follow, and the caps go on last, because only a closed case gives something to press against.

  python tools/render/grip_assembly_animation.py [-fps 8] [-quality low|medium|high] [-frames 1-60]
      Same options as grip_animation.py (there is no -setup). Frames may also be a list of seconds to look at:
      -at 3,12.5,30. Low and medium quality are
      without the printed-plastic material (grip_quick_look.py). Writes build/render/animation/assembly-<controller>-<date-time>/ (frames, animation.mp4, animation.webp).

Grip.blend is only read. Every part is evaluated once into a plain mesh at its assembled place, and only moves
after that, so a frame costs nothing but its render. The look (material, lights) is the one of the scene "render";
the layer lines and dirt are tied to the part's assembled place ("rest_pos"), so they travel with the part.

Where things go is read from the file: the screw, nut and nut lock places from the "screw bools" cutter, the arc a
trigger slides on from the trigger itself. The moves are in the class's moves(), the camera is in
CAMERA_KEYS of the controller's class.

NOTES. The order is Olex's. Checked against the meshes:
  - nuts go into the case top through the seam and slide sideways onto the screw; the nut lock then fills the slot
  - shafts and the capacitive knob have a collar below the opening: they only go in from the inside
  - how a cap goes on: see grip_cap_animation.py
  - triggers have a step that stops them from the outside: they only go in from the inside, before the board
  - a screw slides freely up to its nut and turns only for the last bit, in the nut
  - the wheel's holder is printed with a support (vertex group "fdm supports"): it is snapped off first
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
import grip_cap_animation as C    # the last part of the clip
import grip_quick_look
from mathutils import Matrix, Vector

SECONDS = 72.5
DEFAULT_FPS = 8
UNDER_LIGHT = 1.6                 # sun from below, only while the camera looks from there
STEEL, KEY, BATTERY = "assembly steel", "assembly hex key", "assembly battery"

AWAY = 165                                    # mm: a group this far from its place is out of the picture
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
    "abxy cap left": (37, -31, True), "dpad cap up": (-49, -22, False), "dpad cap right": (-40, -31, True),
    "dpad cap down": (-49, -40, False), "dpad cap left": (-58, -31, True), "select cap top left": (-20, -19, True),
    "select cap top right": (20, -19, True), "select cap down left": (-20, -31, True),
    "select cap down right": (20, -31, True), "home cap": (0, -52, True),
}
SHAFT_MESH = "abxy button"        # every button uses the same shaft
WHEEL_HIGH = 2.5                  # mm above its place the wheel's holder slides over the edge of the board
WHEEL_START = -45                 # mm along Y: where the wheel gets its support, off the board
HOLDER, HOLDER_SUPPORT = "scrollwheel holder", "scrollwheel holder support"
SUPPORT_GROUP = "fdm supports"             # its vertex group: a printed support, snapped off before assembly
HOLDER_MIDDLE = Vector((19.6, -51.5, 46))  # it turns about this to show its underside
SNAP_OFF = 3.0                             # s: how long that takes; then the wheel comes
SUPPORT_HINGE = Vector((16.2, -51.5, 41))  # the edge the support bends about until it breaks off
WHEEL_FOOT = Vector((18.2, -51.5, 40.6))   # lowest point of the wheel; it tilts round it onto the peg of the support
WHEEL_TILT = 12
AXLE_LEFT = Vector((-2.5, 0, 0))           # the axle in the encoder as far as it goes, clear of the wheel
NUT_SLIDE = 6.95                  # from the middle of the slot's mouth to the screw axis
SCREW_MODEL, SCREW_MODEL_SEAT = "screw M2.5-12 DIN912", -4.6      # points up; seat: the underside of its head
THREAD_RADIUS, THREAD_CORE, THREAD_PITCH = 1.25, 1.0, 0.45       # M2.5, mm
KEY_CORNER, KEY_LENGTH, KEY_ARM, KEY_TIP = 1.155, 58, 20, -0.4   # 2 mm hex key; its tip in the head, from the seat
NUT_MODEL, NUT_MODEL_BOTTOM = "nut M2.5 DIN912", 5.0
CASE_ANGLE = 36                   # degrees: with the render's 24 the rounded inner edges of the case look jagged
FLAT_AREA, LEVEL, BENT_ANGLE = 0.3, 0.9995, 14.0       # mm2, how level, degrees: see shade()
KEY_LEAVES = 0.9                  # s the hex key needs to drop out of the picture
MIRROR_X = Matrix.Scale(-1, 4, (1, 0, 0))


WHOLE, WHOLE_WIDTH = (0, -40, 48), 186       # the view of the closed controller


class GripV:
    """What differs between the controllers. Another one is a class like this in its own small script
    (grip_assembly_gripd_animation.py, grip_assembly_hollow_animation.py)."""
    CONTROLLER, VARIANT = "GripV", "GripV-standard-cap_knob"
    CAPS_FROM = 58.8                  # from here the clip of grip_cap_animation.py plays, up to its soft end
    CASE_STLS = {}                    # case parts taken from exported STLs (path in the repo) instead of Grip.blend
    FASTENED = True                   # with screws, nuts, nut locks and alignment pins
    TOP_AWAY = [(0.0, 0), (22.9, 0), (24.2, 230), (43.4, 230), (45.0, 0)]      # case top and all in it, mm up
    BOTTOM_AWAY = [(0.0, -190), (23.0, -190), (24.3, 0)]                       # case bottom and its parts
    BOARD_AWAY = [(0.0, 170), (26.6, 170), (27.4, 45), (27.6, 45), (28.6, 0)]
    SCREWS = {  # pair: axis and seat of the head read from "screw bools", the case's underside there (mm), how fast the
        # key drops out, way the nut slides in, height the nut pulls down onto; the lock's place: how much further
        # from the screw than the front one, and how much shorter
        "front": dict(x=26.0, y=-8.2, seat=34.2, length=12, surface=30.6, key_out=14, slide=Vector((1, 0, 0)),
                      nut_floor=45.0),
        "back": dict(x=69.85, y=-62.81, seat=21.2, length=25, surface=0.6, key_out=14,
                     slide=Vector((4.62, -2.15, 0)).normalized(), nut_floor=45.0, lock_out=0.72, lock_shorter=0.0),
    }
    BATTERY_SIZE = (35.4, 62.85, 4.8)     # from "GripV cover parameters"; a plain block, the file has no battery
    BATTERY_PLACE = Vector((0, -48, 31.0))
    TRIGGERS = {  # way across the trigger, degrees on its arc at which it is clear of the case
        "R2": (Vector((0.5, 0.866, 0)), 62), "R4": (Vector((0.7934, 0.6088, 0)), 30),
    }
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
        (29.3, -78, 34, (19, -98, 47), 50),
        (31.1, -76, 34, (19, -98, 47), 47),
        (32.4, -80, 36, (14, -92, 50), 84),
        (34.8, -80, 38, (14, -90, 50), 80),
        (35.7, -84, 44, (12, -54, 50), 66),
        (36.8, -84, 44, (12, -54, 50), 66),
        (37.7, -84, 46, (12, -66, 50), 92),
        (39.0, -84, 46, (13, -54, 50), 62),
        (39.9, -82, 46, (13, -54, 50), 62),
        (40.9, -60, 44, (4, -44, 46), 175),
        (41.8, -54, 44, (4, -44, 46), 175),
        (43.4, -50, 40, (0, -42, 40), 205),
        (45.2, 96, 8, (4, -30, 40), 215),
        (46.4, 82, -40, (24, -8, 26), 84),
        (50.6, 76, -44, (24, -8, 28), 74),
        (51.8, 92, -50, (0, -24, 26), 160),
        (53.4, 96, -52, (0, -42, 16), 225),
        (57.2, 84, -54, (0, -42, 20), 215),
        (58.8, -105.64, 46.65, WHOLE, WHOLE_WIDTH),      # where the caps clip starts
    ]

    @classmethod
    def group(cls, name, t):
        """Where the group a part belongs to is at time t."""
        keys = cls.TOP_AWAY if in_top(name) else cls.BOARD_AWAY if name in BOARD_PARTS else cls.BOTTOM_AWAY
        return move((0, 0, along(keys, t)))

    @staticmethod
    def bend(parts, t):
        """For a part that flexes on its way in."""

    @staticmethod
    def moves(parts):
        return {**nut_moves(parts), **top_moves(17.4), **trigger_moves(parts, 24.2), **board_moves(28.7),
                **pin_moves(), **screw_moves(parts), **battery_moves(55.7)}

    @staticmethod
    def set_up_caps():
        """Fits the caps clip to this controller. It is made for GripV: only its wide views change, to the view
        the assembly ends on, so the picture doesn't jump between the two."""
        near = max(k[3] for k in C.CAMERA_KEYS) - 1
        C.CAMERA_KEYS = [(t, WHOLE, d, WHOLE_WIDTH) if width > near else (t, target, d, width)
                         for t, target, d, width in C.CAMERA_KEYS]


SHAPE = GripV                     # main() sets it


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


def case_from_stls(D):
    """{name: mesh} of SHAPE.CASE_STLS. A hollow case takes Blender many minutes to make, so the exported one is used."""
    out = {}
    scene = D.scenes.new("assembly import")          # in an empty one: the import updates the scene it is in
    before, bpy.context.window.scene = bpy.context.window.scene, scene
    for name, path in SHAPE.CASE_STLS.items():
        path = os.path.join(R.REPO, path)
        with open(path, "rb") as f:
            if f.read(7) == b"version":
                sys.exit(f"{path} is only a Git LFS pointer: git lfs pull -I {os.path.relpath(path, R.REPO)}")
        bpy.ops.wm.stl_import(filepath=path)
        o = bpy.context.object
        out[name] = me = o.data
        D.objects.remove(o)
        close(me)
        tag(me, 0, R.Z)
    bpy.context.window.scene = before
    D.scenes.remove(scene)
    return out


def close(me):
    """Mends the few spots where the import leaves an exported case open, so the caps clip can cut it: it keeps one of
    two faces that lie on each other back to back. The other goes too."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if any(e.is_boundary for e in f.edges)
                               and any(len(e.link_faces) > 2 for e in f.edges)], context="FACES")
    if any(e.is_boundary for e in bm.edges):
        sys.exit(f"{me.name} is still open: the caps clip can't cut it")
    bm.to_mesh(me)
    bm.free()


def split_off(me, group):
    """Takes the points of a vertex group (its number) out of `me`; returns them as a new mesh."""
    import bmesh
    inside = {v.index for v in me.vertices if any(g.group == group and g.weight > 0 for g in v.groups)}
    piece = me.copy()
    for mesh, keep in ((piece, True), (me, False)):
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if (v.index in inside) != keep], context="VERTS")
        bm.to_mesh(mesh)
        bm.free()
    return piece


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
    shade(me, colour == 0)


def shade(me, case):
    """Smooth up to an angle, but flat on bigger faces where smooth shading would show streaks or wedges: level ones,
    and those whose shading a sliver on their edge bends (as in grip_stick_story.py)."""
    me.set_sharp_from_angle(angle=math.radians(CASE_ANGLE if case else R.SMOOTH_ANGLE))
    normals, straight_on = me.corner_normals, math.cos(math.radians(BENT_ANGLE))
    for poly in [p for p in me.polygons if p.area > FLAT_AREA and p.use_smooth and (
            abs(p.normal.z) > LEVEL or min(normals[i].vector.dot(p.normal) for i in p.loop_indices) < straight_on)]:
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
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Diagonal((*SHAPE.BATTERY_SIZE, 1)))
    bmesh.ops.bevel(bm, geom=bm.edges[:], offset=1.2, segments=4, profile=0.5, affect="EDGES")
    me = D.meshes.new("battery")
    bm.to_mesh(me)
    bm.free()
    me.transform(Matrix.Translation(SHAPE.BATTERY_PLACE))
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


def shorten(me, by):
    """Takes `by` mm out of the lower, wide part of a nut lock; its foot stays where it is."""
    foot = min(v.co.z for v in me.vertices)
    for v in me.vertices:
        if v.co.z > foot + 1:
            v.co.z -= by


def both_sides(x):
    return (("R", x), ("L", -x))


def build_parts(D, coll):
    hardware = ["pin", "nut_lock", SCREW_MODEL, NUT_MODEL] if SHAPE.FASTENED else []
    names = [n for n in COLOUR if n not in SHAPE.CASE_STLS] + ["L1", "R1", "L2", "R2", "L4", "R4", SHAFT_MESH] + hardware
    meshes = evaluated_meshes(D, names)
    parts = Parts(D, coll)
    for name in names:
        if name == SHAFT_MESH or name in hardware:
            continue
        me = meshes[name]
        if name == HOLDER:
            piece = split_off(me, D.objects[HOLDER].vertex_groups[SUPPORT_GROUP].index)
            tag(piece, COLOUR[HOLDER], R.Z)
            parts.add(HOLDER_SUPPORT, piece)
        direction = print_direction(me) if name in R.TRIGGERS else R.X if name in (WHEEL, AXLE) else R.Z
        tag(me, COLOUR.get(name, 1), direction)
        parts.add(name, me)
    for name, me in case_from_stls(D).items():
        parts.add(name, me)

    home = Vector((*SHAFTS["abxy cap right"][:2], 0))        # where the shaft mesh sits in the file
    for cap, (x, y, turned) in SHAFTS.items():
        me = meshes[SHAFT_MESH].copy()
        turn = Matrix.Rotation(math.radians(90), 4, "Z") if turned else Matrix()
        me.transform(Matrix.Translation((x, y, 0)) @ turn @ Matrix.Translation(-home))
        tag(me, 1, R.Z)
        parts.add("shaft " + cap, me)

    battery = battery_mesh(D)
    battery.shade_smooth()
    parts.add("battery", battery, material=plain_material(D, BATTERY, (0.42, 0.44, 0.47), 0.6, 0.42))
    if SHAPE.FASTENED:
        add_hardware(D, parts, meshes)
    return parts


def add_hardware(D, parts, meshes):
    """Pins, nut locks, nuts, screws and the hex keys."""
    steel = plain_material(D, STEEL, (0.55, 0.56, 0.58), 1.0, 0.3)
    black = plain_material(D, KEY, (0.03, 0.03, 0.034), 0.9, 0.35)
    front, back = SHAPE.SCREWS["front"], SHAPE.SCREWS["back"]            # the file has only the front right lock
    to_back = Matrix.Translation(Vector((back["x"], back["y"], 0)) - back["slide"] * back["lock_out"]) \
        @ Matrix.Rotation(math.atan2(back["slide"].y, back["slide"].x), 4, "Z") \
        @ Matrix.Translation((-front["x"], -front["y"], 0))
    for name, mesh, place in (("pin", "pin", Matrix()), ("nut_lock front", "nut_lock", Matrix()),
                              ("nut_lock back", "nut_lock", to_back)):
        for side in "RL":
            me = meshes[mesh].copy()
            if name == "nut_lock back":
                shorten(me, back["lock_shorter"])
            me.transform(place)
            if side == "L":
                me.transform(MIRROR_X)
                me.flip_normals()
            tag(me, 1, R.Z)
            parts.add(f"{name} {side}", me)

    for pair, s in SHAPE.SCREWS.items():
        for side, x in both_sides(s["x"]):
            slide = Vector((math.copysign(1, x) * s["slide"].x, s["slide"].y, 0))
            turn = Matrix.Rotation(math.atan2(slide.y, slide.x), 4, "Z")
            nut = nut_mesh(D, meshes[NUT_MODEL])
            nut.shade_smooth()
            nut.set_sharp_from_angle(angle=math.radians(R.SMOOTH_ANGLE))
            parts.add(f"nut {pair} {side}", nut, Matrix.Translation((x, s["y"], s["nut_floor"])) @ turn, steel)
            screw = screw_mesh(D, meshes[SCREW_MODEL], s["length"])
            screw.shade_smooth()
            screw.set_sharp_from_angle(angle=math.radians(R.SMOOTH_ANGLE))
            place = Matrix.Translation((x, s["y"], s["seat"]))
            parts.add(f"screw {pair} {side}", screw, place, steel)
            parts.add(f"key {pair} {side}", key_mesh(D), place, black)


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
    begin, along_y = Vector((0, WHEEL_START, WHEEL_HIGH)), Vector((0, 0, WHEEL_HIGH))
    both = stages([(slide, begin), (slide + 1.6, along_y), (slide + 1.7, along_y), (slide + 2.1, Vector())])
    down = stages([(on_peg - 1.7, Vector((-6, 0, 30))), (on_peg - 0.9, Vector((-4, 0, 4))), (on_peg - 0.5, Vector())])

    def support(u):
        t = u * seconds
        shown = Matrix.Rotation(math.radians(along([(0.5, 0), (1.1, -112), (2.4, -112), (3.0, 0)], t)), 4, "X")
        return move(both(t - SNAP_OFF)) @ move(HOLDER_MIDDLE) @ shown @ move(-HOLDER_MIDDLE)

    def snapped(u):
        """The printed support: bent to and fro on the holder until it breaks, then it drops out of the picture."""
        t = u * seconds
        bent = Matrix.Rotation(math.radians(along([(1.3, 0), (1.5, 9), (1.65, 0), (1.85, 13), (2.0, 4), (2.2, 40)], t)), 4, "Y")
        off = Vector((0, 0, -5)) * ease((t - 2.05) / 0.3)
        return move((0, 0, -130 * max(t - 2.2, 0) ** 2)) @ support(min(u, 2.4 / seconds)) \
            @ move(SUPPORT_HINGE + off) @ bent @ move(-SUPPORT_HINGE)

    def wheel(u, late):
        t = u * seconds + late
        tilt = Matrix.Rotation(-math.radians(along([(on_peg - 0.45, WHEEL_TILT), (on_peg, 0)], t)), 4, "Y")
        return move(both(t) + down(t)) @ move(WHEEL_FOOT) @ tilt @ move(-WHEEL_FOOT)
    return support, snapped, wheel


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
    s, axis = SHAPE.SCREWS[pair], place.to_translation()
    in_nut = s["seat"] + s["length"] - s["nut_floor"]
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
    return along([(k[0], k[4]) for k in SHAPE.CAMERA_KEYS], t)


# The moves of the parts, {part: Move}, in steps that a controller's moves() puts together. `at`: when a step starts.
# Parts without a move are there from the start and only follow their group.

def nut_moves(parts):
    m = {}
    for name, start, seconds in (("front R", 2.2, 4.4), ("front L", 9.4, 2.0), ("back R", 13.0, 1.9), ("back L", 13.0, 1.9)):
        slide = parts.rest["nut " + name].to_3x3() @ Vector((1, 0, 0))
        m["nut " + name] = Move(start, seconds, nut_path(slide))
    m["nut_lock front R"] = Move(6.6, 1.5, straight((0, 0, -13), 0.25))
    m["nut_lock front L"] = Move(11.3, 1.1, straight((0, 0, -18), 0.25))
    for side in "RL":
        m["nut_lock back " + side] = Move(15.0, 1.3, straight((0, 0, -18), 0.25))
    return m


def top_moves(at):
    """Bumpers, knob and button shafts, into the case top."""
    m = {}
    for i, name in enumerate(("R1", "L1")):
        m[name] = Move(at + 0.5 * i, 1.4, straight((0, 0, -45), 0.15))
    m["capacitive"] = Move(at + 1.8, 1.2, straight((0, 0, -45)))
    for i, cap in enumerate(SHAFTS):
        m["shaft " + cap] = Move(at + 2.5 + 0.14 * i, 1.0, straight((0, 0, -45)))
    return m


def trigger_moves(parts, at):
    m = {}
    for i, name in enumerate(("R4", "L4", "R2", "L2")):
        axis, degrees = SHAPE.TRIGGERS["R" + name[1]]
        axis = Vector((-axis.x, axis.y, 0)) if name[0] == "L" else axis
        m[name] = Move(at + 0.4 * i, 1.6, trigger_path(parts.objects[name].data, axis, degrees), UP)
    return m


def board_moves(at):
    """Scroll wheel and sticks, onto the board."""
    m = {}
    support, snapped, wheel = wheel_paths(slide=5.3, seconds=1.2, on_peg=2.9)
    m[HOLDER] = Move(at, 1.2, support, UP)
    m[HOLDER_SUPPORT] = Move(at, 1.2, snapped, UP, leaves=2.0)
    at += SNAP_OFF
    m[WHEEL] = Move(at + 1.1, 1.2, lambda u: wheel(u, late=1.1), UP)
    axle = stages([(0.0, Vector((6, 0, 40))), (0.9, Vector((6, 0, 0))), (1.0, Vector((6, 0, 0))), (1.8, AXLE_LEFT),
                   (4.3, AXLE_LEFT), (5.0, Vector())])
    m[AXLE] = Move(at + 3.3, 1.2, lambda u: move(axle(1.2 * u)), UP)
    for i, name in enumerate(("StickR", "StickL")):
        m[name] = Move(at + 8.6 + 0.4 * i, 1.2, straight((0, 0, 45), 0.18), UP)
    return m


def pin_moves():
    return {"pin " + side: Move(42.0 + 0.2 * i, 1.0, straight((0, 0, 40), 0.2), UP) for i, side in enumerate("RL")}


def screw_moves(parts):
    m = {}
    for name, start, seconds in (("front R", 46.3, 4.4), ("front L", 51.4, 2.3), ("back R", 53.0, 2.5), ("back L", 53.3, 2.5)):
        for kind in ("screw", "key"):
            path = screw_path(name.split()[0], parts.rest["screw " + name], kind == "key")
            m[f"{kind} {name}"] = Move(start, seconds, path, leaves=KEY_LEAVES if kind == "key" else 0.0)
    return m


def battery_moves(at):
    return {"battery": Move(at, 0.9, straight((0, 0, -60))),
            "battery cover": Move(at + 0.7, 1.1, straight((0, 0, -60), 0.1))}


def in_top(name):
    return name in ("capacitive", "L1", "R1") or name.startswith(("case_top", "shaft ", "nut"))


def pose(parts, moves, t):
    for name, o in parts.objects.items():
        mv, group = moves.get(name), SHAPE.group(name, t)
        o.hide_render = (mv is not None and mv.hidden(t)) or abs(group.translation.z) > AWAY
        m = mv.matrix(t, parts.rest[name]) if mv else parts.rest[name]
        o.matrix_world = group @ m
    SHAPE.bend(parts, t)


def aim(cam, t):
    az, el, width = (along([(k[0], k[i]) for k in SHAPE.CAMERA_KEYS], t) for i in (1, 2, 4))
    target = Vector([along([(k[0], k[3][i]) for k in SHAPE.CAMERA_KEYS], t) for i in range(3)])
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


class Assembly:
    """Everything up to the closed case."""
    caps = False

    def __init__(self, D, quality):
        self.scene, coll = build_scene(D)
        bpy.context.window.scene = self.scene        # not "render": Blender would work out its whole live case again
        self.parts = build_parts(D, coll)
        self.moves = SHAPE.moves(self.parts)
        self.under = D.objects["render under"]
        self.under.hide_render = False
        device(self.scene)
        if quality == "low":
            grip_quick_look.apply(self.scene, self.parts.printed)
        elif quality == "medium":
            grip_quick_look.apply_medium(self.scene, self.parts.printed)

    def pose(self, t):
        pose(self.parts, self.moves, t)
        el = aim(self.scene.camera, t)
        self.under.data.energy = UNDER_LIGHT * ease(-math.sin(el) * 2)      # only while looking from below


class Caps:
    """The caps clip on the closed case. It starts with the view the assembly ends on."""
    caps = True

    def __init__(self, D, quality):
        D.objects["render under"].hide_render = True
        if quality != "high":
            grip_quick_look.plain_colours(D.materials[R.MATERIAL], plastic=quality == "medium")      # before the clip makes its copies
        R.set_trigger_dirs(D)
        self.scene, self.buttons, self.cuts, self.plane, self.clip = C.build(D, {name.replace("_", " "): me for name, me in case_from_stls(D).items()})
        bpy.context.window.scene = self.scene
        self.clicks = C.click_times(self.buttons)
        for o in D.collections[C.SCENE].objects:
            if o.type == "MESH" and "cutter" not in o.name:
                shade(o.data, o.name.removeprefix("cap animation ") in ("case top", "case bottom", "case middle plate"))
        device(self.scene)
        if quality == "low":
            grip_quick_look.fast_settings(self.scene)
        elif quality == "medium":
            grip_quick_look.medium_settings(self.scene)

    def pose(self, t):
        C.pose(self.scene, self.buttons, self.cuts, self.plane, self.clip, self.clicks, t - SHAPE.CAPS_FROM)


def device(sc):
    if not R.enable_gpu():
        sc.cycles.device = "CPU"
        sc.cycles.denoiser = "OPENIMAGEDENOISE"


def main(shape=GripV):
    global SHAPE
    SHAPE = shape
    SHAPE.set_up_caps()
    opt = A.options()
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    fps = opt["fps"] if "-fps" in raw else DEFAULT_FPS
    bpy.ops.wm.open_mainfile(filepath=R.BLEND, load_ui=False)
    D = bpy.data
    bpy.context.window.scene = D.scenes.new("empty")         # not the file's: Blender would work out its live case
    R.apply_variant(SHAPE.CONTROLLER, next(v for v in R.VARIANTS[SHAPE.CONTROLLER] if v["name"] == SHAPE.VARIANT))
    D.node_groups["global"].nodes["global parameters"].inputs[R.CASE_BAKE].default_value = False
    times = [i / fps for i in range(round(SECONDS * fps))]
    picked = range(len(times))
    if "-at" in raw:
        times = [float(s) for s in raw[raw.index("-at") + 1].split(",")]
        picked = range(len(times))
    elif opt["frames"]:
        a, b = (int(x) for x in opt["frames"].split("-"))
        picked = range(a - 1, b)
    out = os.path.join(R.REPO, "build", "render", "animation", f"assembly-{SHAPE.__name__.lower()}-" + time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(out, exist_ok=True)
    show = None
    start = time.time()
    print(f"PLAN: {len(picked)} frames at {fps} fps, quality {opt['quality']} -> {out}", flush=True)
    for i in picked:
        t = times[i]
        if show is None or show.caps != (t >= SHAPE.CAPS_FROM):
            show = Caps(D, opt["quality"]) if t >= SHAPE.CAPS_FROM else Assembly(D, opt["quality"])
        sc = show.scene
        show.pose(t)
        sc.render.filepath = os.path.join(out, f"frame_{i + 1:04d}.png")
        bpy.ops.render.render(write_still=True, scene=sc.name)
        print("RENDERED", i + 1, f"{time.time() - start:.0f} s", flush=True)
    print("DONE", len(picked), "frames in", f"{time.time() - start:.0f} s", "->", out, flush=True)
    if len(picked) == len(times) and "-at" not in raw:
        A.make_mp4(out, fps)


if __name__ == "__main__":
    main()
