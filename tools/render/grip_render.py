"""Render every GripV and GripX variant with a 3D-printed plastic look.

Two steps, both run headless with Olex's Blender:

  blender -b --python tools/render/grip_render.py -- setup
      Adds (or rebuilds) a scene called "render" in blender/Grip.blend and saves the file.
      The file is opened with load_ui=True so the saved workspaces and layout stay as they are.
      The existing scenes are not changed: the render scene links the shared "case", "parts" and
      "case middle plate" collections and keeps its own camera, lights, floor, world and material.
      The only change to shared data is a small custom property, grip_color, on the part objects,
      which the render material reads to pick the case, button or accent colour.

  blender -b --python tools/render/grip_render.py -- render [GripV|GripX] [--views top,front]
      Opens Grip.blend, never saves it, switches the variant parameters the same way the release
      presets do, and writes build/renders/<controller>/<variant>/<view>.png plus one contact
      sheet of 3/4 views per controller.
"""
import os
import sys
import math
import shutil
import itertools

import bpy
from mathutils import Vector

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BLEND = os.path.join(REPO, "blender", "Grip.blend")
OUT = os.path.join(REPO, "build", "renders")

SCENE = "render"
STAGE = "render stage"
SHARED_COLLECTIONS = ["case", "parts", "case middle plate"]

# grip_color index per object: 0 case, 1 buttons, 2 dark accents, 3 floor
BUTTON_PARTS = {
    "home cap", "abxy cap down", "abxy cap left", "abxy cap right", "abxy cap up",
    "select cap down left", "select cap top left", "select cap top right", "select cap down right",
    "dpad cap left", "dpad cap down", "dpad cap up", "dpad cap right",
    "home button", "abxy button", "select button", "dpad button",
    "L1", "R1", "L2", "R2", "L4", "R4",
    "dpad stick cap", "rocker", "rocker ball", "rocker support", "ball support", "stick",
}
ACCENT_PARTS = {"StickL", "StickR", "cap", "scrollwheel (alpakka)", "scrollwheel core (alpakka)",
                "scrollwheel holder", "pin", "nut_lock"}

# Linear RGB. Case: slate blue-grey PLA. Buttons: orange PLA. Accents: charcoal. Floor: backdrop grey.
PALETTE = [(0.13, 0.15, 0.19), (0.85, 0.20, 0.02), (0.018, 0.018, 0.02), (0.55, 0.55, 0.56)]
SUBDIVISION = "medium"  # smoother than the file's "low"; export resolution is not affected
LAYER_HEIGHT = 0.2   # mm, 1 Blender unit = 1 mm in Grip.blend

# Controller faces +Z, the player holds it from -Y, shoulder buttons point to +Y.
VIEWS = {
    "top": Vector((0.0, -0.0001, 1.0)),
    "front": Vector((0.0, -1.0, 0.45)),
    "back": Vector((0.0, 1.0, 0.45)),
    "three_quarter": Vector((-0.75, -1.0, 0.95)),
    "detail": None,  # close-up of the left grip, where the layer lines show best
}

VARIANTS = {
    "GripV": [dict(body=b, dpad=d, cap=c) for b, d, c in itertools.product(
        ["standard", "hollow"], [False, True], ["plate", "knob"])],
    "GripX": [dict(style=s, dpad=d, cap=c) for s, d, c in itertools.product(
        ["xbox", "dualsense"], [False, True], ["plate", "knob"])],
}


def variant_name(controller, v):
    first = f"{v['body']}" if controller == "GripV" else f"{v['style']}_style"
    return "_".join([controller, first] + (["dpad_stick"] if v["dpad"] else []) + [f"cap_{v['cap']}"])


# ---------------------------------------------------------------- setup

def new_material_nodes(mat):
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    return nt, nt.nodes, nt.links


