r"""The whole GripV comes apart into its printed parts, screws and board, hovers, and closes again: a 10 s loop.

  python tools/render/grip_expansion_animation.py [-fps 12] [-quality low|medium|high] [-frames 1-60] [-parts]
      -fps      frames per second (default 12). The motion is timed in seconds, so any fps gives the same clip.
      -quality  low (default): 800x600, few samples. medium: 1280x960, smooth plastic without
                print lines, for final clips (grip_quick_look.py). high: 1600x1200, render-script samples.
      -frames   only these output frames, e.g. 1-12 or 40 (to test).
      -parts    make the parts file again. It is also remade when Grip.blend is newer.
      Writes build/render/animation/expansion-<date-time>/ (PNG frames, animation.mp4, looping animation.webp).

Grip.blend is only read, never saved. Its evaluated parts are copied once as plain meshes into
build/render/animation/expansion-parts.blend, so no frame has to work out the case again: only the parts move.
Lights, colours and material are those of grip_render.py; the material's maps follow each part as it moves, and
the lights turn with the camera, so the controller looks as it does in the 3/4 render from every side.
"""
import math
import os
import sys
import time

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
import grip_quick_look
import grip_render as R
from grip_animation import make_mp4
from mathutils import Euler, Matrix, Vector

VARIANT = "GripV-standard-cap_plate"
SCENE = "expansion animation"
OUT = os.path.join(R.REPO, "build", "render", "animation")
PARTS_FILE = os.path.join(OUT, "expansion-parts.blend")
METAL = "expansion metal"

# ---------------------------------------------------------------- parts

HARDWARE = [("pins", 1, R.Z), ("nut lock", 1, R.Z)]     # collections grip_render.py leaves out: colour, layers
MIRRORED = {"pin", "nut_lock"}                          # modelled for one side only
BOARD = {leaf for leaf, colour, *_ in R.LEAVES if colour in (4, -1)}      # the board moves as one part
SCREW_MODEL = "screw M2.5-12 DIN912"
NUT_MODEL = "nut M2.5 DIN912"
SCREW_MODEL_LENGTH = 12.0
SCREW_PARAMETERS = "GripV screw parameters"
SCREWS = [("front", 0, 12.0), ("back", 1, 25.0)]        # name, index of its settings, length in mm (docs/bom.md)
BUTTON_OF = {"abxy caps": "abxy button", "select caps": "select button", "dpad caps": "dpad button", "home cap": "home button"}


def evaluated_mesh(o, dg):
    """The part as a plain mesh, in world coordinates, so its object can stay at the origin."""
    me = bpy.data.meshes.new_from_object(o.evaluated_get(dg), depsgraph=dg)
    me.transform(o.matrix_world)
    return me


def tag(me, colour, direction):
    """What grip_render.py's "render tags" and "Smooth by Angle" modifiers do, stored in the mesh."""
    def board_colour(poly):
        m = me.materials[poly.material_index] if poly.material_index < len(me.materials) else None
        return {"led": 6.0, "pcb": 4.0}.get(m.name if m else "", 5.0)
    colours = [float(colour)] * len(me.polygons) if colour >= 0 else [board_colour(p) for p in me.polygons]
    me.attributes.new("grip_color", "FLOAT", "FACE").data.foreach_set("value", colours)
    me.attributes.new("grip_layer_dir", "FLOAT_VECTOR", "POINT").data.foreach_set("vector", list(direction) * len(me.vertices))
    for old in ("custom_normal", "sharp_edge"):      # Grip.blend's own shading, which would keep some edges smooth
        if old in me.attributes:
            me.attributes.remove(me.attributes[old])
    me.shade_smooth()
    me.set_sharp_from_angle(angle=math.radians(R.SMOOTH_ANGLE))


def centre(me):
    pts = [v.co for v in me.vertices]
    return Vector([(min(p[i] for p in pts) + max(p[i] for p in pts)) / 2 for i in range(3)])


def mirrored(me):
    out = me.copy()
    out.transform(Matrix.Scale(-1, 4, (1, 0, 0)))
    out.flip_normals()
    return out


