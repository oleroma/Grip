r"""Assembly animation of the GripV caps: how a cap clicks onto its button shaft.

The controller is closed and screwed first, with the shafts in it: then there is something to push against, as
each shaft stands on its switch on the board. In a cutaway the cap turns until its two ridges line up with the two
notches of the shaft, comes down tilted and hooks one ridge into its notch. Then it is pressed down and sideways
until the second ridge snaps in. Every other cap goes on the same way, and all buttons are pressed once.
(Pressing a cap on straight down is very hard: both walls would have to spread at once.)

  python tools/render/grip_cap_animation.py [-fps 12] [-quality preview|low|medium|high] [-frames 1-60] [-stills 1,40,80]
      Same options as grip_animation.py, without -setup: nothing is saved in Grip.blend.
      -quality  preview: 240x180, to check the motion. low (default): 512x384. high: 1600x1200.
                medium: 1280x960, full light and model detail, smooth plastic without print lines (grip_quick_look.py).
      -stills   only these output frames, and no clip (to check a few moments).
      Writes build/render/animation/caps-<date-time>/.

Every part is the real one, evaluated once from the scene "render" and copied into plain meshes that move.
The path of the tilted cap and how far its wall spreads are worked out from the ridge and notch in those meshes.

Two things to know when building:
  - the notches are at the ends of the long side of the hole, so a cap goes on in two of its four turns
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
import grip_quick_look
import grip_animation as A        # options, mp4 and webp
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

SCENE = "cap animation"
VARIANT = "GripV-standard-cap_knob"
SECONDS = 13.8
FADE = 0.4                       # s at the end that blend into the first frames, so the loop has no jump
QUALITY = {"preview": (15, 4), "low": (32, 16), "high": (100, 160)}     # % of 1600x1200, samples
HERO = "abxy caps down"          # the button of the cutaway: the front one, nothing stands before it

# Collections of the scene "render". One shaft is made for every button; the caps go on during the clip.
SHAFT = "abxy"
SHAFT_LEAVES = ["abxy", "select", "home", "dpad"]
CASE = "case top"
CUT_KINDS = {"case top": "case", "case bottom": "case", "battery cover": "case", "case middle plate": "case",
             "PCB": "board"}   # others: "dark"
CAP_LEAVES = ["abxy caps", "select caps", "home cap", "dpad caps"]

CUT_FRONT = -95                  # y in mm, just before the case: where the cut starts

# Cut faces: a lighter shade of the part they belong to (linear RGB); the shaft darker, to tell it from its cap
CUT_COLOURS = {"case": (0.16, 0.27, 0.56), "shaft": (0.62, 0.11, 0.008), "cap": (1.0, 0.36, 0.07),
               "board": (0.01, 0.2, 0.05), "dark": (0.06, 0.06, 0.07)}

# Times in s
CUT_OPEN = (0.7, 1.9)
CAP_IN = (2.2, 3.0)              # the cap comes in from above, its underside to the camera ...
CAP_TURN = (3.0, 3.6)            # ... turns a quarter, so its ridges meet the grooves ...
CAP_LEVEL = (3.4, 4.1)           # ... and tips over, one side lower
CAP_CUT = (3.9, 4.4)             # now the cap is cut open too
LOWER = (4.0, 4.7)               # down, the lower ridge beside its notch
HOOK = (4.8, 5.3)                # sideways: the first ridge goes into its notch
ROLL = (5.5, 6.8)                # pressed down and sideways, the other wall spreads
SNAP = 6.9                       # the second ridge is in its notch
CUT_CLOSE = (7.8, 8.6)
FIRST_CLICK = 9.2                # then the other caps, one after another
CLICK_STEP = {"abxy caps": 0.5, "select caps": 0.16, "home cap": 0.2, "dpad caps": 0.18}
DROP = 1.1                       # from the start of a cap's fall to its click: fall, hook, press
PRESS = 12.5                     # the wave of presses, spreading from the hero
PRESS_SPEED = 130.0              # mm/s

HOVER = 9.0                      # mm above its place where the hero cap turns
FALL = 95.0                      # mm the other caps come down: they start above the picture, at full size
HOOK_TILT = math.radians(24)     # the cap's tilt when its first ridge goes in
LATCH_TILT = math.radians(4)     # from here the second ridge snaps in by itself
ASIDE = 0.5                      # mm the cap stands to the side before it hooks: past the shaft, clear of the case
CAP_TILT = math.radians(-70)     # how far the cap is tipped to show its underside
DIP = 0.3                        # mm the button gives at the click
PRESS_DEPTH = 0.6                # mm

# Camera: time, point looked at, direction towards the camera, width of the picture in mm
CAMERA_KEYS = [
    (0.0, (0, -40, 28), (-0.28, -1.0, 1.10), 200),
    (0.4, (0, -40, 28), (-0.28, -1.0, 1.10), 200),
    (1.9, (49, -43, 50.0), (-0.10, -1.0, 0.20), 36),
    (2.3, (49, -43, 50.0), (-0.10, -1.0, 0.20), 36),
    (3.1, (49, -43, 62.0), (-0.18, -1.0, 0.24), 34),
    (3.7, (49, -43, 62.0), (-0.18, -1.0, 0.24), 32),
    (4.7, (49, -43, 60.6), (-0.10, -1.0, 0.16), 21),
    (5.4, (49, -43, 60.6), (-0.10, -1.0, 0.16), 20),
    (6.6, (49, -43, 59.4), (-0.10, -1.0, 0.16), 16),
    (7.5, (49, -43, 59.4), (-0.10, -1.0, 0.16), 15),
    (8.6, (49, -31, 60), (-0.45, -1.0, 0.95), 62),
    (10.1, (49, -31, 60), (-0.45, -1.0, 0.95), 62),
    (11.7, (0, -40, 28), (-0.28, -1.0, 1.10), 200),
    (13.8, (0, -40, 28), (-0.28, -1.0, 1.10), 200),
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
    if empty.hide_render:
        return None
    for inst in dg.object_instances:        # an instance is only valid inside this loop
        if inst.is_instance and inst.parent.original == empty and inst.object.type == "MESH":
            me = D.meshes.new_from_object(inst.object, preserve_all_data_layers=True, depsgraph=dg)
            me.transform(inst.matrix_world)
            return me if len(me.vertices) else None
    return None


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
    inner = low[r < 3.7]                   # the opening is 5.9 to 6.5 mm wide, up to 0.3 mm off the middle; a cap 8.4 or more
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


def section(me, axis):
    """Points (along axis, z), 0.04 mm apart, on the outline of a mesh cut through its middle."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(me)
    normal = (0, 1, 0) if axis == 0 else (1, 0, 0)
    cut = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, 0, 0), plane_no=normal)
    out = []
    for e in cut["geom_cut"]:
        if isinstance(e, bmesh.types.BMEdge):
            a, b = (np.array((v.co[axis], v.co.z)) for v in e.verts)
            out += [a + (b - a) * x for x in np.linspace(0, 1, 2 + int(np.linalg.norm(b - a) / 0.04))]
    bm.free()
    return np.array(out)