def build_print_material():
    """One override material for the whole view layer: colour from the object's grip_color property,
    layer lines as a bump of rounded beads every LAYER_HEIGHT along world Z."""
    mat = bpy.data.materials.get("render printed plastic") or bpy.data.materials.new("render printed plastic")
    nt, N, L = new_material_nodes(mat)
    out = N.new("ShaderNodeOutputMaterial"); out.location = (900, 0)
    bsdf = N.new("ShaderNodeBsdfPrincipled"); bsdf.location = (600, 0)
    bsdf.inputs["Roughness"].default_value = 0.42
    L.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    attr = N.new("ShaderNodeAttribute"); attr.location = (-600, 200)
    attr.attribute_type = "OBJECT"; attr.attribute_name = "grip_color"
    div = N.new("ShaderNodeMath"); div.location = (-400, 200); div.operation = "DIVIDE"
    div.inputs[1].default_value = len(PALETTE)
    L.new(attr.outputs["Fac"], div.inputs[0])
    ramp = N.new("ShaderNodeValToRGB"); ramp.location = (-200, 250)
    ramp.color_ramp.interpolation = "CONSTANT"
    els = ramp.color_ramp.elements
    while len(els) < len(PALETTE):
        els.new(0.5)
    for i, col in enumerate(PALETTE):
        els[i].position = i / len(PALETTE) - (0.0 if i == 0 else 0.01)
        els[i].color = (*col, 1.0)
    L.new(div.outputs[0], ramp.inputs["Fac"])
    L.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

    # bead profile: |sin(pi * z / layer)| -> rounded ridges with a crease between layers
    geo = N.new("ShaderNodeNewGeometry"); geo.location = (-800, -200)
    sep = N.new("ShaderNodeSeparateXYZ"); sep.location = (-600, -200)
    L.new(geo.outputs["Position"], sep.inputs[0])
    mul = N.new("ShaderNodeMath"); mul.location = (-400, -200); mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = math.pi / LAYER_HEIGHT
    L.new(sep.outputs["Z"], mul.inputs[0])
    sin = N.new("ShaderNodeMath"); sin.location = (-200, -200); sin.operation = "SINE"
    L.new(mul.outputs[0], sin.inputs[0])
    ab = N.new("ShaderNodeMath"); ab.location = (0, -200); ab.operation = "ABSOLUTE"
    L.new(sin.outputs[0], ab.inputs[0])
    sq = N.new("ShaderNodeMath"); sq.location = (150, -200); sq.operation = "SQRT"
    L.new(ab.outputs[0], sq.inputs[0])
    # no lines on the floor (grip_color 3)
    mask = N.new("ShaderNodeMath"); mask.location = (150, -50); mask.operation = "LESS_THAN"
    mask.inputs[1].default_value = 2.5
    L.new(attr.outputs["Fac"], mask.inputs[0])
    bump = N.new("ShaderNodeBump"); bump.location = (350, -200)
    bump.inputs["Distance"].default_value = 0.04
    L.new(mask.outputs[0], bump.inputs["Strength"])
    L.new(sq.outputs[0], bump.inputs["Height"])
    L.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def setup():
    backup = os.path.join(REPO, "build", "backup", "Grip_before_render_scene.blend")
    os.makedirs(os.path.dirname(backup), exist_ok=True)
    if not os.path.exists(backup):
        shutil.copy2(BLEND, backup)
    bpy.ops.wm.open_mainfile(filepath=BLEND, load_ui=True)
    D = bpy.data

    # rebuild from scratch: drop only what an earlier setup made
    old = D.scenes.get(SCENE)
    if old:
        D.scenes.remove(old)
    stage = D.collections.get(STAGE)
    if stage:
        for o in list(stage.objects):
            data, kind = o.data, o.type
            D.objects.remove(o)
            if data and data.users == 0:
                getattr(D, {"MESH": "meshes", "LIGHT": "lights", "CAMERA": "cameras"}[kind]).remove(data)
        D.collections.remove(stage)

    ref = D.scenes["GripV"]
    sc = D.scenes.new(SCENE)
    sc.unit_settings.system = ref.unit_settings.system
    sc.unit_settings.scale_length = ref.unit_settings.scale_length
    sc.unit_settings.length_unit = ref.unit_settings.length_unit
    for name in SHARED_COLLECTIONS:
        sc.collection.children.link(D.collections[name])
    stage = D.collections.new(STAGE)
    sc.collection.children.link(stage)

    # render settings: modest Cycles on the GPU
    sc.render.engine = "CYCLES"
    sc.cycles.device = "GPU"
    sc.cycles.samples = 96
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.adaptive_threshold = 0.02
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 6
    sc.cycles.filter_width = 1.8
    sc.render.resolution_x, sc.render.resolution_y = 1600, 1200
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.film_transparent = False
    sc.view_settings.view_transform = "AgX"

    world = D.worlds.get("render world") or D.worlds.new("render world")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.55, 0.56, 0.58, 1.0)
    bg.inputs["Strength"].default_value = 0.55
    sc.world = world

    # floor
    me = D.meshes.new("render floor")
    s = 4000.0
    me.from_pydata([(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0)], [], [(0, 1, 2, 3)])
    floor = D.objects.new("render floor", me)
    floor["grip_color"] = 3
    stage.objects.link(floor)

    # sun lights: distance-independent, so the mm scale of the file does not matter
    for name, rot, energy, angle in [
        ("render key", (math.radians(40), 0, math.radians(-35)), 3.2, 12),
        ("render fill", (math.radians(60), 0, math.radians(120)), 0.9, 30),
        ("render rim", (math.radians(70), 0, math.radians(200)), 1.6, 8),
    ]:
        ld = D.lights.new(name, "SUN")
        ld.energy = energy
        ld.angle = math.radians(angle)
        lo = D.objects.new(name, ld)
        lo.rotation_euler = rot
        stage.objects.link(lo)

    cd = D.cameras.new("render camera")
    cd.lens = 70
    cd.sensor_width = 36
    cd.clip_start = 1
    cd.clip_end = 20000
    cam = D.objects.new("render camera", cd)
    stage.objects.link(cam)
    sc.camera = cam

    mat = build_print_material()
    sc.view_layers[0].material_override = mat

    for name in SHARED_COLLECTIONS:
        for o in D.collections[name].all_objects:
            o["grip_color"] = 1 if o.name in BUTTON_PARTS else 2 if o.name in ACCENT_PARTS else 0

    bpy.ops.wm.save_mainfile(filepath=BLEND)
    print("SETUP DONE: scene 'render' saved in", BLEND, flush=True)


