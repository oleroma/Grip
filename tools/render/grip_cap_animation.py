r"""Assembly animation of the GripV caps: how a cap clicks onto its button shaft.

A shaft comes up through its hole from inside the case until its collar stops it. In a cutaway the cap turns
until its two ridges line up with the two grooves of the shaft, its walls spread over the shaft and the ridges
snap into the grooves. Then every other cap clicks on, and all buttons are pressed once.

  python tools/render/grip_cap_animation.py [-fps 12] [-quality preview|low|high] [-frames 1-60] [-stills 1,40,80]
      Same options as grip_animation.py, without -setup: nothing is saved in Grip.blend.
      -quality  preview: 240x180, to check the motion. low (default): 512x384. high: 1600x1200.
      -stills   only these output frames, and no clip (to check a few moments).
      Writes build/render/animation/caps-<date-time>/.

Every part is the real one, evaluated once from the scene "render" and copied into plain meshes that move.
The spread of the cap is worked out from the ridge and groove in those meshes, not drawn by hand.

Two things to know when building:
  - the grooves are at the ends of the long side of the hole, so a cap goes on in two of its four turns
  - Grip.blend keeps the cross and square caps a quarter turn off their shafts; the script turns them
    (their symbols look the same after a quarter turn)
"""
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
import grip_animation as A        # options, mp4 and webp
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

SCENE = "cap animation"
VARIANT = "GripV-standard-cap_knob"
SECONDS = 11.5
FADE = 0.4                       # s at the end that blend into the first frames, so the loop has no jump
QUALITY = {"preview": (15, 4), "low": (32, 16), "high": (100, 160)}     # % of 1600x1200, samples
HERO = "abxy caps down"          # the button of the cutaway: the front one, nothing stands before it

# The case, the shaft and the caps as collections of the scene "render". One shaft is made for every button.
CASE, KNOB, SHAFT = "case top", "capacitive", "abxy"
CAP_LEAVES = ["abxy caps", "select caps", "home cap", "dpad caps"]

# Cut faces: a lighter shade of the part they belong to (linear RGB); the shaft darker, to tell it from its cap
CUT_COLOURS = {"case": (0.16, 0.27, 0.56), "shaft": (0.62, 0.11, 0.008), "cap": (1.0, 0.36, 0.07)}

# Times in s
CUT_OPEN = (0.5, 1.6)
SHAFT_UP = (1.4, 2.3)            # the hero's shaft rises to its stop
CAP_IN = (2.1, 2.9)              # the cap comes in from above, its underside to the camera ...
CAP_TURN = (3.0, 3.6)            # ... turns a quarter, so its ridges meet the grooves ...
CAP_LEVEL = (3.4, 4.0)           # ... and lies down flat
CAP_CUT = (3.9, 4.4)             # now the cap is cut open too
TOUCH = (4.0, 4.5)               # down until the ridges touch the shaft
SPREAD = (4.5, 5.6)              # pressed on slowly, the walls spread
SNAP = 5.7                       # the ridges are in the grooves
CUT_CLOSE = (6.5, 7.3)
OTHERS_UP = (1.7, 2.4)           # the other shafts, behind the cutaway
FIRST_CLICK = 7.6                # then the other caps, one after another
CLICK_STEP = {"abxy caps": 0.32, "select caps": 0.12, "home cap": 0.16, "dpad caps": 0.14}
DROP = 0.45                      # a cap's fall, before its click
PRESS = 10.1                     # the wave of presses, spreading from the hero
PRESS_SPEED = 130.0              # mm/s

HOVER = 9.0                      # mm above its place where the hero cap turns
FALL = 38.0                      # mm the other caps fall
SHAFT_BELOW = 17.0               # mm below its place where a shaft starts
TOUCH_LIFT = 1.9                 # mm: ridges just above the shaft's edge
LATCH_LIFT = 0.32                # mm: past the widest point, from here the cap snaps by itself
CAP_TILT = math.radians(-70)     # how far the cap is tipped to show its underside
DIP = 0.3                        # mm the button gives at the click
PRESS_DEPTH = 1.5                # mm

