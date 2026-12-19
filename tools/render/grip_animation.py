r"""Short turntable-free animation of GripX (DualSense style) being reshaped with the case rig handles.

Shows that Grip is customizable: the case gets wider, the handle ends go round a circle while they get longer,
the handles get wider and their fronts tilt, then everything eases back to the original, so the clip loops. Standard body, no fill.

  python tools/render/grip_animation.py [-setup] [-fps 12] [-quality low|high] [-frames 1-60]
      -setup    builds the scene "animation" in blender/Grip.blend and saves the file (UI kept).
                Without -setup the scene is built in memory for the render and Grip.blend is not saved.
      -fps      frames per second of the output (default 12). The motion is timed in seconds, so
                any fps gives the same 5 s clip.
      -quality  low (default): 800x600, few samples, file subdivision. high: 1600x1200, render-script
                quality (subdivision high).
      -frames   only these output frames, e.g. 1-12 (to test).
      Writes build/render/animation/<date-time>/frame_0001.png ... (transparent PNGs).

The scene "animation" links the same "render stage" and "render parts" collections as the scene
"render" (built by grip_render.py -setup), plus the GripX DualSense rig armature, and has its own
camera "animation cam" (the 3/4 view, pulled back so the widest shape fits).

The handle moves are an action "grip animation" on the armature "case rig X dualsense". It is only
assigned while rendering; the saved file keeps it unassigned (fake user), so the rig scene's handles
stay where you put them. To play it in Blender: pick the armature, Action Editor, choose "grip animation"
(unassign it again before using the rig by hand), tick "use rig" and set the variant to GripX dualsense.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))

try:
    import bpy
except ImportError:     # run with plain Python: start Blender headless with this script, like grip_render.py
    if "-help" in sys.argv[1:]:
        sys.exit(print(__doc__))
    sys.path.insert(0, HERE)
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
import grip_render as R     # the render scene, its settings and the variant switches
from mathutils import Vector

SCENE = "animation"
CAMERA = "animation cam"
RIG = "case rig X dualsense"
ACTION = "grip animation"
VARIANT = "GripX-dualsense_style-cap_plate"
SECONDS = 5.0
CAMERA_PULL_BACK = 1.15     # the 3/4 camera, this much further away, so the widest shape fits

# Keys per handle: (time in s, value). Bone local axes: case width X = world -X (negative = wider);
# handle tip X = out, Y = along the handle (longer), Z = down; handle width Z = out; handle front
# rotation X = tilt.
REST = 0.0
KEYS = {
    ("case width", "location", 0): [(0.3, 0), (1.2, -8), (3.9, -8), (4.6, 0)],
    ("handle width", "location", 2): [(1.6, 0), (2.5, 7), (3.9, 7), (4.6, 0)],
    ("handle front", "rotation_euler", 0): [(1.8, 0), (2.7, 0.25), (3.9, 0.25), (4.6, 0)],
}


def tip_circle():
    """handle tip: longer, and its end goes once round a circle (out, down, in, up), easing in and out."""
    import math
    t0, t1, radius, longer = 0.8, 4.5, 7.0, 8.0
    keys = {0: [], 1: [], 2: []}
    n = 16
    for k in range(n + 1):
        t = t0 + (t1 - t0) * k / n
        env = math.sin(math.pi * k / n) ** 0.5             # 0 at both ends, full in the middle
        a = 2 * math.pi * k / n
        keys[0].append((t, round(env * radius * math.sin(a), 3)))         # out / in
        keys[2].append((t, round(env * radius * (1 - math.cos(a)) / 2 + env * 3.0, 3)))   # down
        keys[1].append((t, round(env * longer, 3)))                       # longer
    return {("handle tip", "location", i): v for i, v in keys.items()}


KEYS.update(tip_circle())
BASE_FPS = 24               # keys are stored at this rate; other fps render every n-th frame


def build_action(D, arm):
    old = D.actions.get(ACTION)
    if old:
        D.actions.remove(old)
    keep = arm.animation_data.action if arm.animation_data else None
    arm.animation_data_create()
    arm.animation_data.action = None
    for (bone, prop, i), keys in KEYS.items():
        pb = arm.pose.bones[bone]
        was = getattr(pb, prop)[i]                # the pose you left in the file stays
        for t, v in [(0.0, keys[0][1])] + keys + [(SECONDS, keys[-1][1])]:
            getattr(pb, prop)[i] = v
            pb.keyframe_insert(prop, index=i, frame=1 + round(t * BASE_FPS), group=bone)
        getattr(pb, prop)[i] = was
    act = arm.animation_data.action
    act.name = ACTION
    act.use_fake_user = True
    arm.animation_data.action = keep              # saved unassigned: the rig scene stays hand-posed
    return act


def fcurves_of(act):
    """Every F-curve of an action (Blender 5 keeps them in layers, strips and channel bags)."""
    out = []
    for layer in getattr(act, "layers", []):
        for strip in layer.strips:
            for bag in strip.channelbags:
                out += list(bag.fcurves)
    return out or list(getattr(act, "fcurves", []))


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
    sc.collection.children.link(D.collections[R.PARTS])
    sc.view_layers[0].material_override = src.view_layers[0].material_override
    rigc = D.collections.get("animation rig") or D.collections.new("animation rig")
    if RIG not in rigc.objects:
        rigc.objects.link(D.objects[RIG])
    sc.collection.children.link(rigc)
    old = D.objects.get(CAMERA)
    if old:
        D.objects.remove(old)
    ref = D.objects["render cam three_quarter"]
    cam = D.objects.new(CAMERA, ref.data.copy())
    cam.data.name = CAMERA
    cam.rotation_mode = ref.rotation_mode
    cam.rotation_euler = ref.rotation_euler.copy()
    look = ref.rotation_euler.to_quaternion() @ Vector((0, 0, -1))
    cam.location = ref.location + look * (1 - CAMERA_PULL_BACK) * ref.location.length
    rigc.objects.link(cam)
    sc.camera = cam
    sc.render.fps = BASE_FPS
    sc.frame_start, sc.frame_end = 1, 1 + round(SECONDS * BASE_FPS) - 1
    build_action(D, D.objects[RIG])
    return sc


def options():
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    opt = {"setup": "-setup" in raw, "fps": 12, "quality": "low", "frames": None}
    for i, a in enumerate(raw):
        if a in ("-fps", "-quality", "-frames"):
            opt[a[1:]] = raw[i + 1]
    opt["fps"] = int(opt["fps"])
    return opt


def main():
    opt = options()
    bpy.ops.wm.open_mainfile(filepath=R.BLEND, load_ui=opt["setup"])
    D = bpy.data
    if opt["setup"]:
        build_scene(D)
        bpy.ops.wm.save_mainfile(filepath=R.BLEND)
        print("SETUP DONE: scene", SCENE, "saved in", R.BLEND, flush=True)
        return
    sc = D.scenes.get(SCENE) or build_scene(D)
    R.set_bake_dirs(D)
    controller = "GripX"
    v = next(v for v in R.VARIANTS[controller] if v["name"] == VARIANT)
    gp = D.node_groups["global"].nodes["global parameters"]
    keep = {k: gp.inputs[k].default_value for k in ("subdivision level", "voxel resolution")}
    R.apply_variant(controller, v)
    if opt["quality"] == "low":                       # the file's own (lighter) subdivision
        for k, val in keep.items():
            gp.inputs[k].default_value = val
    gp.inputs[R.CASE_BAKE].default_value = False     # the case is live: the rig changes it
    gp.inputs["use rig"].default_value = True
    arm = D.objects[RIG]
    arm.animation_data_create()
    arm.animation_data.action = D.actions[ACTION]
    if arm.animation_data.action_slot is None and D.actions[ACTION].slots:
        arm.animation_data.action_slot = D.actions[ACTION].slots[0]
    R.led_lights(D)
    R.set_trigger_dirs(D)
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
    if opt["frames"]:
        a, b = (int(x) for x in opt["frames"].split("-"))
        picked = range(a, b + 1)
    else:
        picked = range(1, len(frames) + 1)
    out = os.path.join(R.REPO, "build", "render", "animation", time.strftime("%Y%m%d-%H%M"))
    os.makedirs(out, exist_ok=True)
    bpy.context.window.scene = sc
    start = time.time()
    print(f"PLAN: {len(picked)} frames at {opt['fps']} fps, quality {opt['quality']} -> {out}", flush=True)
    for n in picked:
        sc.frame_set(frames[n - 1])
        sc.render.filepath = os.path.join(out, f"frame_{n:04d}.png")
        bpy.ops.render.render(write_still=True, scene=sc.name)
        print("RENDERED", n, f"{time.time() - start:.0f} s", flush=True)
    print("DONE", len(picked), "frames in", f"{time.time() - start:.0f} s", "->", out, flush=True)
    make_mp4(out, opt["fps"])


def make_mp4(out, fps):
    """animation.mp4 next to the frames, on a dark background, when ffmpeg is on PATH."""
    import shutil, subprocess
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        print("no ffmpeg on PATH: frames only", flush=True)
        return
    subprocess.call([ffmpeg, "-loglevel", "error", "-y", "-framerate", str(fps), "-i", os.path.join(out, "frame_%04d.png"),
                     "-filter_complex", f"color=c=0x282a2e:s=16x16:r={fps}[bg];[bg][0:v]scale2ref[bg][v];[bg][v]overlay=shortest=1,setsar=1,format=yuv420p",
                     "-r", str(fps), "-c:v", "libx264", "-crf", "23", "-preset", "slow", os.path.join(out, "animation.mp4")])
    print("MP4", os.path.join(out, "animation.mp4"), flush=True)
    # animation.webp: the same clip as an endlessly looping animated WebP (transparent, plays in the README).
    # Every clip ends on its first pose and the last rendered frame is one step before the end, so it loops
    # without a jump.
    subprocess.call([ffmpeg, "-loglevel", "error", "-y", "-framerate", str(fps), "-i", os.path.join(out, "frame_%04d.png"),
                     "-c:v", "libwebp_anim", "-loop", "0", "-quality", "80", "-lossless", "0",
                     os.path.join(out, "animation.webp")])
    print("WEBP", os.path.join(out, "animation.webp"), flush=True)


if __name__ == "__main__":
    main()