def shifted(me, by):
    out = me.copy()
    out.transform(Matrix.Translation(by))
    return out


def screw_places(D):
    """(name, tip, length, slot direction) of the two right-hand screws, from the model's own settings."""
    nodes = D.node_groups[SCREW_PARAMETERS].nodes
    out = []
    for name, index, length in SCREWS:
        inputs = nodes[f"{SCREW_PARAMETERS}: {index}"].inputs
        turn = inputs["rotation"].default_value
        out.append((name, Vector(inputs["position"].default_value), length,
                    Vector((math.cos(turn), math.sin(turn), 0))))
    return out


def follow_part(mat):
    """The render material reads world positions. Here parts move, so read positions and face directions in each
    part's own space (where it sits in the closed controller); only the ray casts still need world space."""
    N, L = mat.node_tree.nodes, mat.node_tree.links

    def convert(source, kind, frm, to):
        n = N.new("ShaderNodeVectorTransform")
        n.vector_type, n.convert_from, n.convert_to = kind, frm, to
        L.new(source, n.inputs[0])
        return n.outputs[0]

    for geo in [n for n in N if n.bl_idname == "ShaderNodeNewGeometry"]:
        for name, kind in (("Position", "POINT"), ("True Normal", "NORMAL")):
            targets = [link.to_socket for link in geo.outputs[name].links]
            if not targets:
                continue
            local = convert(geo.outputs[name], kind, "WORLD", "OBJECT")
            for t in targets:
                L.new(local, t)
    for ray in [n for n in N if n.bl_idname == "ShaderNodeRaycast"]:
        for name, kind in (("Position", "POINT"), ("Direction", "VECTOR")):
            L.new(convert(ray.inputs[name].links[0].from_socket, kind, "OBJECT", "WORLD"), ray.inputs[name])


def metal_material(D):
    mat = D.materials.new(METAL)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (0.62, 0.62, 0.64, 1)
    bsdf.inputs["Metallic"].default_value = 1.0
    bsdf.inputs["Roughness"].default_value = 0.28
    return mat