# Camera: time, point looked at, direction towards the camera, width of the picture in mm
CAMERA_KEYS = [
    (0.0, (49, -31, 58), (-0.45, -1.0, 0.95), 66),
    (0.4, (49, -31, 58), (-0.45, -1.0, 0.95), 66),
    (1.5, (49, -43, 53.5), (-0.10, -1.0, 0.20), 34),
    (2.0, (49, -43, 53.5), (-0.10, -1.0, 0.20), 34),
    (2.9, (49, -43, 62.0), (-0.18, -1.0, 0.24), 34),
    (3.7, (49, -43, 62.0), (-0.18, -1.0, 0.24), 32),
    (4.6, (49, -43, 59.2), (-0.10, -1.0, 0.16), 16),
    (6.2, (49, -43, 59.2), (-0.10, -1.0, 0.16), 15),
    (7.4, (49, -31, 58), (-0.45, -1.0, 0.95), 62),
    (8.2, (49, -31, 58), (-0.45, -1.0, 0.95), 62),
    (9.5, (0, -40, 54), (-0.28, -1.0, 1.10), 182),
    (11.5, (0, -40, 54), (-0.28, -1.0, 1.10), 178),
]


def ease(t, span):
    """0 before the span, 1 after it, smooth in between."""
    x = min(max((t - span[0]) / (span[1] - span[0]), 0.0), 1.0)
    return x * x * (3 - 2 * x)


def bounce(t, at, depth):
    """A short dip after a click that rings out."""
    dt = t - at
    return -depth * math.exp(-dt * 9.0) * math.cos(dt * 22.0) if dt >= 0 else 0.0


# ---------------------------------------------------------------- the parts

def leaf_mesh(D, dg, leaf):
    """The evaluated parts of a "render" collection instance as one mesh in world space, tags included."""
    src = D.scenes[R.SCENE]
    empty = next(o for o in src.objects if o.get("grip_leaf") == leaf)
    for inst in dg.object_instances:        # an instance is only valid inside this loop
        if inst.is_instance and inst.parent.original == empty and inst.object.type == "MESH":
            me = D.meshes.new_from_object(inst.object, preserve_all_data_layers=True, depsgraph=dg)
            me.transform(inst.matrix_world)
            return me
    sys.exit(f"no mesh in {leaf!r}")


def coords(me):
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def loose_parts(D, me):
    """One mesh for each separate body in a mesh."""
    import bmesh
    parent = list(range(len(me.vertices)))
    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for e in me.edges:
        a, b = (root(v) for v in e.vertices)
        parent[a] = b
    out = []
    for r in sorted({root(i) for i in range(len(parent))}):
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.verts.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.verts[i] for i in range(len(parent)) if root(i) != r], context="VERTS")
        part = me.copy()
        bm.to_mesh(part)
        bm.free()
        out.append(part)
    return out


def ridge_box(co):
    """Bounding box (x, y) of a cap's opening at its ridges: the vertices nearest to its middle, low in the cap."""
    z0, z1 = co[:, 2].min(), co[:, 2].max()
    low = co[(co[:, 2] > z0 + 0.1) & (co[:, 2] < z0 + (z1 - z0) * 0.35)]
    mid = (co.min(0) + co.max(0)) / 2
    r = np.abs(low[:, :2] - mid[:2]).max(1)
    inner = low[r < 3.3]                   # the opening is 5.9 to 6.5 mm wide, the outside of a cap 8.4 or more
    return inner.min(0), inner.max(0)