# ---------------------------------------------------------------- render

def enable_gpu():
    prefs = bpy.context.preferences
    prefs.use_preferences_save = False
    cp = prefs.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            cp.compute_device_type = kind
        except TypeError:
            continue
        cp.get_devices()
        devs = [d for d in cp.devices if d.type == kind]
        if devs:
            for d in cp.devices:
                d.use = d.type == kind
            print("GPU:", kind, [d.name for d in devs], flush=True)
            return True
    return False


def apply_variant(controller, v):
    D = bpy.data
    gp = D.node_groups["global"].nodes["global parameters"]
    gp.inputs["variant"].default_value = controller
    gp.inputs["subdivision level"].default_value = SUBDIVISION
    if controller == "GripV":
        gp.inputs["body type"].default_value = v["body"]
        gp.inputs["hollow top"].default_value = v["body"] == "standard"
    else:
        gp.inputs["style"].default_value = v["style"]
        gp.inputs["body type"].default_value = "standard"
        gp.inputs["hollow top"].default_value = True
    for c in ("GripV", "GripX"):
        D.node_groups[f"{c} dpad stick"].nodes["dpad stick parameters"].inputs["dpad stick"].default_value = v["dpad"]
        D.node_groups[f"{c} abxy"].nodes["capacitive plate parameters"].inputs["capacitive"].default_value = v["cap"]
    sc = D.scenes[SCENE]
    show_plate = controller == "GripV" and v["body"] == "hollow"
    lc = sc.view_layers[0].layer_collection.children["case middle plate"]
    lc.exclude = not show_plate


def visible_bounds(sc):
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    lo = Vector((1e9, 1e9, 1e9)); hi = -lo
    for inst in dg.object_instances:
        o = inst.object
        if o.type != "MESH" or o.name.startswith("render "):
            continue
        for c in o.bound_box:
            p = inst.matrix_world @ Vector(c)
            lo = Vector(map(min, lo, p)); hi = Vector(map(max, hi, p))
    return lo, hi