def make_parts():
    """Open Grip.blend, copy its evaluated parts into a scene of plain meshes and write that to PARTS_FILE."""
    bpy.ops.wm.open_mainfile(filepath=R.BLEND, load_ui=False)
    bpy.context.window.scene = bpy.data.scenes.new("empty")         # not the file's: Blender would work out its live case
    D = bpy.data
    variant = next(v for v in R.VARIANTS["GripV"] if v["name"] == VARIANT)
    R.apply_variant("GripV", variant)
    D.node_groups["global"].nodes["global parameters"].inputs[R.CASE_BAKE].default_value = False

    work = D.scenes.new("expansion work")
    hidden = {key.partition(" / ")[2] for key, shown in variant["overrides"].items()
              if key.startswith(R.SHOW + " /") and not shown}
    found = {}      # object name -> (collection, colour, layer direction)
    for leaf, colour, direction in [l[:3] for l in R.LEAVES] + HARDWARE + [("screws DIN912", 0, R.Z)]:
        if leaf in hidden:
            continue
        for o in list(D.collections[leaf].all_objects):
            if o.type == "MESH" and o.name not in found:
                found[o.name] = (leaf, colour, direction)
                o.hide_viewport = False
                work.collection.objects.link(o)
    bpy.context.window.scene = work
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    meshes = {name: evaluated_mesh(D.objects[name], dg) for name in found}
    meshes = {name: me for name, me in meshes.items() if me.polygons}

    sc = D.scenes.new(SCENE)
    R.render_settings(sc)
    src = D.scenes[R.SCENE]
    sc.unit_settings.scale_length = src.unit_settings.scale_length
    sc.world = src.world
    sc.collection.children.link(D.collections[R.STAGE])
    printed = src.view_layers[0].material_override.copy()
    follow_part(printed)
    metal = metal_material(D)

    def add(name, me, kind, mat=printed):
        me.materials.clear()
        me.materials.append(mat)
        o = D.objects.new(f"expansion {name}", me)
        o["part"], o["kind"] = name, kind
        o["pivot"] = centre(me)
        sc.collection.objects.link(o)
        return o

    for name, me in meshes.items():
        leaf, colour, direction = found[name]
        if name in BUTTON_OF.values() or leaf == "screws DIN912":
            continue
        tag(me, colour, direction or R.largest_flat_normal(D.objects[name]))
        if leaf == "case top":
            me.transform(Matrix.Translation((0, 0, R.PARTING_GAP)))
        o = add(name, me, "board" if leaf in BOARD else leaf)
        if leaf in ("case top", "case bottom"):      # keeps the big flat faces flat where they meet rounded edges
            flat = o.modifiers.new("Weighted Normal", "WEIGHTED_NORMAL")
            flat.keep_sharp, flat.weight = True, 100
        if name in MIRRORED:
            add(f"{name} left", mirrored(me), leaf)
    # one shaft model per button group stands for every button of that group
    for name, me in list(meshes.items()):
        shaft = BUTTON_OF.get(found[name][0])
        if not shaft:
            continue
        by = centre(me) - centre(meshes[shaft])
        button = shifted(meshes[shaft], (by.x, by.y, 0))
        tag(button, 1, R.Z)
        add(f"shaft of {name}", button, "shaft")
    # screws and nuts: the reference models, put where the model's settings place their holes
    for name, tip, length, slot in screw_places(D):
        screw = screw_mesh(meshes[SCREW_MODEL], length, tip)
        nut = meshes[NUT_MODEL].copy()
        nut.transform(Matrix.Translation(Vector((tip.x, tip.y, nut_height(meshes["case_top"], tip, slot))) - centre(nut)))
        for part, me in (("screw", screw), ("nut", nut)):
            me.shade_smooth()
            me.set_sharp_from_angle(angle=math.radians(R.SMOOTH_ANGLE))
            add(f"{part} {name}", me, part, metal)["slot"] = slot
            add(f"{part} {name} left", mirrored(me), part, metal)["slot"] = Vector((-slot.x, slot.y, 0))

    os.makedirs(OUT, exist_ok=True)
    D.libraries.write(PARTS_FILE, {sc}, fake_user=True)
    print("PARTS", len(sc.collection.objects), "->", PARTS_FILE, flush=True)


def screw_mesh(model, length, tip):
    """The 12 mm screw model made `length` long, tip up at `tip` (screws go in from below)."""
    me = model.copy()
    c = centre(me)
    me.transform(Matrix.Translation(-c))
    half = max(v.co.z for v in me.vertices)
    wide = max(v.co.xy.length for v in me.vertices)
    head_up = max(v.co.z for v in me.vertices if v.co.xy.length > 0.95 * wide) > 0
    if head_up:
        me.transform(Matrix.Rotation(math.pi, 4, "X"))
    for v in me.vertices:
        if v.co.z > 0:
            v.co.z += length - SCREW_MODEL_LENGTH
    me.transform(Matrix.Translation(tip - Vector((0, 0, half + length - SCREW_MODEL_LENGTH))))
    return me


def nut_height(case_top, tip, slot):
    """Middle of the nut pocket: the gap a ray along the screw meets, beside the screw hole on the slot side."""
    from mathutils.bvhtree import BVHTree
    tree = BVHTree.FromPolygons([v.co for v in case_top.vertices], [p.vertices[:] for p in case_top.polygons])
    beside = tip + slot * 2.1
    hits, z = [], 39.0
    while (hit := tree.ray_cast(Vector((beside.x, beside.y, z)), Vector((0, 0, 1)))[0]) is not None:
        hits.append(hit.z)
        z = hit.z + 1e-3
    print("nut pocket at", tuple(round(c, 1) for c in tip), "surfaces", [round(h, 2) for h in hits], flush=True)
    gaps = [(a, b) for a, b in zip(hits[1::2], hits[2::2]) if b < tip.z + 3]
    return sum(gaps[0]) / 2 if gaps else tip.z - 2


