r"""Assembly animation: how the four triggers (L2, R2, L4, R4) go into the GripV case bottom.

  python tools/render/grip_trigger_placement_animation.py [-fps 12] [-quality low|high] [-frames 1-60]
      Same options as grip_animation.py, but there is no -setup: everything is built in memory from
      blender/Grip.blend, which is never saved. Writes build/render/animation/trigger-placement-<date-time>/
      frame_####.png, animation.mp4 and animation.webp (when ffmpeg is on PATH).

Three shots:
  inside    the open case bottom from above: R2, then R4, then L2 and L4 slide in along their arcs
  section   the case cut open beside R4: its stopper ridge ends the slide, the board goes on top, a press clicks
  outside   the finished case bottom from below, each trigger pressed in turn

Every trigger moves only round the axis of its own arc (the generator's "trigger radius"), so the path is the one
the case opening is cut for. With the parts as they are in Grip.blend that path is clear from the inside, blocked
by the stopper ridge from the outside, and crosses the board, so the triggers have to go in before the board.
"""
import itertools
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
import numpy as np
import grip_render as R
import grip_animation as A        # options, mp4
from mathutils import Matrix, Vector

SCENE = "trigger placement animation"
OUT_PREFIX = "trigger-placement-"
VARIANT = "GripV-standard-cap_knob"
CASE, SECTION = "case_bottom", "case_bottom section"
BOARD_LEAVES = ["PCB", "front buttons", "stick smds", "R1L1 smds", "R2R4 smds", "scrollwheel smd", "jst2p", "smds"]
LOW_RESOLUTION = (640, 480)
LOW_SAMPLES, LOW_MIN_SAMPLES = 8, 4      # enough with the denoiser, and about 8 s a frame on 4 CPU cores
LENS_MM, SENSOR_MM = 70, 36

# The arc of each right trigger, mm: a point on its axis, the direction of the axis and the radius of the arc.
# Measured on the trigger's own faces (side faces give the direction, the curved ones the axis); L mirrors R.
ARCS = {
    "R2": (Vector((28.894, -16.682, 42.103)), math.radians(60.0), 30.0),
    "R4": (Vector((1.466, -1.911, 62.101)), math.radians(37.5), 80.0),
}
AWAY = {"2": -62.0, "4": -30.0}         # degrees back along the arc where a trigger starts: clear of the case
PRESS = {"2": -1.2, "4": -0.7}          # degrees of a press: 0.6 and 1 mm, just past the switch contact
BOARD_LIFT = 45.0                       # mm above its slot where the board starts
GUIDE_RADIUS = 0.35                     # mm, the thin line along the path
GUIDE_COLOUR = (1.0, 0.62, 0.25)
GUIDE_STRENGTH = 1.6
SECTION_AT = 11.6                       # mm along R4's axis: just inside the near side of its stopper ridge

# Shots: name, start and end in s. Times below are seconds of the whole clip.
SHOTS = [("inside", 0.0, 6.8), ("section", 6.8, 12.0), ("outside", 12.0, 15.0)]
SECONDS = SHOTS[-1][2]
SLIDE = {       # trigger: [(start, end) of each slide in]
    "R2": (0.6, 2.2), "R4": (2.4, 4.0), "L2": (4.5, 5.6), "L4": (4.9, 6.0),
}
SECTION_SLIDE = (7.0, 8.4)              # R4 again, in the section
BOARD_DOWN = (9.0, 10.1)
SECTION_PRESSES = [10.5, 11.2]
OUTSIDE_PRESSES = {"L2": [12.6], "R2": [13.0], "L4": [13.4], "R4": [13.8]}
PRESS_SECONDS = 0.5
# Camera keys per shot: time, direction from the target to the camera, target (mm), picture width (mm)
CAMERA = {
    "inside": [(0.0, (-0.75, -0.65, 0.95), (44, -38, 38), 128), (4.0, (-0.55, -0.75, 1.0), (44, -38, 34), 112),
               (5.0, (0.0, -0.75, 1.0), (0, -44, 28), 205), (6.8, (0.0, -0.65, 1.0), (0, -44, 26), 196)],
    "section": [(6.8, (0.80, 0.60, 0.16), (43, -45, 28), 92), (8.6, (0.80, 0.60, 0.14), (42, -44, 24), 66),
                (10.2, (0.80, 0.60, 0.10), (42, -43, 27), 62), (12.0, (0.80, 0.60, 0.10), (41, -42, 29), 54)],
    "outside": [(12.0, (0.55, 1.0, -0.95), (0, -45, 12), 196), (15.0, (0.3, 1.0, -1.05), (0, -45, 12), 190)],
}
CAPTIONS = [    # start, end, text
    (0.3, 2.2, "R2 slides in from the inside, along its curve"),
    (2.4, 4.0, "Then R4, the same way"),
    (4.4, 6.8, "L2 and L4 mirror them"),
    (7.0, 9.0, "The ridge stops R4 from falling out"),
    (9.0, 10.4, "The board goes in after the triggers"),
    (10.4, 12.0, "Pressing slides R4 back to its switch"),
    (12.0, 15.0, "All four in place"),
]
CAPTION_FONT = os.path.join(R.REPO, "blender", "fonts", "Rubik-Bold.ttf")