def frame(cam, sc, lo, hi, direction, margin=1.12, target=None):
    direction = direction.normalized()
    center = target if target is not None else (lo + hi) / 2
    rot = (-direction).to_track_quat("-Z", "Y")
    cam.rotation_mode = "QUATERNION"
    cam.rotation_quaternion = rot
    aspect = sc.render.resolution_x / sc.render.resolution_y
    tan_x = (cam.data.sensor_width / 2) / cam.data.lens
    tan_y = tan_x / aspect
    inv = rot.to_matrix().transposed()
    dist = 0.0
    for c in itertools.product(*zip(lo, hi)):
        p = inv @ (Vector(c) - center)   # camera space, camera looks down -Z
        dist = max(dist, p.z + abs(p.x) * margin / tan_x, p.z + abs(p.y) * margin / tan_y)
    cam.location = center + direction * dist


def render(controllers, views, limit=None):
    bpy.ops.wm.open_mainfile(filepath=BLEND)   # read only: this mode never saves
    D = bpy.data
    sc = D.scenes[SCENE]
    print("WORKSPACES", [w.name for w in D.workspaces], "WINDOW SCENES",
          [w.scene.name for w in bpy.context.window_manager.windows], flush=True)
    bpy.context.window.scene = sc
    if not enable_gpu():
        sc.cycles.device = "CPU"
    cam = D.objects["render camera"]
    floor = D.objects["render floor"]
    for controller in controllers:
        sheet = []
        for v in VARIANTS[controller][:limit]:
            name = variant_name(controller, v)
            apply_variant(controller, v)
            lo, hi = visible_bounds(sc)
            floor.location.z = lo.z - 0.05
            folder = os.path.join(OUT, controller, name)
            os.makedirs(folder, exist_ok=True)
            for view in views:
                if view == "detail":
                    # left grip, seen from the outside and a little from the front, about 75 mm across
                    target = Vector((lo.x + 0.12 * (hi.x - lo.x), lo.y + 0.38 * (hi.y - lo.y), (lo.z + hi.z) / 2))
                    d = Vector((-1.0, -0.55, 0.35)).normalized()
                    cam.rotation_mode = "QUATERNION"
                    cam.rotation_quaternion = (-d).to_track_quat("-Z", "Y")
                    cam.location = target + d * 190
                else:
                    frame(cam, sc, lo, hi, VIEWS[view])
                sc.render.filepath = os.path.join(folder, f"{view}.png")
                bpy.ops.render.render(write_still=True)
                print("RENDERED", controller, name, view, flush=True)
            sheet.append(os.path.join(folder, "three_quarter.png"))
        if "three_quarter" in views:
            contact_sheet(sheet, os.path.join(OUT, f"{controller}_overview.png"))


def contact_sheet(paths, out, cols=4, scale=2):
    """Tile the 3/4 views (in VARIANTS order) at half size into one image."""
    import numpy as np
    tiles = []
    for p in paths:
        img = bpy.data.images.load(p)
        w, h = img.size
        a = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[::scale, ::scale]
        tiles.append(a)
        bpy.data.images.remove(img)
    th, tw = tiles[0].shape[:2]
    rows = math.ceil(len(tiles) / cols)
    grid = np.ones((rows * th, cols * tw, 4), dtype=np.float32)
    for i, t in enumerate(tiles):
        r, c = divmod(i, cols)
        grid[(rows - 1 - r) * th:(rows - r) * th, c * tw:(c + 1) * tw] = t   # Blender pixels start bottom-left
    img = bpy.data.images.new("sheet", cols * tw, rows * th, alpha=True)
    img.pixels[:] = grid.ravel()
    img.filepath_raw = out
    img.file_format = "PNG"
    img.save()
    print("SHEET", out, flush=True)


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if not args or args[0] not in ("setup", "render"):
        sys.exit("usage: blender -b --python grip_render.py -- setup | render [GripV|GripX] [--views a,b] [--limit n]")
    if args[0] == "setup":
        setup()
    else:
        views = list(VIEWS)
        if "--views" in args:
            views = args[args.index("--views") + 1].split(",")
        controllers = [a for a in args[1:] if a in VARIANTS] or list(VARIANTS)
        limit = int(args[args.index("--limit") + 1]) if "--limit" in args else None
        render(controllers, views, limit)