def find_buttons(D, dg, case):
    """{name: cap mesh, centre of its shaft, long axis of its hole (0 = x), quarter turn the cap needs}."""
    tree = BVHTree.FromPolygons([v.co for v in case.vertices], [p.vertices for p in case.polygons])
    out = {}
    for leaf in CAP_LEAVES:
        parts = loose_parts(D, leaf_mesh(D, dg, leaf))
        boxes = [ridge_box(coords(p)) for p in parts]
        centres = [(lo + hi) / 2 for lo, hi in boxes]
        middle = sum(centres) / len(centres)
        for part, (lo, hi), c in zip(parts, boxes, centres):
            size = hi - lo
            ridge_axis = 0 if size[0] > size[1] else 1      # the ridges are 5.9 mm apart and 4.6 mm long
            at = Vector((c[0], c[1], 49.7))
            reach = [sum(tree.ray_cast(at, Vector(d) * s)[3] for s in (1, -1)) for d in ((1, 0, 0), (0, 1, 0))]
            hole_axis = 0 if reach[0] > reach[1] else 1
            dx, dy = c[0] - middle[0], c[1] - middle[1]
            side = ("right" if dx > 0 else "left") if abs(dx) > abs(dy) else ("up" if dy > 0 else "down")
            if leaf == "select caps":
                side = f"{'up' if dy > 0 else 'down'} {'right' if dx > 0 else 'left'}"
            name = f"{leaf} {side}" if len(parts) > 1 else leaf
            out[name] = dict(leaf=leaf, mesh=part, centre=Vector((c[0], c[1], 0.0)), hole_axis=hole_axis,
                             ridge_axis=ridge_axis, turn=0.0 if ridge_axis == hole_axis else math.pi / 2)
            print("BUTTON", name, "centre", [round(float(x), 2) for x in c[:2]], "hole long axis", "xy"[hole_axis],
                  "ridges", "xy"[ridge_axis], flush=True)
    return out


class Spread:
    """How far a cap's walls open while it is `lift` mm above its place, from the real ridge and groove."""

    def __init__(self, shaft, shaft_axis, cap, cap_axis):
        s = np.abs(shaft[:, shaft_axis])
        levels = sorted({round(z, 3) for z in shaft[:, 2] if z > cap[:, 2].min() - 0.5})
        self.sz = np.array(levels)
        self.sw = np.array([s[np.abs(shaft[:, 2] - z) < 0.002].max() for z in levels])
        across = np.abs(cap[:, 1 - cap_axis])
        wall = cap[(np.abs(cap[:, cap_axis]) < 3.3) & (across < 3.3)]    # the opening's own vertices
        levels = sorted({round(z, 2) for z in wall[:, 2]})
        self.cz = np.array(levels)
        self.cw = np.array([np.abs(wall[np.abs(wall[:, 2] - z) < 0.01][:, cap_axis]).max() for z in levels])
        self.top = self.cz.max()
        self.ridge = self.cz[self.cw < self.cw.min() + 0.01].mean()

    def __call__(self, lift):
        z = np.linspace(self.cz.min(), self.cz.max(), 400)
        shaft = np.interp(z + lift, self.sz, self.sw, left=self.sw[0], right=0.0)
        return max(0.0, float((shaft - np.interp(z, self.cz, self.cw)).max()) - 0.005)


def spread_cap(co, axis, opening, spread):
    """The cap's two walls bend outwards from its roof; `opening` mm at the ridges."""
    bent = co.copy()
    down = np.clip((spread.top - co[:, 2]) / (spread.top - spread.ridge), 0.0, 1.3)
    side = np.clip(co[:, axis] / 1.5, -1.0, 1.0)
    bent[:, axis] += opening * down * side
    return bent


# ---------------------------------------------------------------- the scene

def object_space_material(D):
    """The render material with its patterns fixed to the part, so they don't crawl over parts that move."""
    mat = D.materials[R.MATERIAL].copy()
    mat.name = "cap animation plastic"
    nt = mat.node_tree
    tc = nt.nodes.new("ShaderNodeTexCoord")
    for link in list(nt.links):
        if link.from_socket.name != "Position" or link.from_node.bl_idname != "ShaderNodeNewGeometry":
            continue
        if link.to_node.bl_idname == "ShaderNodeVectorMath" and link.to_node.operation == "ADD":
            continue                                  # the start of the wall rays: a place in the scene
        nt.links.new(tc.outputs["Object"], link.to_socket)
    return mat