def ease(t, start, end):
    x = min(1.0, max(0.0, (t - start) / (end - start)))
    return x * x * (3 - 2 * x)


def blend_keys(keys, t):
    """Eased value between (time, values...) keys; tuples and numbers alike."""
    for a, b in zip(keys, keys[1:]):
        if t <= b[0]:
            break
    f = ease(t, a[0], b[0])
    return [Vector(p).lerp(Vector(q), f) if isinstance(p, tuple) else p + (q - p) * f for p, q in zip(a[1:], b[1:])]


def arc_of(trigger):
    """Axis point, axis direction and radius; L is R mirrored in x, which also turns the other way."""
    point, angle, radius = ARCS["R" + trigger[1]]
    axis = Vector((math.cos(angle), math.sin(angle), 0))
    if trigger[0] == "L":
        return Vector((-point.x, point.y, point.z)), Vector((axis.x, -axis.y, 0)), radius
    return point, axis, radius


def along_arc(trigger, degrees):
    point, axis, _ = arc_of(trigger)
    return Matrix.Translation(point) @ Matrix.Rotation(math.radians(degrees), 4, axis) @ Matrix.Translation(-point)


def press(t, starts, degrees):
    return sum(degrees * math.sin(math.pi * (t - s) / PRESS_SECONDS) for s in starts if s < t < s + PRESS_SECONDS)


def trigger_angle(trigger, shot, t):
    away = AWAY[trigger[1]]
    if shot == "inside":
        return away * (1 - ease(t, *SLIDE[trigger]))
    if shot == "section":
        return away * (1 - ease(t, *SECTION_SLIDE)) + press(t, SECTION_PRESSES, PRESS[trigger[1]])
    return press(t, OUTSIDE_PRESSES[trigger], PRESS[trigger[1]])


# ---------------------------------------------------------------- frozen copies of the parts

def colour_index(material):
    name = material.name.lower() if material else ""
    return 6.0 if name.startswith("led") else 4.0 if "pcb" in name else 5.0


def frozen(D, coll, name, sources, colour, layer_dir):
    """The evaluated source objects as one plain mesh object in world space, tagged for the render material."""
    dg = bpy.context.evaluated_depsgraph_get()
    points, faces, colours = [], [], []
    for o in sources:
        me = D.meshes.new_from_object(o.evaluated_get(dg), depsgraph=dg)
        me.transform(o.evaluated_get(dg).matrix_world)
        base = len(points)
        points += [v.co[:] for v in me.vertices]
        faces += [[base + i for i in p.vertices] for p in me.polygons]
        colours += [colour if colour is not None else colour_index(me.materials[p.material_index] if me.materials else None)
                    for p in me.polygons]
        D.meshes.remove(me)
    me = D.meshes.new(name)
    me.from_pydata(points, [], faces)
    tag(me, colours, layer_dir)
    o = D.objects.new(SCENE + " " + name, me)
    coll.objects.link(o)
    return o


def tag(me, colours, layer_dir):
    me.attributes.new("grip_color", "FLOAT", "FACE").data.foreach_set("value", colours)
    me.attributes.new("grip_layer_dir", "FLOAT_VECTOR", "POINT").data.foreach_set("vector", list(layer_dir) * len(me.vertices))
    me.shade_smooth()
    me.set_sharp_from_angle(angle=math.radians(R.SMOOTH_ANGLE))


def moving_material(D):
    """The render material with its print lines and dirt fixed to the part, so they move along with it.
    The Raycasts that find the walls of a top skin keep starting at the world position."""
    mat = D.materials[R.MATERIAL].copy()
    mat.name = SCENE
    nt = mat.node_tree
    coord = nt.nodes.new("ShaderNodeTexCoord")
    for link in list(nt.links):
        if link.from_node.type != "NEW_GEOMETRY" or link.from_socket.name != "Position":
            continue
        starts_ray = any(l.to_node.bl_idname == "ShaderNodeRaycast" for s in link.to_node.outputs for l in s.links)
        if not starts_ray:
            nt.links.new(coord.outputs["Object"], link.to_socket)
    return mat


def guide_material(D):
    mat = D.materials.new(SCENE + " guide")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    glow, out = nt.nodes.new("ShaderNodeEmission"), nt.nodes.new("ShaderNodeOutputMaterial")
    glow.inputs["Color"].default_value = (*GUIDE_COLOUR, 1)
    glow.inputs["Strength"].default_value = GUIDE_STRENGTH
    nt.links.new(glow.outputs[0], out.inputs["Surface"])
    return mat