class ClipOn:
    """The path of a cap that rolls onto its shaft: its first ridge hooked in a notch on the - side, the + side
    coming down. Worked out in the plane through both notches, around the middle of the cap."""

    STEPS = 41
    TOUCHING = 0.015     # mm the parts may overlap before it counts

    def __init__(self, shaft, shaft_axis, cap_mesh, cap_axis):
        levels = sorted({round(z, 3) for z in shaft[:, 2]})
        self.sz = np.array(levels)
        self.sw = np.array([np.abs(shaft[np.abs(shaft[:, 2] - z) < 0.002][:, shaft_axis]).max() for z in levels])
        self.points = section(cap_mesh, cap_axis)
        inner = self.points[np.abs(self.points[:, 0]) < 3.7]
        inner = inner[inner[:, 1] < inner[:, 1].min() + 2.05]              # below the roof
        self.top = inner[:, 1].max()
        self.ridge = inner[np.abs(inner[:, 0]) < np.abs(inner[:, 0]).min() + 0.02][:, 1].mean()
        self.wall = self.points[:, 0] > 2.5                                # the wall that spreads
        self.tilts = np.linspace(0.0, HOOK_TILT, self.STEPS)
        self.path = np.array([self.solve(a) for a in self.tilts])          # sideways, up, spread per tilt

    def overlap(self, x, z):
        return np.interp(z, self.sz, self.sw, left=0.0, right=0.0) - np.abs(x)

    def turned(self, p, tilt):
        c, s = math.cos(tilt), math.sin(tilt)
        return p[:, 0] * c - p[:, 1] * s, p[:, 0] * s + p[:, 1] * c

    def solve(self, tilt):
        """As far sideways as the first notch lets the cap go, and the spread the other wall then needs."""
        x, z = self.turned(self.points[~self.wall], tilt)
        best = None
        for up in np.arange(-0.6, 1.6, 0.02):
            for side in np.arange(-1.0, 0.4, 0.02)[::-1]:
                if best and side - 0.05 * abs(up) <= best[0]:
                    break
                if self.overlap(x + side, z + up).max() <= self.TOUCHING:
                    best = (side - 0.05 * abs(up), side, up)
                    break
        if best is None:
            sys.exit(f"the cap does not fit on the shaft at {math.degrees(tilt):.0f} degrees")
        _, side, up = best
        wall = self.points[self.wall]
        for spread in np.arange(0.0, 1.0, 0.01):
            x, z = self.turned(self.bend(wall, 0, 1, spread), tilt)
            if self.overlap(x + side, z + up).max() <= self.TOUCHING:
                return side, up, spread
        sys.exit("the cap's wall cannot spread far enough")

    def at(self, tilt):
        return [float(np.interp(tilt, self.tilts, self.path[:, i])) for i in range(3)]

    def bend(self, co, axis, sign, spread):
        """The wall on the `sign` side bends outwards from the cap's roof; `spread` mm at the ridge."""
        bent = co.copy()
        down = np.clip((self.top - co[:, -1]) / (self.top - self.ridge), 0.0, 1.3)
        bent[:, axis] += sign * spread * down * np.clip(sign * co[:, axis] / 1.5, 0.0, 1.0)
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