def cut_material(D, name):
    mat = D.materials.new(f"cap animation cut {name}")
    mat.use_nodes = True
    b = next(n for n in mat.node_tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    b.inputs["Base Color"].default_value = (*CUT_COLOURS[name], 1.0)
    b.inputs["Roughness"].default_value = 0.6
    b.inputs["Specular IOR Level"].default_value = 0.2
    return mat


def add_part(D, coll, name, me, centre, mat):
    """An object whose origin is `centre`, so it turns about its own middle."""
    me.transform(Matrix.Translation(-centre))
    me.materials.clear()
    me.materials.append(mat)
    me.polygons.foreach_set("material_index", np.zeros(len(me.polygons), dtype=np.int32))
    ob = D.objects.new(name, me)
    ob.location = centre
    coll.objects.link(ob)
    return ob


def add_cut(D, coll, ob, kind):
    """A big box that takes away everything in front of the cut plane; its faces give the cut its colour."""
    import bmesh
    me = D.meshes.new(f"cap animation cutter {kind}")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0, -0.5, 0)))
    bm.to_mesh(me)
    bm.free()
    me.transform(Matrix.Diagonal((400, 200, 200, 1)))
    me.materials.append(cut_material(D, kind))
    box = D.objects.new(f"cap animation cutter {kind}", me)
    box.hide_render = True
    coll.objects.link(box)
    m = ob.modifiers.new("cut", "BOOLEAN")
    m.operation, m.solver, m.object, m.material_mode = "DIFFERENCE", "MANIFOLD", box, "TRANSFER"
    return box, m


def build(D):
    src = D.scenes[R.SCENE]
    bpy.context.window.scene = src
    dg = bpy.context.evaluated_depsgraph_get()
    case, knob, shaft = (leaf_mesh(D, dg, leaf) for leaf in (CASE, KNOB, SHAFT))
    buttons = find_buttons(D, dg, case)

    sc = D.scenes.new(SCENE)
    for k in ("system", "scale_length", "length_unit"):
        setattr(sc.unit_settings, k, getattr(src.unit_settings, k))
    R.render_settings(sc)
    sc.world = src.world
    sc.collection.children.link(D.collections[R.STAGE])
    coll = D.collections.new(SCENE)
    sc.collection.children.link(coll)
    mat = object_space_material(D)

    origin = Vector((0, 0, 0))
    case_ob = add_part(D, coll, "cap animation case", case, origin, mat)
    add_part(D, coll, "cap animation knob", knob, origin, mat)
    s = coords(shaft)
    mid = (s.min(0) + s.max(0)) / 2
    size = s.max(0) - s.min(0)
    shaft_axis = 0 if size[0] > size[1] else 1
    shaft.transform(Matrix.Translation((-mid[0], -mid[1], 0)))
    for name, b in buttons.items():
        turn = 0.0 if b["hole_axis"] == shaft_axis else math.pi / 2
        z = coords(b["mesh"])[:, 2]
        b["middle"] = b["centre"] + Vector((0, 0, (z.min() + z.max()) / 2))     # what the cap turns about
        me = shaft.copy()
        me.transform(Matrix.Rotation(turn, 4, "Z"))
        b["shaft"] = add_part(D, coll, f"cap animation shaft {name}", me, origin, mat)
        b["cap"] = add_part(D, coll, f"cap animation cap {name}", b["mesh"], b["middle"], mat)
        b["cap"].rotation_mode = "ZYX"                  # turn first, then tilt

    hero = buttons[HERO]
    hero["rest"] = coords(hero["cap"].data)
    shaft_co = coords(hero["shaft"].data) - np.array((0, 0, hero["middle"].z))
    hero["spread"] = Spread(shaft_co, hero["hole_axis"], hero["rest"], hero["ridge_axis"])
    print("SPREAD by lift", {x / 10: round(hero["spread"](x / 10), 3) for x in range(0, 21, 2)}, flush=True)
    cuts = [(*add_cut(D, coll, ob, kind), opens, front) for ob, kind, opens, front in (
        (case_ob, "case", CUT_OPEN, -95), (hero["shaft"], "shaft", CUT_OPEN, -95), (hero["cap"], "cap", CAP_CUT, -50))]

    cd = D.cameras.new(SCENE)
    cd.lens, cd.sensor_width, cd.clip_start, cd.clip_end = 70, 36, 1, 20000
    cam = D.objects.new(SCENE, cd)
    coll.objects.link(cam)
    sc.camera = cam
    return sc, buttons, cuts