def guide(D, coll, trigger, part):
    """A thin line from where the trigger starts to where it rests, along the middle of its bar."""
    point, axis, _ = arc_of(trigger)
    middle = sum((Vector(c) for c in part.bound_box), Vector()) / 8
    curve = D.curves.new(f"{SCENE} guide {trigger}", "CURVE")
    curve.dimensions, curve.bevel_depth = "3D", GUIDE_RADIUS
    steps = 48
    line = curve.splines.new("POLY")
    line.points.add(steps)
    for k, p in enumerate(line.points):
        p.co = (*(along_arc(trigger, AWAY[trigger[1]] * (1 - k / steps)) @ middle), 1)
    o = D.objects.new(curve.name, curve)
    o.visible_shadow = False
    coll.objects.link(o)
    return o


def cut_open(D, coll, whole, name):
    """A copy of a part with everything on the near side of the section plane cut away."""
    point, axis, _ = arc_of("R4")
    size = 400.0
    bpy.ops.mesh.primitive_cube_add(size=size)
    box = bpy.context.object
    turn = axis.to_track_quat("Z", "Y").to_matrix().to_4x4()
    box.matrix_world = Matrix.Translation(point + axis * (SECTION_AT + size / 2)) @ turn
    o = D.objects.new(f"{SCENE} {name}", whole.data.copy())
    coll.objects.link(o)
    m = o.modifiers.new("section", "BOOLEAN")
    m.object, m.operation, m.solver = box, "DIFFERENCE", "EXACT"
    m.use_hole_tolerant = True
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    me = D.meshes.new_from_object(o.evaluated_get(dg), depsgraph=dg)
    o.modifiers.clear()
    o.data = me
    D.objects.remove(box)
    layer = me.attributes["grip_layer_dir"]
    layer.data.foreach_set("vector", list(R.Z) * len(me.vertices))      # the new cut points too
    return o


# ---------------------------------------------------------------- scene

def build_scene(D):
    src = D.scenes[R.SCENE]
    bpy.context.window.scene = src
    source = D.collections.new(SCENE + " source")           # the parts themselves, so they are evaluated
    src.collection.children.link(source)
    leaves = {leaf: [o for o in D.collections[leaf].all_objects if o.type == "MESH"] for leaf in BOARD_LEAVES}
    for o in [D.objects[n] for n in R.TRIGGERS + [CASE]] + list(itertools.chain(*leaves.values())):
        if o.name not in source.objects:
            source.objects.link(o)
        o.hide_viewport = False
    bpy.context.view_layer.update()
    for o in source.objects:
        o.hide_set(False)
    bpy.context.view_layer.update()

    sc = D.scenes.new(SCENE)
    for k in ("system", "scale_length", "length_unit"):
        setattr(sc.unit_settings, k, getattr(src.unit_settings, k))
    R.render_settings(sc)
    sc.world = src.world
    sc.collection.children.link(D.collections[R.STAGE])
    parts = D.collections.new(SCENE + " parts")
    sc.collection.children.link(parts)
    obs = {t: frozen(D, parts, t, [D.objects[t]], 1.0, arc_of(t)[1]) for t in R.TRIGGERS}
    obs[CASE] = frozen(D, parts, CASE, [D.objects[CASE]], 0.0, R.Z)
    obs["board"] = frozen(D, parts, "board", leaves["PCB"], 4.0, R.Z)
    obs["chips"] = frozen(D, parts, "chips", list(itertools.chain(*[leaves[n] for n in BOARD_LEAVES[1:]])), None, R.Z)
    src.collection.children.unlink(source)

    bpy.context.window.scene = sc
    obs[SECTION] = cut_open(D, parts, obs[CASE], SECTION)
    obs["board section"] = cut_open(D, parts, obs["board"], "board section")
    material = moving_material(D)
    for o in obs.values():
        o.data.materials.clear()
        o.data.materials.append(material)
    glow = guide_material(D)
    for t in R.TRIGGERS:
        obs["guide " + t] = guide(D, parts, t, obs[t])
        obs["guide " + t].data.materials.append(glow)

    cd = D.cameras.new(SCENE)
    cd.lens, cd.sensor_width, cd.clip_start, cd.clip_end = LENS_MM, SENSOR_MM, 1, 20000
    obs["camera"] = D.objects.new(SCENE + " camera", cd)
    parts.objects.link(obs["camera"])
    sc.camera = obs["camera"]
    return sc, obs