def is_closed(me):
    """No open edges (one where the part touches itself, with four faces, is fine): only then can the boolean cut it."""
    uses = np.zeros(len(me.edges), dtype=np.int32)
    loops = np.empty(len(me.loops), dtype=np.int32)
    me.loops.foreach_get("edge_index", loops)
    np.add.at(uses, loops, 1)
    return bool((uses > 0).all() and (uses % 2 == 0).all())


def clipped_material(mat):
    """The material, see-through in front of the cut plane, for board parts whose mesh can't be cut.
    Returns it and the node that holds the plane's y."""
    mat = mat.copy()
    mat.name = "cap animation plastic, clipped"
    N, L = mat.node_tree.nodes, mat.node_tree.links
    out = next(n for n in N if n.bl_idname == "ShaderNodeOutputMaterial")
    shaded = out.inputs["Surface"].links[0].from_socket
    geo, split = N.new("ShaderNodeNewGeometry"), N.new("ShaderNodeSeparateXYZ")
    plane, front = N.new("ShaderNodeValue"), N.new("ShaderNodeMath")
    clear, mix = N.new("ShaderNodeBsdfTransparent"), N.new("ShaderNodeMixShader")
    front.operation = "LESS_THAN"
    L.new(geo.outputs["Position"], split.inputs[0])
    L.new(split.outputs["Y"], front.inputs[0])
    L.new(plane.outputs[0], front.inputs[1])
    L.new(front.outputs[0], mix.inputs[0])
    L.new(shaded, mix.inputs[1])
    L.new(clear.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs["Surface"])
    return mat, plane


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


