r"""Animation of the GripV case fitting itself to a hand, with the handles of its case rig.

Two see-through hands, bones showing, take the controller the way it is held: index on R1, middle on R2, ring on R4,
the pinky round the handle, the palm on the palm swell. The case starts too slim, then its fins rise to meet the
fingers one by one and the palm swell fills the palm. After that a big hand and a small hand each get their own case.
It ends as it began, after one turn round the controller, so the clip loops. The rig moves the case; the hands keep
their bone lengths and their fingertips stay on the controls.

  python tools/render/grip_case_rig_animation.py [-hand hold.blend] [-fps 12] [-quality low|high] [-frames 1-60] [-out name]
      -hand is another posed hand to use instead of blender/hand_gripv.blend: a .blend in Grip.blend's own mm with the
      armature "hand rig" posed on GripV and its skin "hand scan" (right hand; the left one is its mirror image).
      The model and the hold come from the grip_scan project.
      The other options are the same as in grip_animation.py. -out names the folder, so several runs can share the frames of one clip.
      Everything is built in memory: Grip.blend is never saved.
      Writes build/render/animation/case-rig-<date-time>/frame_####.png, animation.mp4 and animation.webp.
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
    sys.exit(subprocess.call([blender, "-b", "--python", os.path.abspath(__file__), "--"] + sys.argv[1:]))

import grip_render as R
import grip_animation as A        # options, mp4 and webp
from mathutils import Matrix, Quaternion, Vector

HAND = os.path.join(R.REPO, "blender", "hand_gripv.blend")
RIG = "case rig"
PARTS_RIG = "parts rig"
VARIANT = "GripV-standard-cap_knob"
SECONDS = 12.0
FRAME_MM = 235.0                            # width of the picture at the controller
TARGET = Vector((0, -47, 27))

# Where each handle is pulled to: (time in s, value). A spring follows these steps, so the case overshoots and
# settles. Local Y of the grip handles points out of the surface; case width X is mirrored (negative = wider).
FINS = ("fin middle handle", "fin ring handle", "fin pinky handle")
MOVES = {
    ("fin middle handle", 1): [(0.4, -9), (2.6, 0), (5.2, 8), (7.4, -8), (9.4, 0)],
    ("fin ring handle", 1):   [(0.45, -9), (3.0, 0), (5.25, 5), (7.45, -6), (9.45, 0)],
    ("fin pinky handle", 1):  [(0.5, -9), (3.4, 0), (5.3, 9), (7.5, -7), (9.5, 0)],
    ("stand handle", 1):      [(0.5, -4), (3.5, 0), (5.3, 12), (7.5, -5), (9.5, 0)],
    ("palm swell", 1):        [(0.4, -5), (3.9, 0), (5.2, 11), (7.4, -5), (9.4, 0)],
    ("thenar surface", 1):    [(0.4, -6), (4.1, 0), (5.2, 6), (7.4, -6), (9.4, 0)],
    ("case width", 0):        [(5.2, -7), (7.4, 4), (9.4, 0)],
}
TRIGGER_BONES = ("R2 button top", "R4 button top")    # of the parts rig: they go sideways with the case width
HAND_SIZE = [(5.2, 1.0), (7.4, -1.0), (9.4, 0.0)]     # 1 big, -1 small
HAND_GROWTH = 0.15                          # a big hand is this much longer than the measured one
SPRING_HZ, SPRING_DAMPING = 1.9, 0.42
HAND_IN, HAND_OUT = 0.9, 9.9                # when the hands start to come and to go
RIDE = (4.7, 5.2)                           # from here on the palm goes where the palm swell goes
# Camera: (time, degrees round the controller, degrees up, distance). 0 = right side, 90 = trigger side.
CAMERA_KEYS = [(0.0, -127, 37, 1.0), (1.6, -75, 30, 1.22), (3.0, 5, 6, 1.22), (4.4, 48, -8, 1.24), (6.2, 72, 4, 1.32),
               (8.3, 112, 6, 1.24), (10.0, 175, 24, 1.22), (12.0, 233, 37, 1.0)]


def smooth(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def pop(x):
    """0 to 1 with a small overshoot."""
    x = min(max(x, 0.0), 1.0) - 1
    return 1 + 2.7 * x ** 3 + 1.7 * x ** 2


def spring(steps, t_end=SECONDS, dt=1 / 480):
    """Damped spring that chases the steps: a function of time. Eased to 0 in the last second, so the clip loops."""
    w = 2 * math.pi * SPRING_HZ
    x = v = 0.0
    out = []
    for n in range(round(t_end / dt) + 1):
        goal = next((val for t, val in reversed(steps) if t <= n * dt), 0.0)
        v += (w * w * (goal - x) - 2 * SPRING_DAMPING * w * v) * dt
        x += v * dt
        out.append(x * smooth(t_end - n * dt))
    return lambda t: out[min(round(t / dt), len(out) - 1)]


def through(keys, t):
    """Smooth curve through keys (Catmull-Rom); the ends run on into each other for the turn of the camera."""
    lap = [k[1:] for k in keys]
    before = (keys[-2][0] - SECONDS, keys[-2][1] - 360, *keys[-2][2:])
    after = (keys[1][0] + SECONDS, keys[1][1] + 360, *keys[1][2:])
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
AWAY = Vector((55, -45, 4))                 # where the hands come from
CONTACT = {"index_dip", "middle_tip", "ring_tip", "pinky_tip", "thumb_tip"}     # where the hand meets the controls
SEGMENTS = {"thumb": ["thumb_metacarpal", "thumb_proximal", "thumb_distal"]}      # bones of the hand rig
for f in FINGERS:
    SEGMENTS[f] = [f"{f}_{part}" for part in ("proximal", "middle", "distal")]
# Where the thumb goes: (time in s, point its tip bone ends at). None = as in the hold.
THUMB_LIFT = 8.0                            # mm from a cap to the middle of the thumb tip
THUMB_KEYS = [(0.0, None), (2.9, None), (3.3, "StickR"), (4.6, "StickR"), (5.0, None), (6.4, "abxy cap down"),
              (6.9, None), (8.2, "StickR"), (9.3, "StickR"), (9.7, None)]
SKIN_CLEAR, SKIN_EDGE = 0.02, 0.9          # how solid the skin is face on and at its outline
WRIST_FADE = (7.0, -20.0)                   # mm behind the wrist where the skin is gone, and where it is full
JOINT_R, CONTACT_R, BONE_R = 3.4, 4.6, 1.9


def load_hand(D, path):
    """The posed hand of the hold: its armature, its skin and the joints they give."""
    with D.libraries.load(path) as (src, dst):
        dst.objects = ["hand rig", "hand scan"]
    rig, skin = dst.objects
    D.scenes[A.SCENE].collection.objects.link(rig)
    bpy.context.window.scene = D.scenes[A.SCENE]
    bpy.context.view_layer.update()
    M = rig.matrix_world
    hold = {"wrist": M @ rig.pose.bones["palm"].head}
    for finger, bones in SEGMENTS.items():
        names = CHAINS[finger][1:]
        for joint, bone in zip(names, bones):
            hold[joint] = M @ rig.pose.bones[bone].head
        hold[names[-1]] = M @ rig.pose.bones[bones[-1]].tail
    D.scenes[A.SCENE].collection.objects.unlink(rig)
    return rig, skin, hold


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


def hand_shape(hold, arm, tops, width, size, t):
    """Every joint of the right hand for the shape the grip has now, and how the palm moved: (joints, matrix)."""
    def moved(bone):
        pb = arm.pose.bones[bone]
        return pb.matrix.translation - pb.bone.matrix_local.translation
    out = Vector((width, 0, 0))
    ride = smooth((t - RIDE[0]) / (RIDE[1] - RIDE[0]))
    away = 1 - smooth((t - HAND_IN) / 1.1) + smooth((t - HAND_OUT - 0.25) / 0.6)
    opened = 1 - smooth((t - HAND_IN - 0.7) / 0.8) + smooth((t - HAND_OUT) / 0.5)
    swell = arm.data.bones["palm swell"].matrix_local.translation
    palm = (Matrix.Translation(swell + (moved("palm swell") + out) * ride + AWAY * away)
            @ Matrix.Scale(1 + HAND_GROWTH * size, 4) @ Matrix.Translation(-swell))
    J = {j: palm @ p for j, p in hold.items()}
    spot = {None: hold["thumb_tip"], **tops}
    a, b, u = next(((p[1], q[1], smooth((t - p[0]) / (q[0] - p[0]))) for p, q in zip(THUMB_KEYS, THUMB_KEYS[1:])
                    if p[0] <= t < q[0]), (None, None, 0.0))
    goals = {"index": hold["index_tip"], "middle": hold["middle_tip"] + out, "ring": hold["ring_tip"] + out,
             "pinky": hold["pinky_tip"] + out + moved("fin pinky handle") * (0.7 * ride),
             "thumb": spot[a].lerp(spot[b], u) + Vector((0, 0, 9 * math.sin(math.pi * u) if a != b else 0))}
    for finger, goal in goals.items():
        names = CHAINS[finger][1:]
        pts = reach([J[n] for n in names], goal + AWAY * away)
        # Open hand: every bone turns towards the way the finger leaves the palm.
        straight = (J[names[0]] - J["wrist"]).normalized()
        bent = [b - a for a, b in zip(pts, pts[1:])]
        for i, d in enumerate(bent):
            turn = Quaternion().slerp(d.rotation_difference(straight), (0.25 if finger == "thumb" else 0.75) * opened)
            pts[i + 1] = pts[i] + turn @ d
        J.update(zip(names, pts))
    return J, palm


def pose_skin(rig, rest, J, hold, palm):
    """Pose the hand rig on the joints. The rig itself carries the move and size of the palm; the finger bones turn from
    their place in the hold by the smallest turn that meets their new direction, so they never twist."""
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
    touch = glow_material(D, "animation hand contact", (1.0, 0.30, 0.0), 0.5)
    meshes = {}
    for kind in ("ball", "ball touch", "rod"):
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
        me.materials.append(touch if kind == "ball touch" else skin)
    parts = []
    for side in (1, -1):
        for j in JOINTS:
            parts.append((side, j, None, D.objects.new(f"hand {j}", meshes["ball touch" if j in CONTACT else "ball"])))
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
    return min((t - HAND_IN - late) / 0.6, (HAND_OUT + 0.55 - late - t) / 0.5)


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
            r = CONTACT_R if a in CONTACT else JOINT_R
            o.location, o.scale = pa, (r * s * thick,) * 3
        else:
            pb = Vector((J[b].x * side, J[b].y, J[b].z))
            d = pb - pa
            o.location = (pa + pb) / 2
            o.rotation_quaternion = d.to_track_quat("Z", "Y")
            o.scale = (BONE_R * s * thick, BONE_R * s * thick, d.length)


# ---------------------------------------------------------------- scene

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


def main():
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    opt = A.options()
    if opt["setup"]:
        sys.exit("no -setup here: this animation is built in memory only")
    hand_file = os.path.abspath(raw[raw.index("-hand") + 1]) if "-hand" in raw else HAND
    bpy.ops.wm.open_mainfile(filepath=R.BLEND, load_ui=False)
    D = bpy.data
    sc = D.scenes[A.SCENE]
    gp = D.node_groups["global"].nodes["global parameters"]
    keep = {k: gp.inputs[k].default_value for k in ("subdivision level", "voxel resolution")}
    R.apply_variant("GripV", next(v for v in R.VARIANTS["GripV"] if v["name"] == VARIANT))
    if opt["quality"] == "low":
        for k, val in keep.items():
            gp.inputs[k].default_value = val
    gp.inputs[R.CASE_BAKE].default_value = False     # the case is live: the rig changes it
    gp.inputs["use rig"].default_value = True
    arm = D.objects[RIG]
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
    for name in {k[1] for k in THUMB_KEYS} - {None}:
        ev = D.objects[name].evaluated_get(dg)
        box = [ev.matrix_world @ Vector(c) for c in ev.bound_box]
        tops[name] = Vector((sum(p.x for p in box) / 8, sum(p.y for p in box) / 8, max(p.z for p in box) + THUMB_LIFT))
    own_material(D, sc)
    rig, skin, hold = load_hand(D, hand_file)
    rest = {"world": rig.matrix_world.copy(), **{b.name: b.matrix.copy() for b in rig.pose.bones}}
    fade = build_skin(D, sc, rig, skin)
    parts = build_hands(D, sc)
    if not R.enable_gpu():
        sc.cycles.device = "CPU"
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    if opt["quality"] == "low":
        sc.render.resolution_percentage = 40
        sc.cycles.samples = 16
        sc.cycles.adaptive_min_samples = 6
        sc.cycles.denoising_prefilter = "FAST"
    moves = {k: spring(v) for k, v in MOVES.items()}
    hand_size = spring(HAND_SIZE)
    # Only the rig: the bones are read without evaluating the whole controller, which the render does once a frame.
    ps = D.scenes.new("animation probe")
    ps.collection.objects.link(arm)
    bpy.context.window.scene = ps
    cam = sc.camera
    cam.rotation_mode = "XYZ"

    count = round(SECONDS * opt["fps"])
    picked = range(1, count + 1)
    if opt["frames"]:
        # 1-40 = every frame, 1-144/12 = every twelfth
        span, _, step = opt["frames"].partition("/")
        a, b = (int(x) for x in span.split("-"))
        picked = range(a, b + 1, int(step or 1))
    name = raw[raw.index("-out") + 1] if "-out" in raw else "case-rig-" + time.strftime("%Y%m%d-%H%M")
    out = os.path.join(R.REPO, "build", "render", "animation", name)
    os.makedirs(out, exist_ok=True)
    start = time.time()
    print(f"PLAN: {len(picked)} frames at {opt['fps']} fps, quality {opt['quality']} -> {out}", flush=True)
    for n in picked:
        t = (n - 1) / opt["fps"]
        pull = {bone: f(t) for (bone, axis), f in moves.items()}
        for (bone, axis), f in moves.items():
            arm.pose.bones[bone].location[axis] = f(t)
        for bone in TRIGGER_BONES:
            parts_rig.pose.bones[bone].location.x = -pull["case width"]
        ps.view_layers[0].update()
        size = hand_size(t)
        J, palm = hand_shape(hold, arm, tops, -pull["case width"], size, t)
        pose_skin(rig, rest, J, hold, palm)
        fade.default_value = smooth((t - HAND_IN) / 0.7) * smooth((HAND_OUT + 0.75 - t) / 0.45)
        place_hands(parts, J, size, t)
        az, el, far = through(CAMERA_KEYS, t)
        az, el = math.radians(az), math.radians(el)
        d = Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)))
        cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        cam.location = TARGET + d * far * FRAME_MM * cam.data.lens / cam.data.sensor_width
        sc.render.filepath = os.path.join(out, f"frame_{n:04d}.png")
        bpy.ops.render.render(write_still=True, scene=sc.name)
        print("RENDERED", n, f"{time.time() - start:.0f} s", flush=True)
    print("DONE", len(picked), "frames in", f"{time.time() - start:.0f} s", "->", out, flush=True)
    if len([f for f in os.listdir(out) if f.startswith("frame_")]) == count:
        A.make_mp4(out, opt["fps"])


if __name__ == "__main__":
    main()