# ---------------------------------------------------------------- the motion

def click_times(buttons):
    """When each cap clicks on: the hero, the other face buttons, then select, home and the D-pad."""
    out, t = {HERO: SNAP}, FIRST_CLICK
    order = {"up": 0, "right": 1, "left": 2, "up right": 0, "down right": 1, "down left": 2, "up left": 3, "down": 3}
    for leaf in CAP_LEAVES:
        names = [n for n in buttons if buttons[n]["leaf"] == leaf and n != HERO]
        for n in sorted(names, key=lambda n: order.get(n[len(leaf) + 1:], 0)):
            out[n] = t
            t += CLICK_STEP[leaf]
    return out


def cap_lift(name, t, click):
    """How far a cap is above its place, in mm."""
    if name == HERO:
        lift = HOVER + 16 * (1 - ease(t, CAP_IN)) - (HOVER - TOUCH_LIFT) * ease(t, TOUCH)
        lift -= (TOUCH_LIFT - LATCH_LIFT) * ease(t, SPREAD)
        return 0.0 if t >= SNAP else max(lift, LATCH_LIFT)
    x = min(max((t - click + DROP) / DROP, 0.0), 1.0)
    return FALL * (1 - x ** 1.8)


def pose(D, sc, buttons, cuts, clicks, t):
    centre = buttons[HERO]["centre"]
    for name, b in buttons.items():
        hero, click = name == HERO, clicks[name]
        lift = cap_lift(name, t, click)
        press = PRESS + (b["centre"] - centre).length / PRESS_SPEED
        pressed = -PRESS_DEPTH * ease(t, (press, press + 0.15)) * (1 - ease(t, (press + 0.2, press + 0.4)))
        both = bounce(t, click, DIP) + pressed
        grown = 1.0 if hero else ease(t, (click - DROP, click - 0.6 * DROP))      # it grows in as it falls
        up = ease(t, SHAFT_UP if hero else OTHERS_UP)
        b["shaft"].location = b["centre"] + Vector((0, 0, -SHAFT_BELOW * (1 - up) + both))
        b["cap"].location = b["middle"] + Vector((0, 0, lift + both))
        early = math.pi / 2 * (1 - ease(t, CAP_TURN)) if hero else 0.0
        tilt = CAP_TILT * (1 - ease(t, CAP_LEVEL)) if hero else 0.0
        b["cap"].rotation_euler = (tilt, 0, b["turn"] + early)
        b["cap"].scale = (max(grown, 0.01),) * 3
        b["cap"].hide_render = t < CAP_IN[0] if hero else grown == 0.0
        b["shaft"].hide_render = up == 0.0
        if hero:
            opening = b["spread"](lift) if lift > 0 else 0.0
            me = b["cap"].data
            me.vertices.foreach_set("co", spread_cap(b["rest"], b["ridge_axis"], opening, b["spread"]).ravel())
            me.update()
    for box, mod, opens, front in cuts:                 # the cut plane comes in from `front` (y in mm)
        amount = ease(t, opens) * (1 - ease(t, CUT_CLOSE))
        box.location = (0, front + (centre.y - front) * amount, 50)
        mod.show_render = mod.show_viewport = amount > 0.0

    keys = CAMERA_KEYS
    i = max(k for k in range(len(keys)) if keys[k][0] <= t)
    a, b = keys[i], keys[min(i + 1, len(keys) - 1)]
    x = ease(t, (a[0], b[0])) if b[0] > a[0] else 0.0
    target = Vector(a[1]).lerp(Vector(b[1]), x)
    d = Vector(a[2]).normalized().slerp(Vector(b[2]).normalized(), x)
    width = math.exp(math.log(a[3]) * (1 - x) + math.log(b[3]) * x)
    cam = sc.camera
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    cam.location = target + d * (width * cam.data.lens / cam.data.sensor_width)