# ---------------------------------------------------------------- motion

SECONDS = 10.0
OPEN_START = 0.5
CLOSE_END = 8.55        # closing plays the opening backwards, the last part out goes in first
CLOSE_SPEED = 1.1       # and a little faster
KEYS_PER_FRAME = 4      # keys between frames, so motion blur follows the real path
SHUTTER = 0.2
PRESS_MM = 1.4          # after closing, a wave of presses runs over the buttons
PRESS_START, PRESS_LENGTH, PRESS_SPREAD = 8.65, 0.45, 0.7


class Leg:
    """One straight move of a part: how far (mm), when it starts and how long it takes (s), full turns on the way."""
    def __init__(self, by, start, length, turns=0.0):
        self.by, self.start, self.length, self.turns = Vector(by), start, length, turns

    def amount(self, t):
        if t < self.start + self.length:
            return ease_out_back((t - self.start) / self.length)
        close_end = CLOSE_END - (self.start - OPEN_START) / CLOSE_SPEED
        return 1 - ease_in_out((t - (close_end - self.length / CLOSE_SPEED)) / (self.length / CLOSE_SPEED))


def ease_out_back(x):
    """Fast start, goes a little past the end and comes back."""
    x = min(max(x, 0), 1)
    over = 1.1
    return 1 + (over + 1) * (x - 1) ** 3 + over * (x - 1) ** 2


def ease_in_out(x):
    x = min(max(x, 0), 1)
    return 4 * x ** 3 if x < 0.5 else 1 - (2 - 2 * x) ** 3 / 2


def smooth_keys(keys, t):
    """Value at time t between (time, value) keys, easing in and out of each."""
    for (t0, a), (t1, b) in zip(keys, keys[1:]):
        if t <= t1:
            x = min(max((t - t0) / (t1 - t0), 0), 1)
            return a + (b - a) * x * x * (3 - 2 * x)
    return keys[-1][1]


CASE_TOP_UP = 52
CASE_BOTTOM_DOWN = -38


def legs_of(kind, part, pivot, slot):
    """How each part leaves. Heights stack like the real build: caps, face plate, case top, button shafts,
    sticks and wheel, board, triggers and pins, case bottom, battery cover, screws."""
    side = 1 if pivot.x > 0 else -1
    wave = (pivot.x + 70) / 140         # 0 at the left end, 1 at the right
    match kind:
        case "case top":
            return [Leg((0, 0, CASE_TOP_UP), 1.75, 1.1)]
        case "case bottom":
            return [Leg((0, 0, CASE_BOTTOM_DOWN), 1.35, 1.1)]
        case "battery cover":
            return [Leg((0, 0, -72), 1.0, 1.1)]
        case "home cap" | "abxy caps" | "select caps" | "dpad caps":
            return [Leg((0, 0, 94), 0.95 + 0.6 * wave, 0.9)]
        case "capacitive":
            return [Leg((0, 0, 70), 1.7, 1.0)]
        case "shaft":
            return [Leg((0, 0, 27), 2.1 + 0.4 * wave, 0.8)]
        case "sticks":
            return [Leg((0, 0, 24), 2.1 + 0.15 * side, 0.9, turns=0.5 * side)]
        case "scrollwheel":
            spread = {"scrollwheel core (alpakka)": -16, "scrollwheel (alpakka)": -7}.get(part, 3)
            return [Leg((0, 0, 22), 2.2, 0.8), Leg((spread, 0, 0), 2.6, 0.7)]
        case "bumpers":
            return [Leg((8 * side, 26, 4), 1.9, 0.9)]
        case "render trigger L2" | "render trigger R2":
            return [Leg((0, 6, -7), 2.0, 0.9)]
        case "render trigger L4" | "render trigger R4":
            return [Leg((6 * side, -4, -5), 2.1, 0.9)]
        case "pins":
            return [Leg((10 * side, 0, -16), 1.8, 0.9)]
        case "nut":
            return [Leg((0, 0, CASE_TOP_UP), 1.75, 1.1), Leg(slot * 11, 2.6, 0.6), Leg((0, 0, -14), 2.75, 0.6, turns=0.5)]
        case "nut lock":
            return [Leg((0, 0, CASE_TOP_UP), 1.75, 1.1), Leg((-12 * side, 0, -8), 2.45, 0.7)]
        case "screw":
            return [Leg((0, 0, -30), OPEN_START + (0 if side > 0 else 0.15), 1.0, turns=-5), Leg((0, 0, -48), 1.2, 1.1)]
        case _:
            return []