def build(D, ready={}):
    """ready: {collection: mesh} of parts that come from elsewhere, so Blender doesn't work them out."""
    src = D.scenes[R.SCENE]
    for o in [o for o in src.objects if o.get("grip_leaf") in ready]:
        D.objects.remove(o)
    bpy.context.window.scene = src
    dg = bpy.context.evaluated_depsgraph_get()
    body = {leaf: leaf_mesh(D, dg, leaf) for leaf, *_ in R.LEAVES if leaf not in [*CAP_LEAVES, *SHAFT_LEAVES, *ready]}
    body.update(ready)
    body = {leaf: me for leaf, me in body.items() if me}
    shaft = leaf_mesh(D, dg, SHAFT)
    buttons = find_buttons(D, dg, body[CASE])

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
    clipped, plane = clipped_material(mat)
    cuts = []
    for leaf, me in body.items():
        closed = is_closed(me)
        print("CUT" if closed else "NOT CLOSED, clipped", leaf, flush=True)
        ob = add_part(D, coll, f"cap animation {leaf}", me, origin, mat if closed else clipped)
        if closed:
            cuts.append((*add_cut(D, coll, ob, CUT_KINDS.get(leaf, "dark")), CUT_OPEN, CUT_FRONT))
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
        b["cap"].rotation_mode = "QUATERNION"

    hero = buttons[HERO]
    hero["rest"] = coords(hero["cap"].data)
    shaft_co = coords(hero["shaft"].data) - np.array((0, 0, hero["middle"].z))
    clip = ClipOn(shaft_co, hero["hole_axis"], hero["cap"].data, hero["ridge_axis"])
    print("CLIP ON tilt: sideways, up, spread (mm)", flush=True)
    for a, p in list(zip(clip.tilts, clip.path))[::4]:
        print(f"  {math.degrees(a):4.1f}:", [round(float(v), 2) for v in p], flush=True)
    cuts += [(*add_cut(D, coll, ob, kind), opens, front) for ob, kind, opens, front in (
        (hero["shaft"], "shaft", CUT_OPEN, CUT_FRONT), (buttons["home cap"]["shaft"], "shaft", CUT_OPEN, CUT_FRONT),
        (hero["cap"], "cap", CAP_CUT, -50))]

    cd = D.cameras.new(SCENE)
    cd.lens, cd.sensor_width, cd.clip_start, cd.clip_end = 70, 36, 1, 20000
    cam = D.objects.new(SCENE, cd)
    coll.objects.link(cam)
    sc.camera = cam
    return sc, buttons, cuts, plane, clip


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


def cap_pose(name, t, click, clip):
    """(tilt, mm sideways, mm up, spread of the wall) of a cap on its way to its shaft."""
    if t >= click:
        return 0.0, 0.0, 0.0, 0.0
    hero = name == HERO
    fall, hook, roll = (LOWER, HOOK, ROLL) if hero else (
        (click - DROP, click - 0.45), (click - 0.45, click - 0.3), (click - 0.27, click - 0.03))
    tilt = HOOK_TILT * (ease(t, CAP_LEVEL) if hero else 1.0)
    tilt -= (HOOK_TILT - LATCH_TILT) * ease(t, roll)
    side, up, spread = clip.at(tilt)
    away = 1 - ease(t, hook)
    if hero:
        high = HOVER * (1 - ease(t, fall)) + 16 * (1 - ease(t, CAP_IN))
        aside = ASIDE * ease(t, CAP_LEVEL)
    else:
        x = min(max((t - fall[0]) / (fall[1] - fall[0]), 0.0), 1.0)
        high, aside = FALL * (1 - x) ** 2, ASIDE
    if away > 0:                       # not hooked yet: beside its place, no contact
        hooked = clip.at(HOOK_TILT)
        side, up, spread = hooked[0] - aside * away, hooked[1] + high, 0.0
    return tilt, side, up, spread