def visible_in(shot, t):
    if shot == "inside":
        guides = ["guide " + n for n in R.TRIGGERS if SLIDE[n][0] - 0.5 <= t < SLIDE[n][1]]
        return R.TRIGGERS + [CASE] + guides
    if shot == "section":
        guides = ["guide R4"] if t < SECTION_SLIDE[1] else []
        board = ["board section", "chips"] if t >= BOARD_DOWN[0] - 0.2 else []
        return ["R4", SECTION] + guides + board
    return R.TRIGGERS + [CASE, "board", "chips"]


def pose(D, obs, t):
    shot = next(name for name, start, end in SHOTS if start <= t < end)
    shown = visible_in(shot, t)
    for name, o in obs.items():
        o.hide_render = name != "camera" and name not in shown
    for trigger in R.TRIGGERS:
        angle = trigger_angle(trigger, shot, t)
        obs[trigger].matrix_world = along_arc(trigger, angle)
        travelled = 1 - angle / AWAY[trigger[1]]
        obs["guide " + trigger].data.bevel_factor_start = min(1.0, max(0.0, travelled))    # only the way still to go
    lift = BOARD_LIFT * (1 - ease(t, *BOARD_DOWN)) if shot == "section" else 0.0
    for name in ("board", "board section", "chips"):
        obs[name].location.z = lift
    D.objects["render under"].hide_render = shot != "outside"
    direction, target, width = blend_keys(CAMERA[shot], t)
    d = direction.normalized()
    cam = obs["camera"]
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    cam.location = target + d * (width * LENS_MM / SENSOR_MM)


def add_captions(out, fps, count):
    """Writes the captions into the frames, before the clip is put together."""
    import shutil, subprocess
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return
    height = "h/20"
    draw = ",".join(
        f"drawtext=fontfile='{CAPTION_FONT.replace(os.sep, '/').replace(':', chr(92) + ':')}':text='{text}':fontsize={height}"
        f":fontcolor=white:borderw=2:bordercolor=0x282a2e:x=(w-tw)/2:y=h*0.93-ascent:enable='gte(t,{a})*lt(t,{b})'"
        for a, b, text in CAPTIONS)
    plain = os.path.join(out, "plain")
    os.makedirs(plain, exist_ok=True)
    for n in range(1, count + 1):
        os.replace(os.path.join(out, f"frame_{n:04d}.png"), os.path.join(plain, f"frame_{n:04d}.png"))
    subprocess.check_call([ffmpeg, "-loglevel", "error", "-y", "-framerate", str(fps), "-i", os.path.join(plain, "frame_%04d.png"),
                           "-vf", "format=rgba," + draw, os.path.join(out, "frame_%04d.png")])


def finish(out, fps):
    """Turns a folder with every frame into the captioned clip, also when the frames were rendered in parts."""
    add_captions(out, fps, round(SECONDS * fps))
    A.make_mp4(out, fps)


def main():
    opt = A.options()
    bpy.ops.wm.open_mainfile(filepath=R.BLEND, load_ui=False)
    D = bpy.data
    v = next(v for v in R.VARIANTS["GripV"] if v["name"] == VARIANT)
    gp = D.node_groups["global"].nodes["global parameters"]
    keep = {k: gp.inputs[k].default_value for k in ("subdivision level", "voxel resolution")}
    R.apply_variant("GripV", v)
    if opt["quality"] == "low":                       # the file's own (lighter) subdivision
        for k, val in keep.items():
            gp.inputs[k].default_value = val
    gp.inputs[R.CASE_BAKE].default_value = False
    sc, obs = build_scene(D)
    if not R.enable_gpu():
        sc.cycles.device = "CPU"
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    if opt["quality"] == "low":
        sc.render.resolution_x, sc.render.resolution_y = LOW_RESOLUTION
        sc.cycles.samples = LOW_SAMPLES
        sc.cycles.adaptive_min_samples = LOW_MIN_SAMPLES
    total = round(SECONDS * opt["fps"])
    picked = range(1, total + 1)
    if opt["frames"]:
        a, b = (int(x) for x in opt["frames"].split("-"))
        picked = range(a, b + 1)
    out = os.path.join(R.REPO, "build", "render", "animation", OUT_PREFIX + time.strftime("%Y%m%d-%H%M"))
    os.makedirs(out, exist_ok=True)
    start = time.time()
    print(f"PLAN: {len(picked)} frames at {opt['fps']} fps, quality {opt['quality']} -> {out}", flush=True)
    for n in picked:
        pose(D, obs, (n - 1) / opt["fps"])
        sc.render.filepath = os.path.join(out, f"frame_{n:04d}.png")
        bpy.ops.render.render(write_still=True, scene=sc.name)
        print("RENDERED", n, f"{time.time() - start:.0f} s", flush=True)
    print("DONE", len(picked), "frames in", f"{time.time() - start:.0f} s", "->", out, flush=True)
    if len(picked) == total:                          # a test of some frames gives only those frames
        finish(out, opt["fps"])


if __name__ == "__main__":
    main()