HOVER_MM, HOVER_TILT = 1.3, math.radians(3.0)
TILTING = {"home cap", "abxy caps", "select caps", "dpad caps", "shaft", "nut", "nut lock", "pins", "sticks", "scrollwheel",
           "bumpers", "capacitive"}
PRESSED = {"home cap", "abxy caps", "select caps", "dpad caps", "shaft"}


def pose(kind, legs, pivot, t):
    """World matrix of a part at time t."""
    amounts = [leg.amount(t) for leg in legs]
    move = sum((leg.by * a for leg, a in zip(legs, amounts)), Vector())
    turn = sum(leg.turns * a for leg, a in zip(legs, amounts)) * 2 * math.pi
    free = min(max(min(amounts, default=0), 0), 1) ** 2          # 0 in place, 1 fully out: only then it floats
    phase = 2 * math.pi * 3 * t / SECONDS + pivot.x * 0.05 + pivot.y * 0.03
    move += Vector((0, 0, free * HOVER_MM * math.sin(phase)))
    if kind in PRESSED:
        x = (t - PRESS_START - PRESS_SPREAD * (pivot.x + 70) / 140) / PRESS_LENGTH
        if 0 < x < 1:
            move.z -= PRESS_MM * math.sin(math.pi * x)
    tilt = free * HOVER_TILT * (kind in TILTING)
    spin = Euler((tilt * math.sin(phase + 1), tilt * math.cos(phase), turn)).to_matrix().to_4x4()
    return Matrix.Translation(pivot + move) @ spin @ Matrix.Translation(-pivot)


# ---------------------------------------------------------------- camera

# The camera goes once round: opening in the 3/4 top back view, a slow look at the trigger side while the parts
# are out, closing in the other 3/4 view. It passes the narrow ends quickly.
# Degrees of turn and height angle over time; how far away it is and what height it looks at follow the parts.
TURN = [(0.0, -8), (1.2, 0), (2.7, 25), (4.0, 118), (5.5, 185), (6.9, 300), (8.5, 342), (10.0, 352)]
RISE = [(0.0, 36), (1.1, 30), (3.0, 24), (5.0, 18), (7.2, 30), (10.0, 36)]
LOOK_Y = -44.0          # middle of the case, front to back
LENS = 70
SENSOR = 36
MARGIN = 1.0            # room for the parts' boxes, which are looser than the parts
FRAMING_STEP = 0.05     # s between the moments the framing is worked out for
FRAMING_REACH = 0.35    # s the camera moves out before parts need the room, and stays out after


def looping_turn(t):
    """TURN as a smooth curve through its keys (no stop at each key), with the same speed at both ends."""
    ts = [k[0] for k in TURN]
    vs = [k[1] for k in TURN]
    n = len(ts)

    def slope(i):
        if i in (0, n - 1):
            return ((vs[1] - vs[0]) + (vs[-1] - vs[-2])) / ((ts[1] - ts[0]) + (ts[-1] - ts[-2]))
        return (vs[i + 1] - vs[i - 1]) / (ts[i + 1] - ts[i - 1])

    i = next((i for i in range(n - 1) if t <= ts[i + 1]), n - 2)
    h = ts[i + 1] - ts[i]
    x = (t - ts[i]) / h
    return ((2 * x ** 3 - 3 * x ** 2 + 1) * vs[i] + (x ** 3 - 2 * x ** 2 + x) * h * slope(i)
            + (-2 * x ** 3 + 3 * x ** 2) * vs[i + 1] + (x ** 3 - x ** 2) * h * slope(i + 1))


