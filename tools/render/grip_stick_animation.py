r"""Short (8 s) close-up animation of the GripV left stick changing: top shape, texture, curvature, texture height,
range, height, top radius and hole size, a few at a time, then back to the original so the clip loops.

  python tools/render/grip_stick_animation.py [-setup] [-fps 12] [-quality low|high] [-frames 1-60]
      Same options as grip_animation.py. Writes build/render/animation/stick-<date-time>/frame_####.png and
      animation.mp4 (when ffmpeg is on PATH).

The scene "stick animation" shows only the light parts: "GripV grip with stick holes" (the GripV basemesh
with the stick cutouts, a Manifold boolean, from the GripV rig scene), the caps, buttons, sticks and scroll
wheel (no booleans), with the lights and material of the scene "render". Its camera "stick animation cam"
frames the left stick.

What moves:
  height, top radius, hole radius   the StickL handles (bones of "parts rig")
  range, texture heights, menus     the values and menus in "GripV stick L parameters"
Both actions ("stick animation rig", "stick animation values") are saved unassigned and only assigned while
rendering, so the rig scene and the parameter values stay as you set them. 'use rig' is ticked only while
rendering.
"""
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
import grip_animation as A        # options, mp4
from mathutils import Vector

SCENE = "stick animation"
OUT_PREFIX = "stick-"
PARTS = "stick animation parts"
CAMERA = "stick animation cam"
RIG = "parts rig"                              # the handles of the sticks, triggers and bumpers, for every variant
VALUES = "GripV stick L parameters"            # the group, and in it the node with the values
RIG_ACTION = "stick animation rig"
VALUES_ACTION = "stick animation values"
VARIANT = "GripV-standard-cap_knob"
SECONDS = 8.0
STRETCH = SECONDS / 5.0          # the keys below are written for 5 s; they are stretched to SECONDS
BASE_FPS = A.BASE_FPS
GRIP = "GripV grip with stick holes"
GRIP_COLL = "stick animation grip"
LEAVES = [  # collection, colour (see grip_render.COLOURS)
    (GRIP_COLL, 0), ("home cap", 1), ("abxy caps", 1), ("select caps", 1), ("dpad caps", 1),
    ("home", 1), ("abxy", 1), ("select", 1), ("dpad", 1), ("sticks", 2), ("scrollwheel", 2),
]
CAMERA_DIR = Vector((-0.55, -1.0, 0.85))       # from the stick towards the camera: front left, above
FRAME_MM = 52.0                                 # width of the picture at the stick

# Menus by the name of their node (None: as the file has it). Times in s. Numbers ease, menus switch at their key.
MENU_KEYS = {
    "top shape": [(0.0, None), (0.6, "square"), (3.3, "circle"), (4.3, None)],
    "texture type": [(0.0, None), (1.0, "grid"), (3.3, "icosahedron"), (4.3, None)],
    "top curvature": [(0.0, None), (2.3, "concave"), (3.0, "flat"), (3.7, "convex"), (4.3, None)],
}
NUMBER_KEYS = {        # added to the value in the file
    "range degrees": [(1.2, 0), (1.8, -8), (2.6, -8), (3.2, 2), (3.9, 2), (4.6, 0)],
    "square texture height": [(1.6, 0), (2.2, 0.5), (3.1, 0.5), (3.6, 0)],
    "texture height": [(3.3, 0), (3.8, 0.4), (4.2, 0.4), (4.7, 0)],
}
BONE_KEYS = {          # handles: StickL top Y = up (mm), radius circles scale X and Z
    ("StickL top", "location", 1): [(1.9, 0), (2.5, 4), (3.6, 4), (4.4, 0)],
    ("StickL top radius", "scale", 0): [(0.4, 1), (1.0, 1.25), (2.5, 1.25), (3.1, 0.9), (4.0, 0.9), (4.6, 1)],
    ("StickL top radius", "scale", 2): [(0.4, 1), (1.0, 1.25), (2.5, 1.25), (3.1, 0.9), (4.0, 0.9), (4.6, 1)],
    ("StickL hole radius", "scale", 0): [(1.2, 1), (1.8, 0.88), (2.6, 0.88), (3.2, 1.06), (3.9, 1.06), (4.6, 1)],
    ("StickL hole radius", "scale", 2): [(1.2, 1), (1.8, 0.88), (2.6, 0.88), (3.2, 1.06), (3.9, 1.06), (4.6, 1)],
}