def fade_ends(out, count, fps):
    """Blend the last frames into the first one (still for that long), so the clip loops softly."""
    n = round(FADE * fps)
    first = bpy.data.images.load(os.path.join(out, "frame_0001.png"))
    a = np.array(first.pixels[:], dtype=np.float32)
    for k in range(n):
        path = os.path.join(out, f"frame_{count - n + 1 + k:04d}.png")
        img = bpy.data.images.load(path)
        x = (k + 1) / (n + 1)
        img.pixels.foreach_set(np.array(img.pixels[:], dtype=np.float32) * (1 - x) + a * x)
        img.file_format = "PNG"
        img.save()


def main():
    opt = A.options()
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    stills = [int(n) for n in raw[raw.index("-stills") + 1].split(",")] if "-stills" in raw else None
    bpy.ops.wm.open_mainfile(filepath=R.BLEND, load_ui=False)
    D = bpy.data
    v = next(v for v in R.VARIANTS["GripV"] if v["name"] == VARIANT)
    gp = D.node_groups["global"].nodes["global parameters"]
    keep = {k: gp.inputs[k].default_value for k in ("subdivision level", "voxel resolution")}
    R.apply_variant("GripV", v)
    gp.inputs[R.CASE_BAKE].default_value = False
    if opt["quality"] != "high":
        for k, val in keep.items():
            gp.inputs[k].default_value = val
    sc, buttons, cuts = build(D)
    bpy.context.window.scene = sc
    clicks = click_times(buttons)
    if not R.enable_gpu():
        sc.cycles.device = "CPU"
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    percent, samples = QUALITY[opt["quality"]]
    sc.render.resolution_percentage = percent
    if opt["quality"] != "high":
        sc.cycles.samples, sc.cycles.adaptive_min_samples = samples, min(samples, 8)
        for n in buttons[HERO]["cap"].data.materials[0].node_tree.nodes:     # the slow part of the material
            if n.bl_idname in ("ShaderNodeBevel", "ShaderNodeAmbientOcclusion"):
                n.samples = 3
    count = round(SECONDS * opt["fps"])
    picked = stills or range(1, count + 1)
    if opt["frames"]:
        a, b = (int(x) for x in opt["frames"].split("-"))
        picked = range(a, b + 1)
    out = opt.get("out") or os.path.join(R.REPO, "build", "render", "animation", "caps-" + time.strftime("%Y%m%d-%H%M"))
    os.makedirs(out, exist_ok=True)
    start = time.time()
    print(f"PLAN: {len(picked)} frames at {opt['fps']} fps, quality {opt['quality']} -> {out}", flush=True)
    for n in picked:
        pose(D, sc, buttons, cuts, clicks, (n - 1) / opt["fps"])
        sc.render.filepath = os.path.join(out, f"frame_{n:04d}.png")
        bpy.ops.render.render(write_still=True, scene=sc.name)
        print("RENDERED", n, f"{time.time() - start:.0f} s", flush=True)
    print("DONE", len(picked), "frames in", f"{time.time() - start:.0f} s", "->", out, flush=True)
    if len(picked) == count:
        fade_ends(out, count, opt["fps"])
        A.make_mp4(out, opt["fps"])


if __name__ == "__main__":
    main()