def pose(sc, buttons, cuts, plane, clip, clicks, t):
    centre = buttons[HERO]["centre"]
    for name, b in buttons.items():
        hero, click = name == HERO, clicks[name]
        tilt, side, lift, spread = cap_pose(name, t, click, clip)
        press = PRESS + (b["centre"] - centre).length / PRESS_SPEED
        pressed = -PRESS_DEPTH * ease(t, (press, press + 0.15)) * (1 - ease(t, (press + 0.2, press + 0.4)))
        both = bounce(t, click, DIP) + pressed
        b["shaft"].location = b["centre"] + Vector((0, 0, both))
        # the cap: its quarter turn, then the tilt over its first notch, then (hero) tipped to show its underside
        early = math.pi / 2 * (1 - ease(t, CAP_TURN)) if hero else 0.0
        shown = CAP_TILT * (1 - ease(t, CAP_LEVEL)) if hero else 0.0
        along = Matrix.Rotation(0.0 if b["hole_axis"] == 0 else math.pi / 2, 3, "Z") @ Vector((1, 0, 0))
        turn = Matrix.Rotation(b["turn"] + early, 3, "Z")
        roll = Matrix.Rotation(-tilt, 3, Vector((0, 0, 1)).cross(along))
        b["cap"].rotation_quaternion = (Matrix.Rotation(shown, 3, "X") @ roll @ turn).to_quaternion()
        b["cap"].location = b["middle"] + along * side + Vector((0, 0, lift + both))
        b["cap"].hide_render = t < (CAP_IN[0] if hero else click - DROP)
        if hero:
            ridge = Vector((1, 0, 0) if b["ridge_axis"] == 0 else (0, 1, 0))
            sign = 1 if (Matrix.Rotation(b["turn"], 3, "Z") @ ridge).dot(along) > 0 else -1
            me = b["cap"].data
            me.vertices.foreach_set("co", clip.bend(b["rest"], b["ridge_axis"], sign, spread).ravel())
            me.update()
    opened = ease(t, CUT_OPEN) * (1 - ease(t, CUT_CLOSE))
    plane.outputs[0].default_value = CUT_FRONT + (centre.y - CUT_FRONT) * opened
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


def render_quality(sc, mat, quality):
    """Size and samples from QUALITY, on the graphics card when there is one."""
    if not R.enable_gpu():
        sc.cycles.device = "CPU"
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    percent, samples = QUALITY[quality]
    sc.render.resolution_percentage = percent
    if quality != "high":
        sc.cycles.samples, sc.cycles.adaptive_min_samples = samples, min(samples, 8)
        for n in mat.node_tree.nodes:     # the slow part of the material
            if n.bl_idname in ("ShaderNodeBevel", "ShaderNodeAmbientOcclusion"):
                n.samples = 3


def finish(out, fps):
    """What needs all the frames together: the soft loop, then the clips. Run it once on a folder of new frames."""
    fade_ends(out, round(SECONDS * fps), fps)
    A.make_mp4(out, fps)


def main():
    opt = A.options()
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    stills = [int(n) for n in raw[raw.index("-stills") + 1].split(",")] if "-stills" in raw else None
    bpy.ops.wm.open_mainfile(filepath=R.BLEND, load_ui=False)
    bpy.context.window.scene = bpy.data.scenes.new("empty")         # not the file's: Blender would work out its live case
    D = bpy.data
    v = next(v for v in R.VARIANTS["GripV"] if v["name"] == VARIANT)
    gp = D.node_groups["global"].nodes["global parameters"]
    keep = {k: gp.inputs[k].default_value for k in ("subdivision level", "voxel resolution")}
    R.apply_variant("GripV", v)
    gp.inputs[R.CASE_BAKE].default_value = False
    medium = opt["quality"] == "medium"
    if opt["quality"] not in ("medium", "high"):
        for k, val in keep.items():
            gp.inputs[k].default_value = val
    if medium:                             # before build() copies the material
        grip_quick_look.plain_colours(D.materials[R.MATERIAL], plastic=True)
    R.set_trigger_dirs(D)
    sc, buttons, cuts, plane, clip = build(D)
    bpy.context.window.scene = sc
    clicks = click_times(buttons)
    if medium:
        grip_quick_look.medium_settings(sc)
    else:
        render_quality(sc, buttons[HERO]["cap"].data.materials[0], opt["quality"])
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
        pose(sc, buttons, cuts, plane, clip, clicks, (n - 1) / opt["fps"])
        sc.render.filepath = os.path.join(out, f"frame_{n:04d}.png")
        bpy.ops.render.render(write_still=True, scene=sc.name)
        print("RENDERED", n, f"{time.time() - start:.0f} s", flush=True)
    print("DONE", len(picked), "frames in", f"{time.time() - start:.0f} s", "->", out, flush=True)
    if len(picked) == count:
        finish(out, opt["fps"])


if __name__ == "__main__":
    main()