def view_direction(t):
    """(from the controller to the camera, turn of the lights) at time t."""
    turn, rise = math.radians(looping_turn(t)), math.radians(smooth_keys(RISE, t))
    start = R.VIEWS["three_quarter"]
    az = math.atan2(start.y, start.x) + turn
    return Vector((math.cos(az) * math.cos(rise), math.sin(az) * math.cos(rise), math.sin(rise))), turn


def facing(direction):
    return (-direction).to_track_quat("-Z", "Y").to_matrix()


class Framing:
    """Camera distance and look-at height that keep every part in the picture, eased over time and looping."""
    def __init__(self, parts, aspect):
        self.count = round(SECONDS / FRAMING_STEP)
        boxes = [(kind, legs, pivot, [Vector(c) for c in o.bound_box]) for o, kind, pivot, legs in parts]
        tan_x = SENSOR / 2 / LENS
        heights, distances = [], []
        clouds = []
        for i in range(self.count):
            t = i * FRAMING_STEP
            clouds.append([m @ c for kind, legs, pivot, box in boxes for m in [pose(kind, legs, pivot, t)] for c in box])
            heights.append((min(p.z for p in clouds[-1]) + max(p.z for p in clouds[-1])) / 2)
        self.heights = self.eased(heights)
        for i, cloud in enumerate(clouds):
            turned = facing(view_direction(i * FRAMING_STEP)[0]).transposed()
            seen = [turned @ (p - Vector((0, LOOK_Y, self.heights[i]))) for p in cloud]
            distances.append(max(p.z + MARGIN * max(abs(p.x), abs(p.y) * aspect) / tan_x for p in seen))
        reach = round(FRAMING_REACH / FRAMING_STEP)
        self.distances = self.eased([max(distances[(i + k) % self.count] for k in range(-reach, reach + 1))
                                     for i in range(self.count)])

    def eased(self, values):
        """Average over FRAMING_REACH to each side, nearer moments counting more."""
        reach = round(FRAMING_REACH / FRAMING_STEP)
        weights = {k: 1 + math.cos(math.pi * k / (reach + 1)) for k in range(-reach, reach + 1)}
        return [sum(w * values[(i + k) % self.count] for k, w in weights.items()) / sum(weights.values())
                for i in range(self.count)]

    def at(self, values, t):
        i, part = divmod(t / FRAMING_STEP, 1)
        return values[int(i) % self.count] * (1 - part) + values[(int(i) + 1) % self.count] * part

    def camera(self, t):
        d = view_direction(t)[0]
        target = Vector((0, LOOK_Y, self.at(self.heights, t)))
        return Matrix.Translation(target + d * self.at(self.distances, t)) @ facing(d).to_4x4()


# ---------------------------------------------------------------- render

def key_matrix(o, m, frame, last):
    """Key an object's place; the turn stays continuous with the key before it."""
    o.rotation_mode = "QUATERNION"
    loc, rot, _ = m.decompose()
    if o.name in last and rot.dot(last[o.name]) < 0:
        rot.negate()
    last[o.name] = rot
    o.location, o.rotation_quaternion = loc, rot
    o.keyframe_insert("location", frame=frame)
    o.keyframe_insert("rotation_quaternion", frame=frame)


MIRRORED_LIGHTS = ("render softbox", "render rim")


def keep_glare_off_board(sc):
    """Seen from low angles the flat board mirrors a whole light and turns white: these light only the other parts."""
    lit = bpy.data.collections.new("expansion parts without board")
    for o in sc.collection.objects:
        if o.get("kind", "board") != "board":
            lit.objects.link(o)
    for light in bpy.data.collections[R.STAGE].objects:
        if light.name.startswith(MIRRORED_LIGHTS):
            light.light_linking.receiver_collection = lit