def frame_of(t):
    return 1 + round(t * STRETCH * BASE_FPS)


def padded(keys):
    return [(0.0, keys[0][1])] + keys + [(SECONDS / STRETCH, keys[-1][1])]


def menu_value(tree, item):
    """The number a menu node gives for what it is set to. Blender can't animate the menu itself."""
    inputs = tree.nodes[item].inputs
    return inputs[inputs["Menu"].default_value]


def build_actions(D):
    for name in (RIG_ACTION, VALUES_ACTION):
        if name in D.actions:
            D.actions.remove(D.actions[name])
    arm = D.objects[RIG]
    keep = arm.animation_data.action if arm.animation_data else None
    arm.animation_data_create()
    arm.animation_data.action = None
    for (bone, prop, i), keys in BONE_KEYS.items():
        pb = arm.pose.bones[bone]
        was = getattr(pb, prop)[i]                # the pose you left in the file stays
        for t, v in padded(keys):
            getattr(pb, prop)[i] = v
            pb.keyframe_insert(prop, index=i, frame=frame_of(t), group=bone)
        getattr(pb, prop)[i] = was
    ra = arm.animation_data.action
    ra.name, ra.use_fake_user = RIG_ACTION, True
    arm.animation_data.action = keep

    if not (NUMBER_KEYS or MENU_KEYS):
        return ra, None
    tree = D.node_groups[VALUES]
    tkeep = tree.animation_data.action if tree.animation_data else None
    tree.animation_data_create()
    tree.animation_data.action = None
    for item, keys in NUMBER_KEYS.items():
        sock = tree.nodes[VALUES].inputs[item]
        was = sock.default_value
        for t, v in padded(keys):
            sock.default_value = was + v
            sock.keyframe_insert("default_value", frame=frame_of(t))
        sock.default_value = was
    for item, keys in MENU_KEYS.items():
        sock = menu_value(tree, item)
        was = sock.default_value
        numbers = {i.name: i.default_value for i in tree.nodes[item].inputs if i.type == "INT"}
        for t, v in padded(keys):
            sock.default_value = numbers[v] if v else was
            sock.keyframe_insert("default_value", frame=frame_of(t))
        sock.default_value = was
    va = tree.animation_data.action
    va.name, va.use_fake_user = VALUES_ACTION, True
    menus = {menu_value(tree, item).path_from_id("default_value") for item in MENU_KEYS}
    for fc in A.fcurves_of(va):                 # menus jump
        if fc.data_path in menus:
            for k in fc.keyframe_points:
                k.interpolation = "CONSTANT"
    tree.animation_data.action = tkeep
    return ra, va


def stick_bounds(D):
    dg = bpy.context.evaluated_depsgraph_get()
    o = D.objects["StickL"].evaluated_get(dg)
    pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    return lo, hi


def camera_target(D):
    lo, hi = stick_bounds(D)
    return (lo + hi) / 2 + Vector((0, 0, 2.0))


def build_scene(D):
    if SCENE in D.scenes:
        D.scenes.remove(D.scenes[SCENE])
    src = D.scenes[R.SCENE]
    sc = D.scenes.new(SCENE)
    for k in ("system", "scale_length", "length_unit"):
        setattr(sc.unit_settings, k, getattr(src.unit_settings, k))
    R.render_settings(sc)
    sc.world = src.world
    sc.collection.children.link(D.collections[R.STAGE])
    sc.view_layers[0].material_override = src.view_layers[0].material_override
    g = D.collections.get(GRIP_COLL) or D.collections.new(GRIP_COLL)
    if GRIP not in g.objects:
        g.objects.link(D.objects[GRIP])
    parts = D.collections.get(PARTS)
    if parts:
        for o in list(parts.objects):
            D.objects.remove(o)
    else:
        parts = D.collections.new(PARTS)
    sc.collection.children.link(parts)
    tags, smooth = D.node_groups[R.TAGS], D.node_groups[R.SMOOTH]
    for leaf, colour in LEAVES:
        e = R.add_instance(parts, leaf, colour, R.Z if leaf != "scrollwheel" else R.X, (0, 0, 0), tags, smooth)
        e.name = f"stick animation {leaf}"
    rigc = D.collections.get("stick animation rig") or D.collections.new("stick animation rig")
    for o in list(rigc.objects):
        if o.type == "ARMATURE" and o.name != RIG:
            rigc.objects.unlink(o)
    if RIG not in rigc.objects:
        rigc.objects.link(D.objects[RIG])
    sc.collection.children.link(rigc)
    if CAMERA in D.objects:
        D.objects.remove(D.objects[CAMERA])
    cd = D.cameras.new(CAMERA)
    cd.lens, cd.sensor_width, cd.clip_start, cd.clip_end = 70, 36, 1, 20000
    cam = D.objects.new(CAMERA, cd)
    rigc.objects.link(cam)
    sc.camera = cam
    bpy.context.window.scene = sc
    target = camera_target(D)
    d = CAMERA_DIR.normalized()
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    cam.location = target + d * (FRAME_MM * cd.lens / cd.sensor_width)
    sc.render.fps = BASE_FPS
    sc.frame_start, sc.frame_end = 1, round(SECONDS * BASE_FPS)
    build_actions(D)
    return sc


