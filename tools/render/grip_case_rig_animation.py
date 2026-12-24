r"""Animation of the GripV case fitting itself to a hand, with the handles of its case rig.

Two hands of joints and bones close round the grip. Each finger pulls its own fin, the palm and the thumb base fill
out, then a big hand and a small hand each get their own case. It ends as it began, after one turn round the
controller, so the clip loops. The hands are only drawn: they follow the surface, the rig moves the case.

  python tools/render/grip_case_rig_animation.py [-fps 12] [-quality low|high] [-frames 1-60] [-out name]
      Same options as grip_animation.py. -out names the folder, so several runs can share the frames of one clip.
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
from mathutils import Vector
from mathutils.bvhtree import BVHTree

RIG = "case rig"
PARTS_RIG = "parts rig"
GRIP = "GripV grip with stick holes"        # light stand-in for the case: the hands follow its surface
VARIANT = "GripV-standard-cap_knob"
SECONDS = 12.0
FRAME_MM = 235.0                            # width of the picture at the controller
TARGET = Vector((0, -47, 27))

# Where each handle is pulled to: (time in s, value). A spring follows these steps, so the case overshoots and
# settles. Local Y of the grip handles points out of the surface; case width X is mirrored (negative = wider).
FINS = ("fin middle handle", "fin ring handle", "fin pinky handle")
MOVES = {
    ("fin middle handle", 1): [(2.0, -2), (2.2, 0), (3.0, 9), (3.7, 1), (5.2, 11), (7.4, -9), (9.4, 0)],
    ("fin ring handle", 1):   [(2.05, -2), (2.25, 0), (3.35, 9), (4.05, 1), (5.25, 12), (7.45, -9), (9.45, 0)],
    ("fin pinky handle", 1):  [(2.1, -2), (2.3, 0), (3.7, 9), (4.4, 1), (5.3, 12), (7.5, -9), (9.5, 0)],
    ("stand handle", 1):      [(4.0, 7), (4.6, 0), (5.3, 12), (7.5, -9), (9.5, 0)],
    ("palm swell", 1):        [(2.0, -3), (2.2, 0), (4.2, 8), (4.8, 1), (5.2, 12), (7.4, -9), (9.4, 0)],
    ("thenar surface", 1):    [(4.3, 5), (4.8, 0), (5.2, 6), (7.4, -6), (9.4, 0)],
    ("case width", 0):        [(5.2, -7), (7.4, 4), (9.4, 0)],
}
TRIGGER_BONES = ("R2 button top", "R4 button top")    # of the parts rig: they go sideways with the case width
HAND_SIZE = [(5.2, 1.0), (7.4, -1.0), (9.4, 0.0)]     # 1 big, -1 small: thickness and reach of the hand
SPRING_HZ, SPRING_DAMPING = 1.9, 0.42
HAND_IN, HAND_OUT = 1.0, 9.9                # when the hands come and go
# Camera: (time, degrees round the controller, degrees up, distance). 0 = right side, 90 = trigger side.
CAMERA_KEYS = [(0.0, -127, 37, 1.0), (2.2, -48, 20, 1.0), (3.6, 22, -4, 0.98), (4.9, 52, -10, 1.08), (6.2, 72, 2, 1.2),
               (8.3, 112, 4, 1.02), (10.0, 175, 22, 1.0), (12.0, 233, 37, 1.0)]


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
CHAINS = {"thumb": ["wrist", "thumb 1", "thumb 2", "thumb 3", "thumb 4"]}
for f in FINGERS:
    CHAINS[f] = ["wrist"] + [f"{f} {n}" for n in range(1, 5)]
BONES = [(a, b) for c in CHAINS.values() for a, b in zip(c, c[1:])]
BONES += [("index 1", "middle 1"), ("middle 1", "ring 1"), ("ring 1", "pinky 1")]
# Where each knuckle sits on the outside of the handle, seen from inside it.
KNUCKLES = {"middle": (1, -0.3, 0.2), "ring": (1, -0.55, -0.02), "pinky": (1, -0.8, -0.28)}
CONTACT = {"middle 3": "fin middle handle", "ring 3": "fin ring handle", "pinky 3": "fin pinky handle",
           "thumb 1": "thenar surface"}
JOINT_R, CONTACT_R, BONE_R = 3.0, 3.7, 1.6


def grip_surface(D):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = D.objects[GRIP].evaluated_get(dg)
    me = ev.to_mesh()
    tree = BVHTree.FromPolygons([ev.matrix_world @ v.co for v in me.vertices], [tuple(p.vertices) for p in me.polygons])
    ev.to_mesh_clear()
    return tree


def on_surface(tree, centre, direction, off):
    """The point where a ray from outside meets the grip, lifted off it."""
    d = Vector(direction).normalized()
    hit, normal, _, _ = tree.ray_cast(centre + d * 150, -d)
    if hit is None:
        return centre + d * 30
    return hit + (normal if normal.dot(d) > 0 else -normal) * off


def hand_joints(tree, arm, size, stick_top):
    """World position of every joint of the right hand for the shape the grip has now."""
    J = {}
    off = 4.0 + 0.8 * size
    for f, fin in zip(FINGERS[1:], FINS):
        pb = arm.pose.bones[fin]
        p, n = pb.matrix.translation, pb.matrix.to_3x3().col[1].normalized()
        core = p - n * 24 + Vector((3, 0, 0))
        out, inner = Vector((1, 0, 0)), Vector((-1, 0, 0))
        J[f"{f} 1"] = on_surface(tree, core, KNUCKLES[f], off)
        J[f"{f} 2"] = on_surface(tree, core, out * 0.9 + n * 0.8, off + 1)
        J[f"{f} 3"] = p + n * off
        J[f"{f} 4"] = on_surface(tree, core, inner * 0.75 + n * 0.8, off)
    core = Vector((62, -25, 42))
    J["index 1"] = on_surface(tree, core, (1, -0.2, 0), off)
    J["index 2"] = on_surface(tree, core, (0.8, 0.8, 0), off + 2)
    J["index 3"] = on_surface(tree, Vector((56, -25, 44)), (0, 1, 0), off + 4)
    J["index 4"] = on_surface(tree, Vector((43, -25, 45)), (0, 1, 0), off + 2)
    th = arm.pose.bones["thenar surface"].matrix
    palm = arm.pose.bones["palm swell"].matrix.translation
    J["wrist"] = palm + Vector((8 + 4 * size, -36 - 9 * size, -4 - 3 * size))
    J["thumb 1"] = on_surface(tree, Vector((62, -68, 32)), (0.75, -0.75, 0.3), off)
    J["thumb 2"] = on_surface(tree, Vector((62, -62, 42)), (0.6, -0.5, 0.75), off + 1)
    J["thumb 4"] = stick_top + Vector((2, -1, off))
    J["thumb 3"] = J["thumb 2"].lerp(J["thumb 4"], 0.55) + Vector((0, 0, 7))
    return J


def glow_material(D, name, colour, glow):
    m = D.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*colour, 1)
    b.inputs["Roughness"].default_value = 0.35
    b.inputs["Emission Color"].default_value = (*colour, 1)
    b.inputs["Emission Strength"].default_value = glow
    return m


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
        for j in dict.fromkeys(x for c in CHAINS.values() for x in c):
            parts.append((side, j, None, D.objects.new(f"hand {j}", meshes["ball touch" if j in CONTACT else "ball"])))
        for a, b in BONES:
            parts.append((side, a, b, D.objects.new(f"hand {a} - {b}", meshes["rod"])))
    for *_, o in parts:
        o.rotation_mode = "QUATERNION"
        coll.objects.link(o)
    return parts


def grown(joint, t):
    """How far a joint has appeared (0 to 1): wrist first, fingertips last, and back the other way."""
    n = 0 if joint == "wrist" else int(joint.split()[1])
    late = 0.09 * n + (0.05 * (["thumb"] + list(FINGERS)).index(joint.split()[0]) if n else 0)
    return min((t - HAND_IN - late) / 0.6, (HAND_OUT + 0.55 - late - t) / 0.5)


def place_hands(parts, J, pull, size, t):
    pos, scale = {}, {}
    for j, p in J.items():
        g = grown(j, t)
        away = 1 - smooth(g)
        pos[j] = p + Vector((34, -26, 6)) * away
        scale[j] = max(pop(g), 0.0) if g > 0 else 0.0
    thick = 1 + 0.25 * size
    for side, a, b, o in parts:
        s = scale[a] if b is None else min(scale[a], scale[b])
        o.hide_render = s <= 0.01
        if o.hide_render:
            continue
        pa = Vector((pos[a].x * side, pos[a].y, pos[a].z))
        if b is None:
            r = JOINT_R
            if a in CONTACT:                # a pulling finger swells up
                r = CONTACT_R * (1 + 0.03 * abs(pull.get(CONTACT[a], 0)))
            o.location, o.scale = pa, (r * s * thick,) * 3
        else:
            pb = Vector((pos[b].x * side, pos[b].y, pos[b].z))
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


def probe_scene(D):
    """Only the light grip and its rig: gives the surface without evaluating the whole controller."""
    ps = D.scenes.new("animation probe")
    for name in (GRIP, RIG):
        ps.collection.objects.link(D.objects[name])
    return ps


def main():
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    opt = A.options()
    if opt["setup"]:
        sys.exit("no -setup here: this animation is built in memory only")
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
    ps = probe_scene(D)
    bpy.context.window.scene = sc
    R.led_lights(D)
    R.set_trigger_dirs(D)
    dg = bpy.context.evaluated_depsgraph_get()
    stick = max((o.evaluated_get(dg) for o in D.collections["sticks"].all_objects if o.type == "MESH"),
                key=lambda e: (e.matrix_world @ Vector(e.bound_box[6])).x)
    box = [stick.matrix_world @ Vector(c) for c in stick.bound_box]
    stick_top = Vector((sum(p.x for p in box) / 8, sum(p.y for p in box) / 8, max(p.z for p in box)))
    own_material(D, sc)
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
    bpy.context.window.scene = ps        # the big scene is then evaluated once a frame, by the render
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
        J = hand_joints(grip_surface(D), arm, size, stick_top)
        place_hands(parts, J, pull, size, t)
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