def animate(sc, fps, frames):
    """Keys for the frames that get rendered, and just around them for the motion blur."""
    D = bpy.data
    cd = D.cameras.new("expansion cam")
    cd.lens, cd.sensor_width = LENS, SENSOR
    cd.clip_start, cd.clip_end = 1, 20000
    cam = D.objects.new("expansion cam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    turner = D.objects.new("expansion lights turn", None)
    turner.location = (0, LOOK_Y, 0)
    sc.collection.objects.link(turner)
    bpy.context.view_layer.update()
    for light in D.collections[R.STAGE].objects:
        light.parent = turner
        light.matrix_parent_inverse = turner.matrix_world.inverted()
    keep_glare_off_board(sc)
    parts = [(o, o["kind"], Vector(o["pivot"])) for o in sc.collection.objects if "part" in o]
    parts = [(o, k, p, legs_of(k, o["part"], p, Vector(o.get("slot", (0, 0, 0))))) for o, k, p in parts]
    framing = Framing(parts, sc.render.resolution_x / sc.render.resolution_y)
    bpy.context.preferences.edit.keyframe_new_interpolation_type = "LINEAR"
    steps = range((frames[0] - 1) * KEYS_PER_FRAME, (frames[-1] + 1) * KEYS_PER_FRAME + 1)
    last = {}
    for s in steps:
        frame = s / KEYS_PER_FRAME
        t = (frame - 1) / fps % SECONDS
        turn = view_direction(t)[1]
        key_matrix(cam, framing.camera(t), frame, last)
        turner.rotation_euler.z = turn + 2 * math.pi * ((frame - 1) / fps // SECONDS)
        turner.keyframe_insert("rotation_euler", index=2, frame=frame)
        for o, kind, pivot, legs in parts:
            key_matrix(o, pose(kind, legs, pivot, t), frame, last)


def options():
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    opt = {"fps": "12", "quality": "low", "frames": None, "out": time.strftime("expansion-%Y%m%d-%H%M")}
    for name in opt:
        if f"-{name}" in raw:
            opt[name] = raw[raw.index(f"-{name}") + 1]
    return dict(opt, fps=int(opt["fps"]), parts="-parts" in raw)


def main():
    opt = options()
    if opt["parts"] or not os.path.exists(PARTS_FILE) or os.path.getmtime(PARTS_FILE) < os.path.getmtime(R.BLEND):
        make_parts()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(PARTS_FILE) as (_, wanted):
        wanted.scenes = [SCENE]
    sc = bpy.data.scenes[SCENE]
    bpy.context.window.scene = sc
    count = round(SECONDS * opt["fps"])
    first, _, final = (opt["frames"] or f"1-{count}").partition("-")
    frames = range(int(first), int(final or first) + 1)
    sc.render.fps = opt["fps"]
    sc.render.use_motion_blur, sc.render.motion_blur_shutter = True, SHUTTER
    animate(sc, opt["fps"], frames)
    if not R.enable_gpu():
        sc.cycles.device, sc.cycles.denoiser = "CPU", "OPENIMAGEDENOISE"
    if opt["quality"] == "low":
        sc.render.resolution_percentage = 50
        sc.cycles.samples, sc.cycles.adaptive_min_samples = 24, 8
    elif opt["quality"] == "medium":
        case = next(o for o in sc.collection.objects if o.get("kind") == "case top")
        grip_quick_look.apply_medium(sc, case.data.materials[0])        # all printed parts share it
        sc.render.use_motion_blur = False       # its soft edges turn grainy with so few samples
    out = os.path.join(OUT, opt["out"])
    os.makedirs(out, exist_ok=True)
    start = time.time()
    print(f"PLAN: {len(frames)} frames at {opt['fps']} fps, quality {opt['quality']} -> {out}", flush=True)
    for n in frames:
        sc.frame_set(n)
        sc.render.filepath = os.path.join(out, f"frame_{n:04d}.png")
        bpy.ops.render.render(write_still=True, scene=sc.name)
        print("RENDERED", n, f"{time.time() - start:.0f} s", flush=True)
    if len(frames) == count:
        make_mp4(out, opt["fps"])


if __name__ == "__main__":
    main()