def main():
    opt = A.options()
    bpy.ops.wm.open_mainfile(filepath=R.BLEND, load_ui=opt["setup"])
    D = bpy.data
    v = next(v for v in R.VARIANTS["GripV"] if v["name"] == VARIANT)
    gp = D.node_groups["global"].nodes["global parameters"]
    keep = {k: gp.inputs[k].default_value for k in ("subdivision level", "voxel resolution", "use rig")}
    R.apply_variant("GripV", v)
    if opt["quality"] == "low":
        for k in ("subdivision level", "voxel resolution"):
            gp.inputs[k].default_value = keep[k]
    if opt["setup"]:
        sc = build_scene(D)
        R.restore_overrides(D)
        for k, val in keep.items():
            gp.inputs[k].default_value = val
        bpy.ops.wm.save_mainfile(filepath=R.BLEND)
        print("SETUP DONE: scene", SCENE, "saved in", R.BLEND, flush=True)
        return
    sc = D.scenes.get(SCENE)
    if sc is None or RIG not in sc.objects:     # none yet, or one from before the parts rig (not saved here)
        sc = build_scene(D)
    bpy.context.window.scene = sc
    build_actions(D)                            # the keys as this script has them now (not saved)
    sc.frame_end = round(SECONDS * BASE_FPS)
    gp.inputs["use rig"].default_value = True
    arm, tree = D.objects[RIG], D.node_groups[VALUES]
    for owner, act in ((arm, D.actions.get(RIG_ACTION)), (tree, D.actions.get(VALUES_ACTION))):
        if act is None:
            continue
        owner.animation_data_create()
        owner.animation_data.action = act
        if owner.animation_data.action_slot is None and act.slots:
            owner.animation_data.action_slot = act.slots[0]
    gpu = R.enable_gpu()
    if not gpu:
        sc.cycles.device = "CPU"
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    if opt["quality"] == "low":
        sc.render.resolution_percentage = 50
        sc.cycles.samples = 24
        sc.cycles.adaptive_min_samples = 8
    step = BASE_FPS / opt["fps"]
    frames = [1 + round(i * step) for i in range(round(SECONDS * opt["fps"]))]
    picked = range(1, len(frames) + 1)
    if opt["frames"]:
        a, b = (int(x) for x in opt["frames"].split("-"))
        picked = range(a, b + 1)
    out = os.path.join(R.REPO, "build", "render", "animation", OUT_PREFIX + time.strftime("%Y%m%d-%H%M"))
    os.makedirs(out, exist_ok=True)
    start = time.time()
    print(f"PLAN: {len(picked)} frames at {opt['fps']} fps, quality {opt['quality']} -> {out}", flush=True)
    for n in picked:
        sc.frame_set(frames[n - 1])
        sc.render.filepath = os.path.join(out, f"frame_{n:04d}.png")
        bpy.ops.render.render(write_still=True, scene=sc.name)
        print("RENDERED", n, f"{time.time() - start:.0f} s", flush=True)
    print("DONE", len(picked), "frames in", f"{time.time() - start:.0f} s", "->", out, flush=True)
    A.make_mp4(out, opt["fps"])


if __name__ == "__main__":
    main()
